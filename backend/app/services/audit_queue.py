from __future__ import annotations
from collections import OrderedDict, deque
import threading
import time
from typing import Callable, Optional
from app.database import SessionLocal
from app.models import Quote


class QuoteAuditQueue:
    """
    Non-blocking batched quote persistence queue.
    Quotes are enqueued in O(1) and flushed in batches (up to 100 rows) every 50 ms
    so POST /api/v1/quotes never blocks on per-request DB transactions.
    """

    def __init__(self, max_recent: int = 2000, batch_size: int = 100, flush_interval_s: float = 0.05):
        self._lock = threading.Lock()
        self._queue: deque[dict] = deque()
        self._recent: OrderedDict[str, dict] = OrderedDict()
        self._max_recent = max_recent
        self._batch_size = batch_size
        self._flush_interval_s = flush_interval_s
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._session_factory: Callable = SessionLocal

    def set_session_factory(self, factory: Callable) -> None:
        self._session_factory = factory

    def start(self) -> None:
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
        with self._lock:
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
            db.bulk_insert_mappings(Quote, batch)
            db.commit()
        except Exception:
            db.rollback()
        finally:
            db.close()
        return len(batch)

    def _run(self) -> None:
        while not self._stop_event.is_set():
            self.flush_once()
            time.sleep(self._flush_interval_s)


audit_queue = QuoteAuditQueue()
