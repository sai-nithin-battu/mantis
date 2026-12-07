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
from app.persistence.models import Job, StoredCalculation, StoredDocument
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
    with pytest.raises(repository.FenceError):
        repository.complete(view["id"], "aud_test", [], owner="nobody", fence=1, url=jobs_db)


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
    fence = repository.get_job(view["id"], url=jobs_db)["fence"]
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
        owner="worker-a",
        fence=fence,
        url=jobs_db,
    )
    with session_scope(jobs_db) as session:
        row = session.scalar(select(StoredCalculation))
        assert row is not None
        assert row.amount == Decimal("1020.00")
        assert not isinstance(row.amount, float)


def test_worker_loop_stays_up_after_a_corrupt_upload(jobs_db: str, tmp_path: Path) -> None:
    from app.persistence.worker import run_once_and_stay

    view, _created = repository.enqueue(url=jobs_db)
    for _attempt in range(3):
        run_once_and_stay(lambda _job_id: tmp_path / "missing", url=jobs_db)
    restored = repository.get_job(view["id"], url=jobs_db)
    assert restored is not None
    assert restored["state"] == "failed"
    assert restored["error_category"] == "worker"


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


def test_idempotency_key_rejects_different_bytes(jobs_db: str) -> None:
    repository.enqueue("desk-key", "a" * 64, url=jobs_db)
    with pytest.raises(repository.IdempotencyConflict):
        repository.enqueue("desk-key", "b" * 64, url=jobs_db)


def test_concurrent_enqueue_keeps_one_job(jobs_db: str) -> None:
    import threading

    from app.persistence.session import ensure_schema

    ensure_schema(jobs_db)
    errors: list[BaseException] = []
    ids: list[str] = []

    def _once() -> None:
        try:
            view, _created = repository.enqueue("race-key", "c" * 64, url=jobs_db)
            ids.append(view["id"])
        except BaseException as exc:  # noqa: BLE001 - the test records every outcome
            errors.append(exc)

    threads = [threading.Thread(target=_once) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    assert len(set(ids)) == 1


def test_expired_worker_cannot_overwrite_a_newer_lease(jobs_db: str) -> None:
    view, _created = repository.enqueue(url=jobs_db)
    repository.claim("old-worker", lease_seconds=60, url=jobs_db)
    old = repository.get_job(view["id"], url=jobs_db)
    with session_scope(jobs_db) as session:
        job = session.get(Job, view["id"])
        assert job is not None
        job.lease_expires_at = datetime.now(timezone.utc) - timedelta(seconds=5)
    repository.recover_expired(url=jobs_db)
    repository.claim("new-worker", url=jobs_db)
    newer = repository.get_job(view["id"], url=jobs_db)
    with pytest.raises(repository.FenceError):
        repository.complete(
            view["id"],
            "aud_old",
            [{"summary": "stale", "finding_state": "verified", "calculation": {"amount": "10.00", "effect": "discrepancy"}}],
            owner="old-worker",
            fence=old["fence"],
            url=jobs_db,
        )
    repository.complete(view["id"], "aud_new", [], owner="new-worker", fence=newer["fence"], url=jobs_db)
    stored = repository.get_job(view["id"], url=jobs_db)
    assert stored["audit_id"] == "aud_new"
    with session_scope(jobs_db) as session:
        amounts = list(session.scalars(select(StoredCalculation.amount)))
    assert amounts == []


def test_second_complete_does_not_duplicate_money(jobs_db: str) -> None:
    view, _created = repository.enqueue(url=jobs_db)
    repository.claim("worker-a", url=jobs_db)
    fence = repository.get_job(view["id"], url=jobs_db)["fence"]
    finding = {
        "summary": "Rate gap",
        "finding_state": "verified",
        "calculation": {"amount": "12.00", "currency": "GBP", "effect": "discrepancy"},
    }
    repository.complete(view["id"], "aud_once", [finding], owner="worker-a", fence=fence, url=jobs_db)
    with pytest.raises(repository.FenceError):
        repository.complete(view["id"], "aud_twice", [finding], owner="worker-a", fence=fence, url=jobs_db)
    with session_scope(jobs_db) as session:
        rows = list(session.scalars(select(StoredCalculation)))
    assert len(rows) == 1
    assert rows[0].amount == Decimal("12.00")


def test_job_upload_rejects_a_path_and_an_oversized_batch(jobs_db: str) -> None:
    from app.persistence.routes import safe_pdf_name
    from fastapi import HTTPException

    with pytest.raises(HTTPException):
        safe_pdf_name("../outside.pdf")
    with pytest.raises(HTTPException):
        safe_pdf_name("nested/note.pdf")
    from app.main import app

    client = TestClient(app)
    huge = b"%PDF" + (b"a" * (8 * 1024 * 1024))
    response = client.post("/api/jobs", files=[("files", ("note.pdf", huge, "application/pdf"))])
    assert response.status_code == 413
    first = client.post(
        "/api/jobs",
        files=[("files", ("note.pdf", b"%PDF-one", "application/pdf"))],
        headers={"Idempotency-Key": "desk-bytes"},
    )
    mismatch = client.post(
        "/api/jobs",
        files=[("files", ("note.pdf", b"%PDF-other", "application/pdf"))],
        headers={"Idempotency-Key": "desk-bytes"},
    )
    assert first.status_code == 202
    assert mismatch.status_code == 409


def test_terminal_failure_removes_uploads_without_the_exception_text(jobs_db: str, tmp_path: Path) -> None:
    from app.persistence.worker import run_once

    view, _created = repository.enqueue(url=jobs_db)
    folder = tmp_path / "files" / view["id"]
    folder.mkdir(parents=True)
    secret = "sk-live-should-not-be-stored"
    (folder / "note.pdf").write_bytes(b"%PDF secret " + secret.encode())
    with session_scope(jobs_db) as session:
        job = session.get(Job, view["id"])
        assert job is not None
        job.attempt = job.max_attempts
    with pytest.raises(FileNotFoundError):
        run_once(lambda _job_id: tmp_path / "missing", url=jobs_db)
    restored = repository.get_job(view["id"], url=jobs_db)
    assert restored["state"] == "failed"
    assert restored["error_category"] == "worker"
    assert secret not in str(restored)
    assert not folder.exists()


def test_two_jobs_keep_separate_audits(jobs_db: str) -> None:
    repository.enqueue(url=jobs_db)
    repository.enqueue(url=jobs_db)
    left_id = repository.claim("worker-a", url=jobs_db)
    right_id = repository.claim("worker-b", url=jobs_db)
    assert left_id and right_id and left_id != right_id
    left = repository.get_job(left_id, url=jobs_db)
    right = repository.get_job(right_id, url=jobs_db)
    repository.complete(left_id, "aud_left", [], [("a.pdf", "invoice")], owner="worker-a", fence=left["fence"], url=jobs_db)
    repository.complete(right_id, "aud_right", [], [("b.pdf", "contract")], owner="worker-b", fence=right["fence"], url=jobs_db)
    with session_scope(jobs_db) as session:
        names = {
            row.audit_id: row.document_name
            for row in session.scalars(select(StoredDocument))
        }
    assert names == {"aud_left": "a.pdf", "aud_right": "b.pdf"}


def test_postgresql_is_not_claimed_without_a_server() -> None:
    if not os.getenv("MANTIS_POSTGRES_TEST_URL"):
        pytest.skip("No PostgreSQL URL is configured. The local path tested here is SQLite.")
    assert database_url()
