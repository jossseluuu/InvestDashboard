"""Pytest configuration: isolated in-memory database, offline mode, app client fixtures."""

import os
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
os.environ.setdefault("OFFLINE", "1")
os.environ.setdefault("ENABLE_SCHEDULER", "0")
os.environ.setdefault("FLASK_ENV", "development")


@pytest.fixture()
def app(tmp_path):
    from config import Config
    Config.TESTING = True
    Config.OFFLINE = True
    Config.ENABLE_SCHEDULER = False
    Config.DATA_DIR = tmp_path
    # TEST_DATABASE_URL=postgresql://… runs the same suite on Postgres (tables are dropped before each test).
    pg = os.environ.get("TEST_DATABASE_URL")
    Config.DATABASE_URL = pg or f"sqlite:///{(tmp_path / 'test.db').as_posix()}"
    if pg:
        import models  # noqa: F401  (register every table)
        import db
        from db import Base, init_engine
        if db._engine is not None:
            db.SessionLocal.remove()
            db._engine.dispose()
        Base.metadata.drop_all(init_engine(Config.database_url()))
    Config.ENCRYPTION_KEY = ""
    from security.crypto import reset_key_cache
    reset_key_cache()
    from app import create_app
    application = create_app(testing=True)
    yield application


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def auth(client):
    """Register a user and return headers with a bearer token."""
    r = client.post("/api/auth/register", json={"email": "test@example.com", "password": "Sup3r-secret-pw",
                                                "display_name": "Tester"})
    assert r.status_code == 201, r.get_json()
    token = r.get_json()["data"]["token"]
    return {"Authorization": f"Bearer {token}"}
