import os
import tempfile
import uuid
from app.models import Quote, utcnow
from app.schemas import RuleDefinition, RuleType
from app.services.audit_queue import QuoteAuditQueue
from app.services.versioning import RuleVersionManager


def _sample_quote_record(quote_id: str, version_id: int = 1) -> dict:
    return {
        "quote_id": quote_id,
        "customer_id": "cust-crash",
        "branch_id": "b1",
        "version_id": version_id,
        "cart_snapshot": [{"sku": "shirt", "category": "apparel", "qty": 1, "unit_price_minor": 2000}],
        "customer_context_snapshot": {
            "customer_id": "cust-crash",
            "branch_id": "b1",
            "monthly_visit_count": 1,
            "used_30d_rule_ids": [],
        },
        "subtotal_minor": 2000,
        "discount_minor": 0,
        "total_minor": 2000,
        "line_allocations": [
            {
                "line_id": "line-1",
                "sku": "shirt",
                "category": "apparel",
                "qty": 1,
                "unit_price_minor": 2000,
                "gross_minor": 2000,
                "discount_minor": 0,
                "net_minor": 2000,
            }
        ],
        "trace": {"applied": [], "rejected": [], "version": version_id},
        "created_at": utcnow(),
    }


def test_crash_before_flush_wal_recovers_for_replay(db_session, client):
    session, Session, _ = db_session
    fd, wal_path = tempfile.mkstemp(suffix=".jsonl")
    os.close(fd)
    try:
        # Queue 1 accepts a quote and "crashes" without flushing to DB
        q1 = QuoteAuditQueue(wal_path=wal_path)
        q1.set_session_factory(Session)
        qid = str(uuid.uuid4())
        q1.enqueue(_sample_quote_record(qid, version_id=1))
        assert session.get(Quote, qid) is None

        # Restarted Queue 2 recovers WAL before serving traffic
        q2 = QuoteAuditQueue(wal_path=wal_path)
        q2.set_session_factory(Session)
        recovered = q2.recover_wal()
        assert recovered == 1

        # Historical replay succeeds after restart
        rep = client.get(f"/api/v1/quotes/{qid}/replay")
        assert rep.status_code == 200
        assert rep.json()["matches_original"] is True
    finally:
        if os.path.exists(wal_path):
            os.remove(wal_path)


def test_crash_mid_batch_commit_idempotent_wal_recovery(db_session):
    session, Session, _ = db_session
    fd, wal_path = tempfile.mkstemp(suffix=".jsonl")
    os.close(fd)
    try:
        q1 = QuoteAuditQueue(wal_path=wal_path)
        q1.set_session_factory(Session)
        ids = [str(uuid.uuid4()) for _ in range(3)]
        recs = [_sample_quote_record(qid, version_id=1) for qid in ids]
        for r in recs:
            q1.enqueue(r)

        # Simulate partial commit of first record before crash
        session.add(Quote(**recs[0]))
        session.commit()

        q2 = QuoteAuditQueue(wal_path=wal_path)
        q2.set_session_factory(Session)
        recovered = q2.recover_wal()
        assert recovered == 2
        for qid in ids:
            assert session.get(Quote, qid) is not None
    finally:
        if os.path.exists(wal_path):
            os.remove(wal_path)


def test_temporary_db_outage_requeues_and_recovers(db_session):
    session, Session, _ = db_session
    fd, wal_path = tempfile.mkstemp(suffix=".jsonl")
    os.close(fd)
    try:
        q = QuoteAuditQueue(wal_path=wal_path)
        qid = str(uuid.uuid4())
        q.enqueue(_sample_quote_record(qid, version_id=1))

        # Simulate DB outage for 2 flush attempts
        class FailingDB:
            def query(self, *args, **kwargs):
                raise ConnectionError("DB unavailable")
            def rollback(self):
                pass
            def close(self):
                pass

        q.set_session_factory(lambda: FailingDB())
        assert q.flush_once() == 0
        assert q.flush_once() == 0
        assert len(q._queue) == 1  # Batch preserved

        # DB recovers
        q.set_session_factory(Session)
        assert q.flush_once() == 1
        assert session.get(Quote, qid) is not None
    finally:
        if os.path.exists(wal_path):
            os.remove(wal_path)


def test_redis_interruption_and_replica_restart_sync(db_session):
    session, _, _ = db_session

    class BrokenRedis:
        def get(self, *args, **kwargs):
            raise ConnectionError("Redis down")
        def set(self, *args, **kwargs):
            raise ConnectionError("Redis down")
        def publish(self, *args, **kwargs):
            raise ConnectionError("Redis down")

    replica1 = RuleVersionManager()
    replica2 = RuleVersionManager()
    replica1.load_active_from_db(session)
    replica2.load_active_from_db(session)

    # Simulate Redis outage on both replicas
    replica1._redis = BrokenRedis()
    replica2._redis = BrokenRedis()

    rv = replica1.create_draft_version(
        session,
        [RuleDefinition(rule_id="R-FALLBACK", rule_type=RuleType.FIXED_OFF, target_type="item", target_id="shirt", amount_minor=300)],
        "admin",
    )
    replica1.publish_version(session, rv.version_id)

    # Replica 2 polling falls back to DB ActiveVersionPointer
    replica2.sync_if_behind(session)
    assert replica2.get_active_index().version_id == rv.version_id

    # Restarted Replica 3 loads latest published version on startup
    replica3 = RuleVersionManager()
    replica3.load_active_from_db(session)
    assert replica3.get_active_index().version_id == rv.version_id
