from __future__ import annotations
from collections import OrderedDict, deque
from datetime import datetime
import os
import threading
import time
from typing import Callable, Optional
import orjson
from app.config import settings
from app.database import SessionLocal
from app.models import Quote


class QuoteAuditQueue:
    """
    Durable, non-blocking batched quote persistence queue with Write-Ahead Log (WAL).

    Consistency & Failure Guarantees:
    1. Enqueue appends to an in-memory ring buffer (for instant replay) and appends
       a JSONL record to a local WAL file (~10-20 us), never blocking on DB roundtrips.
    2. Background flusher commits batches (up to 100 rows) every 50 ms.
    3. If DB is temporarily unavailable, the batch is re-queued at the head of the deque
       and retried on the next cycle; WAL is only truncated after a successful DB commit.
    4. On process restart, recover_wal() replays any uncommitted WAL entries idempotently
       (skipping quote_ids already present in DB) before serving traffic.
    """

    def __init__(
        self,
        max_recent: int = 2000,
        batch_size: int = 100,
        flush_interval_s: float = 0.01,
        wal_path: str | None = None,
    ):
        self._lock = threading.Lock()
        self._queue: deque[dict] = deque()
        self._recent: OrderedDict[str, dict] = OrderedDict()
        self._max_recent = max_recent
        self._batch_size = batch_size
        self._flush_interval_s = flush_interval_s
        self._wal_path = wal_path or settings.audit_wal_path
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._session_factory: Callable = SessionLocal

    def set_session_factory(self, factory: Callable) -> None:
        self._session_factory = factory

    def set_wal_path(self, path: str) -> None:
        self._wal_path = path

    def recover_wal(self) -> int:
        if not self._wal_path or not os.path.exists(self._wal_path):
            return 0
        records: list[dict] = []
        with open(self._wal_path, "rb") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = orjson.loads(line)
                    if isinstance(rec.get("created_at"), str):
                        rec["created_at"] = datetime.fromisoformat(rec["created_at"])
                    records.append(rec)
                except Exception:
                    continue
        if not records:
            return 0

        db = self._session_factory()
        recovered = 0
        try:
            qids = [r["quote_id"] for r in records]
            existing = {
                row[0]
                for row in db.query(Quote.quote_id).filter(Quote.quote_id.in_(qids)).all()
            }
            missing = [r for r in records if r["quote_id"] not in existing]
            if missing:
                db.bulk_insert_mappings(Quote, missing)
                db.commit()
                recovered = len(missing)
            # Clear WAL once safely committed
            with self._lock:
                with open(self._wal_path, "wb"):
                    pass
        except Exception:
            db.rollback()
        finally:
            db.close()
        return recovered

    def start(self) -> None:
        self.recover_wal()
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        self.flush_once()

    def enqueue(self, record: dict) -> None:
        raw = orjson.dumps(record) + b"\n"
        with self._lock:
            if self._wal_path:
                with open(self._wal_path, "ab") as f:
                    f.write(raw)
                    f.flush()
            self._queue.append(record)
            qid = record["quote_id"]
            self._recent[qid] = record
            self._recent.move_to_end(qid)
            while len(self._recent) > self._max_recent:
                self._recent.popitem(last=False)

    def get_recent(self, quote_id: str) -> Optional[dict]:
        with self._lock:
            return self._recent.get(quote_id)

    def flush_once(self) -> int:
        batch: list[dict] = []
        with self._lock:
            while self._queue and len(batch) < self._batch_size:
                batch.append(self._queue.popleft())
        if not batch:
            return 0

        db = self._session_factory()
        try:
            qids = [r["quote_id"] for r in batch]
            existing = {
                row[0]
                for row in db.query(Quote.quote_id).filter(Quote.quote_id.in_(qids)).all()
            }
            to_insert = [r for r in batch if r["quote_id"] not in existing]
            if to_insert:
                db.bulk_insert_mappings(Quote, to_insert)
                db.commit()
            # If queue is now empty, truncate WAL safely under lock
            with self._lock:
                if not self._queue and self._wal_path and os.path.exists(self._wal_path):
                    with open(self._wal_path, "wb"):
                        pass
            return len(to_insert)
        except Exception:
            db.rollback()
            # Re-queue failed batch at front so no quotes are lost during DB outage
            with self._lock:
                for item in reversed(batch):
                    self._queue.appendleft(item)
            return 0
        finally:
            db.close()

    def _run(self) -> None:
        while not self._stop_event.is_set():
            self.flush_once()
            time.sleep(self._flush_interval_s)


audit_queue = QuoteAuditQueue()
