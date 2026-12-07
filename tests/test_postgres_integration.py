"""PostgreSQL checks for the existing job store. Skipped unless a local URL is set.

pgvector is not exercised here. ``app.persistence.pgvector_store.connect`` still
raises, because that adapter is not a working implementation.
"""

from __future__ import annotations

import os
from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

from app.persistence import repository
from app.persistence.repository import FenceError, IdempotencyConflict
from app.persistence.session import reset_engines


def _url() -> str:
    return (os.getenv("MANTIS_POSTGRES_TEST_URL") or "").strip()


@pytest.fixture()
def postgres_url(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> str:
    url = _url()
    if not url:
        pytest.skip("No PostgreSQL URL is configured. The local path tested here is SQLite.")
    monkeypatch.setenv("MANTIS_DATABASE_URL", url)
    monkeypatch.setenv("MANTIS_MIGRATE_LOCK", str(tmp_path / "migrate.lock"))
    reset_engines()
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "head")
    yield url
    command.downgrade(cfg, "base")
    reset_engines()


def test_postgres_migration_transactions_fence_and_money(postgres_url: str) -> None:
    engine = create_engine(postgres_url, future=True)
    names = set(inspect(engine).get_table_names())
    assert "audit_job" in names
    assert "stored_calculation" in names

    view, created = repository.enqueue("pg-same", "a" * 64, url=postgres_url)
    again, created_again = repository.enqueue("pg-same", "a" * 64, url=postgres_url)
    assert created is True and created_again is False and again["id"] == view["id"]
    with pytest.raises(IdempotencyConflict):
        repository.enqueue("pg-same", "b" * 64, url=postgres_url)

    first, _ = repository.enqueue(url=postgres_url)
    second, _ = repository.enqueue(url=postgres_url)
    claimed = [repository.claim(owner, url=postgres_url) for owner in ("worker-a", "worker-b", "worker-c")]
    assert set(claimed) == {view["id"], first["id"], second["id"]}
    assert repository.claim("worker-d", url=postgres_url) is None
    owned = claimed[0]
    assert owned is not None

    fence = repository.get_job(owned, url=postgres_url)["fence"]
    with pytest.raises(FenceError):
        repository.complete(
            owned,
            "aud_" + "ab" * 16,
            [],
            [("invoice.pdf", "invoice")],
            owner="worker-b",
            fence=fence,
            url=postgres_url,
        )
    repository.complete(
        owned,
        "aud_" + "ab" * 16,
        [{
            "summary": "Rate gap",
            "finding_state": "verified",
            "citations": [{"document_name": "invoice.pdf", "page_number": 1}],
            "calculation": {"amount": Decimal("200.00"), "currency": "GBP", "effect": "discrepancy"},
        }],
        [("invoice.pdf", "invoice")],
        owner="worker-a",
        fence=fence,
        url=postgres_url,
    )
    published = repository.published_audit("aud_" + "ab" * 16, url=postgres_url)
    assert published is not None
    assert published["findings"][0]["calculation"]["amount"] == "200.00"
    with engine.connect() as connection:
        stored = connection.execute(text("SELECT amount FROM stored_calculation")).scalar_one()
    assert Decimal(stored) == Decimal("200.00")


def test_postgres_backup_round_trip(postgres_url: str, tmp_path: Path) -> None:
    container = (os.getenv("MANTIS_POSTGRES_CONTAINER") or "").strip()
    if not container:
        pytest.skip("pg_dump needs the local PostgreSQL container name.")
    view, _ = repository.enqueue("pg-backup", "c" * 64, url=postgres_url)
    job_id = repository.claim("worker-a", url=postgres_url)
    assert job_id == view["id"]
    fence = repository.get_job(job_id, url=postgres_url)["fence"]
    repository.complete(
        job_id,
        "aud_" + "ef" * 16,
        [{
            "summary": "Stored for backup",
            "finding_state": "verified",
            "citations": [{"document_name": "invoice.pdf", "page_number": 2}],
            "calculation": {"amount": Decimal("50.00"), "currency": "GBP", "effect": "discrepancy"},
        }],
        [("invoice.pdf", "invoice")],
        owner="worker-a",
        fence=fence,
        url=postgres_url,
    )
    import subprocess

    dump = tmp_path / "mantis.dump"
    exported = subprocess.run(
        ["sudo", "docker", "exec", container, "pg_dump", "-U", "mantis", "-d", "mantis", "--format=custom", "-f", "/tmp/mantis.dump"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert exported.returncode == 0, exported.stderr
    copied = subprocess.run(
        ["sudo", "docker", "cp", f"{container}:/tmp/mantis.dump", str(dump)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert copied.returncode == 0, copied.stderr
    assert dump.stat().st_size > 0
    subprocess.run(
        ["sudo", "docker", "exec", container, "dropdb", "-U", "mantis", "--if-exists", "mantis_restore"],
        check=False,
    )
    created = subprocess.run(
        ["sudo", "docker", "exec", container, "createdb", "-U", "mantis", "mantis_restore"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert created.returncode == 0, created.stderr
    subprocess.run(
        ["sudo", "docker", "cp", str(dump), f"{container}:/tmp/mantis.dump"],
        check=True,
    )
    restored = subprocess.run(
        ["sudo", "docker", "exec", container, "pg_restore", "-U", "mantis", "-d", "mantis_restore", "--no-owner", "/tmp/mantis.dump"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert restored.returncode == 0, restored.stderr
    restore_url = postgres_url.rsplit("/", 1)[0] + "/mantis_restore"
    engine = create_engine(restore_url, future=True)
    with engine.connect() as connection:
        amount = connection.execute(text("SELECT amount FROM stored_calculation")).scalar_one()
    assert Decimal(amount) == Decimal("50.00")
