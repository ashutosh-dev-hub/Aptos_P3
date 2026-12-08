from contextlib import asynccontextmanager
import threading
import time
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import ORJSONResponse
from app.api import orders, quotes, rules, simulations
from app.config import settings
from app.database import Base, SessionLocal, engine
from app.services.audit_queue import audit_queue
from app.services.versioning import version_manager


def _version_sync_loop(stop_event: threading.Event):
    while not stop_event.is_set():
        time.sleep(settings.version_poll_interval_seconds)
        try:
            db = SessionLocal()
            try:
                version_manager.sync_if_behind(db)
            finally:
                db.close()
        except Exception:
            pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        version_manager.load_active_from_db(db)
    finally:
        db.close()

    audit_queue.start()
    stop_event = threading.Event()
    sync_thread = threading.Thread(target=_version_sync_loop, args=(stop_event,), daemon=True)
    sync_thread.start()
    yield
    stop_event.set()
    audit_queue.stop()


app = FastAPI(
    title="Aptos Promotion & Pricing Engine",
    version="1.0.0",
    lifespan=lifespan,
    default_response_class=ORJSONResponse,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(quotes.router)
app.include_router(orders.router)
app.include_router(rules.router)
app.include_router(simulations.router)


@app.get("/health")
def health():
    idx = version_manager._active_index
    return {
        "status": "ok",
        "replica_id": settings.replica_id,
        "active_version_id": idx.version_id if idx else None,
        "active_rules_count": len(idx.all_rules) if idx else 0,
    }
