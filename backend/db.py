"""SQLAlchemy engine/session, declarative base and custom column types.

Money is stored as exact decimal text (``Dec``) so SQLite never round-trips amounts
through float. Secrets are stored with field-level Fernet encryption (``EncryptedText``).
"""

from __future__ import annotations

import json
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation
from typing import Any, Iterator

from sqlalchemy import String, Text, create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, scoped_session, sessionmaker
from sqlalchemy.types import TypeDecorator

from config import Config


class Base(DeclarativeBase):
    pass


# ── Custom types ──────────────────────────────────────────────────────────────

class Dec(TypeDecorator):
    """Exact decimal stored as canonical text. Python side is always ``Decimal`` (or None)."""

    impl = String(48)
    cache_ok = True

    def process_bind_param(self, value: Any, dialect) -> str | None:
        if value is None or value == "":
            return None
        try:
            d = value if isinstance(value, Decimal) else Decimal(str(value))
        except (InvalidOperation, ValueError) as exc:
            raise ValueError(f"Invalid decimal value: {value!r}") from exc
        if not d.is_finite():
            raise ValueError(f"Non-finite decimal: {value!r}")
        return format(d, "f")

    def process_result_value(self, value: Any, dialect) -> Decimal | None:
        if value is None or value == "":
            return None
        return Decimal(value)


class JSONText(TypeDecorator):
    """JSON stored as text (portable across SQLite/PostgreSQL). Decimals serialised as strings."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: Any, dialect) -> str | None:
        if value is None:
            return None
        return json.dumps(value, default=json_default, ensure_ascii=False)

    def process_result_value(self, value: Any, dialect) -> Any:
        if value is None or value == "":
            return None
        return json.loads(value)


def json_default(o: Any) -> Any:
    if isinstance(o, Decimal):
        return str(o)
    if hasattr(o, "isoformat"):
        return o.isoformat()
    raise TypeError(f"Not JSON serialisable: {type(o)}")


class EncryptedText(TypeDecorator):
    """Field-level encryption with Fernet (AES-128-CBC + HMAC). Key from ENCRYPTION_KEY."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: Any, dialect) -> str | None:
        if value is None or value == "":
            return None
        from security.crypto import encrypt
        return encrypt(str(value))

    def process_result_value(self, value: Any, dialect) -> str | None:
        if value is None or value == "":
            return None
        from security.crypto import decrypt
        return decrypt(value)


# ── Engine / session ──────────────────────────────────────────────────────────

_engine: Engine | None = None
SessionLocal = scoped_session(sessionmaker(autoflush=False, expire_on_commit=False))


def init_engine(url: str | None = None) -> Engine:
    """Create (or replace) the global engine. Called once by the app factory / tests."""
    global _engine
    url = url or Config.database_url()
    kwargs: dict[str, Any] = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
    _engine = create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        @event.listens_for(_engine, "connect")
        def _sqlite_pragmas(dbapi_conn, _):  # noqa: ANN001
            cur = dbapi_conn.cursor()
            if ":memory:" not in url:
                cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()
    SessionLocal.remove()
    SessionLocal.configure(bind=_engine)
    return _engine


def get_engine() -> Engine:
    if _engine is None:
        init_engine()
    assert _engine is not None
    return _engine


def create_all() -> None:
    """Create tables directly (tests / dev). Production uses Alembic migrations."""
    import models  # noqa: F401  (register mappers)
    Base.metadata.create_all(get_engine())


@contextmanager
def session_scope() -> Iterator[Session]:
    """Standalone transactional scope for jobs/scripts (outside request context)."""
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        SessionLocal.remove()
