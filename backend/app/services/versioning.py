from __future__ import annotations
import hashlib
import json
import threading
from collections import OrderedDict
from typing import Optional
import redis
from sqlalchemy.orm import Session
from app.config import settings
from app.engine.compiler import CompiledRuleIndex
from app.models import ActiveVersionPointer, RuleVersion, utcnow
from app.schemas import RuleDefinition


class RuleVersionManager:
    def __init__(self, redis_url: str | None = None, max_cache: int = 64):
        self._lock = threading.Lock()
        self._active_index: Optional[CompiledRuleIndex] = None
        self._version_cache: OrderedDict[int, CompiledRuleIndex] = OrderedDict()
        self._max_cache = max_cache
        self._redis: Optional[redis.Redis] = None
        url = redis_url or settings.redis_url
        try:
            client = redis.Redis.from_url(url, decode_responses=True, socket_connect_timeout=0.5, socket_timeout=0.5)
            client.ping()
            self._redis = client
        except Exception:
            self._redis = None

    def _cache_put(self, idx: CompiledRuleIndex) -> None:
        with self._lock:
            self._version_cache[idx.version_id] = idx
            self._version_cache.move_to_end(idx.version_id)
            while len(self._version_cache) > self._max_cache:
                self._version_cache.popitem(last=False)

    def load_active_from_db(self, db: Session) -> CompiledRuleIndex:
        ptr = db.get(ActiveVersionPointer, 1)
        if ptr is None:
            # Bootstrap empty v1 if DB is brand new
            empty_rules: list[dict] = []
            checksum = hashlib.sha256(b"[]").hexdigest()
            rv = RuleVersion(
                status="PUBLISHED",
                rules_json=empty_rules,
                checksum=checksum,
                created_by="system",
                published_at=utcnow(),
            )
            db.add(rv)
            db.flush()
            ptr = ActiveVersionPointer(id=1, version_id=rv.version_id, updated_at=utcnow())
            db.add(ptr)
            db.commit()

        idx = self.get_index_for_version(db, ptr.version_id)
        self._active_index = idx  # atomic reference assignment
        return idx

    def get_active_index(self, db: Session | None = None) -> CompiledRuleIndex:
        idx = self._active_index
        if self._redis is not None and idx is not None:
            try:
                val = self._redis.get("active_rule_version")
                if val is not None and int(val) != idx.version_id:
                    if db is not None:
                        idx = self.get_index_for_version(db, int(val))
                        self._active_index = idx
                    else:
                        from app.database import SessionLocal
                        tmp_db = SessionLocal()
                        try:
                            idx = self.get_index_for_version(tmp_db, int(val))
                            self._active_index = idx
                        finally:
                            tmp_db.close()
            except Exception:
                pass
        if idx is not None:
            return idx
        if db is None:
            raise RuntimeError("Active rule index not initialized")
        return self.load_active_from_db(db)

    def get_index_for_version(self, db: Session, version_id: int) -> CompiledRuleIndex:
        with self._lock:
            cached = self._version_cache.get(version_id)
            if cached is not None:
                self._version_cache.move_to_end(version_id)
                return cached

        rv = db.get(RuleVersion, version_id)
        if rv is None:
            raise ValueError(f"RuleVersion {version_id} not found")

        rules = [RuleDefinition.model_validate(r) for r in rv.rules_json]
        idx = CompiledRuleIndex.compile(rv.version_id, rules)
        self._cache_put(idx)
        return idx

    def create_draft_version(self, db: Session, rules: list[RuleDefinition], created_by: str) -> RuleVersion:
        serialized = [r.model_dump(mode="json") for r in rules]
        checksum = hashlib.sha256(json.dumps(serialized, sort_keys=True).encode()).hexdigest()
        rv = RuleVersion(
            status="DRAFT",
            rules_json=serialized,
            checksum=checksum,
            created_by=created_by,
        )
        db.add(rv)
        db.commit()
        db.refresh(rv)
        return rv

    def publish_version(self, db: Session, version_id: int) -> CompiledRuleIndex:
        with self._lock:
            rv = db.get(RuleVersion, version_id)
            if rv is None:
                raise ValueError(f"RuleVersion {version_id} not found")

            # Mark previous published as ARCHIVED
            db.query(RuleVersion).filter(RuleVersion.status == "PUBLISHED").update({"status": "ARCHIVED"})
            rv.status = "PUBLISHED"
            rv.published_at = utcnow()

            ptr_query = db.query(ActiveVersionPointer).filter(ActiveVersionPointer.id == 1)
            if db.bind is not None and db.bind.dialect.name == "postgresql":
                ptr_query = ptr_query.with_for_update()
            ptr = ptr_query.first()
            if ptr is None:
                ptr = ActiveVersionPointer(id=1, version_id=version_id, updated_at=utcnow())
                db.add(ptr)
            else:
                ptr.version_id = version_id
                ptr.updated_at = utcnow()

            db.commit()

        rules = [RuleDefinition.model_validate(r) for r in rv.rules_json]
        new_index = CompiledRuleIndex.compile(rv.version_id, rules)
        self._cache_put(new_index)
        self._active_index = new_index  # atomic swap

        if self._redis is not None:
            try:
                self._redis.set("active_rule_version", str(version_id))
                self._redis.publish("rule_version_published", str(version_id))
            except Exception:
                pass

        return new_index

    def sync_if_behind(self, db: Session) -> None:
        if self._redis is not None:
            try:
                val = self._redis.get("active_rule_version")
                if val is not None:
                    target_v = int(val)
                    if self._active_index is None or self._active_index.version_id != target_v:
                        new_idx = self.get_index_for_version(db, target_v)
                        self._active_index = new_idx
                    return
            except Exception:
                pass
        ptr = db.get(ActiveVersionPointer, 1)
        if ptr is not None and (self._active_index is None or self._active_index.version_id != ptr.version_id):
            new_idx = self.get_index_for_version(db, ptr.version_id)
            self._active_index = new_idx


version_manager = RuleVersionManager()
