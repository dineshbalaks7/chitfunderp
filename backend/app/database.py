"""SQLAlchemy 2.x database engine, session factory, and declarative base."""

from __future__ import annotations

from collections.abc import Generator
from typing import Optional

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings


class Base(DeclarativeBase):
    """Shared declarative base for all ERP ORM models."""


def _create_db_engine(url: str) -> Engine:
    is_sqlite = url.startswith("sqlite")
    kwargs: dict = {"future": True, "pool_pre_ping": not is_sqlite}
    if is_sqlite:
        kwargs["connect_args"] = {"check_same_thread": False}
    else:
        kwargs["pool_size"] = 10
        kwargs["max_overflow"] = 15
        kwargs["pool_recycle"] = 600
        # Neon pooled endpoints (PgBouncer transaction mode) perform best without server-side prepared stmt collisions
        if url.startswith("postgresql+psycopg"):
            kwargs["connect_args"] = {"prepare_threshold": None}
    eng = create_engine(url, **kwargs)

    if is_sqlite:
        @event.listens_for(eng, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record):  # type: ignore[no-untyped-def]
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return eng


engine: Optional[Engine] = _create_db_engine(settings.database_url) if settings.database_url else None
SessionLocal: Optional[sessionmaker[Session]] = (
    sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    if engine is not None
    else None
)


def configure_database(url: str) -> Engine:
    """Reconfigure engine and SessionLocal (used by tests or dynamic startup)."""
    global engine, SessionLocal
    engine = _create_db_engine(url)
    SessionLocal = sessionmaker(
        bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
    )
    return engine


def get_db() -> Generator[Session, None, None]:
    if SessionLocal is None:
        raise RuntimeError(
            "DATABASE_URL is not configured. Add your Neon PostgreSQL connection string to .env."
        )
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
