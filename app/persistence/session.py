"""Engine and transactions. SQLite foreign keys are switched on per connection."""

from __future__ import annotations

import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

_engines: dict[str, Engine] = {}
_factories: dict[str, sessionmaker[Session]] = {}


def database_url() -> str:
    """Return the job database URL. The default is a local SQLite file."""
    configured = (os.getenv("MANTIS_DATABASE_URL") or "").strip()
    if configured:
        return configured
    path = (os.getenv("MANTIS_JOBS_DB") or "").strip() or ".mantis_jobs.sqlite"
    return f"sqlite:///{path}"


def get_engine(url: str | None = None) -> Engine:
    target = url or database_url()
    cached = _engines.get(target)
    if cached is not None:
        return cached
    connect_args = {"check_same_thread": False, "timeout": 5} if target.startswith("sqlite") else {}
    engine = create_engine(target, future=True, connect_args=connect_args)
    if target.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _enable_foreign_keys(dbapi_connection: object, _connection_record: object) -> None:
            cursor = dbapi_connection.cursor()  # type: ignore[attr-defined]
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    _engines[target] = engine
    return engine


def session_factory(url: str | None = None) -> sessionmaker[Session]:
    target = url or database_url()
    factory = _factories.get(target)
    if factory is None:
        factory = sessionmaker(bind=get_engine(target), expire_on_commit=False, future=True)
        _factories[target] = factory
    return factory


@contextmanager
def session_scope(url: str | None = None) -> Iterator[Session]:
    """Commit on success and roll back when the body raises."""
    session = session_factory(url)()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


_ready: set[str] = set()
_schema_lock = threading.Lock()


def ensure_schema(url: str | None = None) -> None:
    """Apply versioned migrations once. Existing desk SQLite files are not opened.

    A file lock covers two processes that share a volume. The in-process lock
    covers two threads. The upgrade runs only while that file lock is held.
    """
    target = url or database_url()
    if target in _ready:
        return
    with _schema_lock:
        if target in _ready:
            return
        _upgrade_locked(target)
        _ready.add(target)


def _upgrade_locked(target: str) -> None:
    import fcntl
    from pathlib import Path

    from alembic import command
    from alembic.config import Config

    lock_path = _migrate_lock_path(target)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        cfg = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
        cfg.set_main_option("sqlalchemy.url", target)
        command.upgrade(cfg, "head")


def _migrate_lock_path(target: str) -> Path:
    """Return a lock file on the same volume as the database when possible."""
    configured = (os.getenv("MANTIS_MIGRATE_LOCK") or "").strip()
    if configured:
        return Path(configured)
    if target.startswith("sqlite"):
        database = target.split("///", 1)[-1]
        return Path(database).with_name(Path(database).name + ".migrate.lock")
    return Path("/tmp/mantis-migrate.lock")


def reset_engines() -> None:
    """Drop cached engines. Tests use this between temporary databases."""
    for engine in _engines.values():
        engine.dispose()
    _engines.clear()
    _factories.clear()
    _ready.clear()
