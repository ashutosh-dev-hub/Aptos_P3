import os
import tempfile
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.main import app
from app.services.versioning import version_manager


@pytest.fixture()
def db_session():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    url = f"sqlite:///{path}"
    eng = create_engine(url, connect_args={"check_same_thread": False}, future=True)
    Base.metadata.create_all(bind=eng)
    Session = sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False)
    session = Session()
    try:
        version_manager._active_index = None
        version_manager._version_cache.clear()
        version_manager.load_active_from_db(session)
        yield session, Session, url
    finally:
        session.close()
        eng.dispose()
        if os.path.exists(path):
            os.remove(path)


@pytest.fixture()
def client(db_session, monkeypatch):
    session, Session, _ = db_session
    import app.main as main_mod
    import app.api.quotes as quotes_mod
    from app.services.audit_queue import audit_queue

    monkeypatch.setattr(main_mod, "SessionLocal", Session)
    monkeypatch.setattr(quotes_mod, "SessionLocal", Session)
    audit_queue.set_session_factory(Session)
    wal_fd, wal_path = tempfile.mkstemp(suffix=".jsonl")
    os.close(wal_fd)
    audit_queue.set_wal_path(wal_path)
    audit_queue._queue.clear()
    audit_queue._recent.clear()

    def override_get_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
    if os.path.exists(wal_path):
        os.remove(wal_path)
