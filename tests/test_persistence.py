"""Job store tests against SQLite. PostgreSQL is skipped unless a URL is set."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.access import path_requires_auth
from app.persistence import repository
from app.persistence.models import Job, StoredCalculation
from app.persistence.session import database_url, reset_engines, session_scope


@pytest.fixture()
def jobs_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    url = f"sqlite:///{tmp_path / 'jobs.sqlite'}"
    monkeypatch.setenv("MANTIS_DATABASE_URL", url)
    monkeypatch.setenv("MANTIS_JOB_DIR", str(tmp_path / "files"))
    reset_engines()
    yield url
    reset_engines()


def test_migration_upgrades_and_downgrades(tmp_path: Path) -> None:
    url = f"sqlite:///{tmp_path / 'migrated.sqlite'}"
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    from sqlalchemy import create_engine, inspect

    names = set(inspect(create_engine(url)).get_table_names())
    assert "audit_job" in names
    assert "stored_calculation" in names


def test_rollback_leaves_no_job(jobs_db: str) -> None:
    from app.persistence.session import ensure_schema

    ensure_schema(jobs_db)
    with pytest.raises(RuntimeError):
        with session_scope(jobs_db) as session:
            stamp = datetime.now(timezone.utc)
            session.add(Job(
                id="job-1",
                state="queued",
                attempt=0,
                max_attempts=3,
                created_at=stamp,
                updated_at=stamp,
            ))
            raise RuntimeError("stop")
    with session_scope(jobs_db) as session:
        assert session.get(Job, "job-1") is None


def test_duplicate_idempotency_key_returns_the_same_job(jobs_db: str) -> None:
    first, created = repository.enqueue("same-key", url=jobs_db)
    second, again = repository.enqueue("same-key", url=jobs_db)
    assert created is True
    assert again is False
    assert first["id"] == second["id"]


def test_invalid_transition_is_rejected(jobs_db: str) -> None:
    view, _created = repository.enqueue(url=jobs_db)
    with pytest.raises(repository.TransitionError):
        repository.complete(view["id"], "aud_test", [], url=jobs_db)


def test_expired_lease_is_queued_again(jobs_db: str) -> None:
    view, _created = repository.enqueue(url=jobs_db)
    claimed = repository.claim("worker-a", lease_seconds=60, url=jobs_db)
    assert claimed == view["id"]
    with session_scope(jobs_db) as session:
        job = session.get(Job, view["id"])
        assert job is not None
        job.lease_expires_at = datetime.now(timezone.utc) - timedelta(seconds=5)
    assert repository.recover_expired(url=jobs_db) == 1
    restored = repository.get_job(view["id"], url=jobs_db)
    assert restored is not None
    assert restored["state"] == "queued"


def test_two_claims_cannot_own_one_job(jobs_db: str) -> None:
    repository.enqueue(url=jobs_db)
    first = repository.claim("worker-a", url=jobs_db)
    second = repository.claim("worker-b", url=jobs_db)
    assert first is not None
    assert second is None


def test_money_round_trip_uses_decimal(jobs_db: str) -> None:
    view, _created = repository.enqueue(url=jobs_db)
    repository.claim("worker-a", url=jobs_db)
    repository.complete(
        view["id"],
        "aud_money",
        [{
            "summary": "Rate gap",
            "finding_state": "verified",
            "citations": [{"document_name": "invoice.pdf", "page_number": 1}],
            "calculation": {"amount": "1020.00", "currency": "GBP", "effect": "discrepancy"},
        }],
        [("invoice.pdf", "invoice")],
        url=jobs_db,
    )
    with session_scope(jobs_db) as session:
        row = session.scalar(select(StoredCalculation))
        assert row is not None
        assert row.amount == Decimal("1020.00")
        assert not isinstance(row.amount, float)


def test_worker_failure_does_not_complete_the_job(jobs_db: str, tmp_path: Path) -> None:
    view, _created = repository.enqueue(url=jobs_db)
    from app.persistence.worker import run_once

    with pytest.raises(FileNotFoundError):
        run_once(lambda _job_id: tmp_path / "missing", url=jobs_db)
    restored = repository.get_job(view["id"], url=jobs_db)
    assert restored is not None
    assert restored["state"] == "queued"


def test_job_route_queues_without_running_the_pipeline(jobs_db: str, tmp_path: Path) -> None:
    from app.main import app

    client = TestClient(app)
    response = client.post(
        "/api/jobs",
        files=[("files", ("note.pdf", b"%PDF-1.4\n", "application/pdf"))],
        headers={"Idempotency-Key": "desk-1"},
    )
    assert response.status_code == 202
    body = response.json()
    assert body["state"] == "queued"
    again = client.post(
        "/api/jobs",
        files=[("files", ("note.pdf", b"%PDF-1.4\n", "application/pdf"))],
        headers={"Idempotency-Key": "desk-1"},
    )
    assert again.status_code == 200
    assert again.json()["id"] == body["id"]
    assert path_requires_auth("/api/jobs") is True
    assert (tmp_path / "files" / body["id"] / "note.pdf").is_file()


def test_postgresql_is_not_claimed_without_a_server() -> None:
    if not os.getenv("MANTIS_POSTGRES_TEST_URL"):
        pytest.skip("No PostgreSQL URL is configured. The local path tested here is SQLite.")
    assert database_url()
