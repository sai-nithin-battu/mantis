"""The public desk file stays inside a byte cap."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.database import DEMO_DESK_CAP_BYTES, DeskStorageLimit, desk_byte_cap, get_audit, save_audit
from app.schemas import AuditResponse


def _audit(audit_id: str, created_at: str, padding: str) -> AuditResponse:
    return AuditResponse(
        audit_id=audit_id,
        status="completed",
        risk_score=0,
        discrepancies=[],
        latency_ms=1,
        documents_analysed=[padding],
        created_at=created_at,
    )


def test_local_mode_does_not_cap_the_desk(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MANTIS_MAX_DESK_BYTES", raising=False)
    monkeypatch.setenv("MANTIS_EXPOSURE", "local")
    assert desk_byte_cap() is None


def test_demo_mode_defaults_to_thirty_two_mebibytes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MANTIS_MAX_DESK_BYTES", raising=False)
    monkeypatch.setenv("MANTIS_EXPOSURE", "demo")
    assert desk_byte_cap() == DEMO_DESK_CAP_BYTES


def test_a_bad_desk_cap_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MANTIS_MAX_DESK_BYTES", "many")
    with pytest.raises(ValueError):
        desk_byte_cap()


def test_oldest_audit_is_removed_when_the_file_exceeds_the_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MANTIS_DB_PATH", str(tmp_path / "desk.sqlite"))
    monkeypatch.setenv("MANTIS_EXPOSURE", "local")
    monkeypatch.setenv("MANTIS_MAX_DESK_BYTES", "100000000")
    first = _audit("aud_" + "a" * 32, "2020-01-01T00:00:00Z", "x" * 6000)
    second = _audit("aud_" + "b" * 32, "2020-01-02T00:00:00Z", "y" * 6000)
    save_audit(first)
    size = (tmp_path / "desk.sqlite").stat().st_size
    monkeypatch.setenv("MANTIS_MAX_DESK_BYTES", str(size))
    save_audit(second)
    assert get_audit(first.audit_id) is None
    kept = get_audit(second.audit_id)
    assert kept is not None
    assert kept.audit_id == second.audit_id
    assert (tmp_path / "desk.sqlite").stat().st_size <= size


def test_demo_desk_evicts_the_oldest_audit_at_thirty_two_mebibytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "desk.sqlite"
    monkeypatch.setenv("MANTIS_DB_PATH", str(path))
    monkeypatch.setenv("MANTIS_EXPOSURE", "demo")
    monkeypatch.delenv("MANTIS_MAX_DESK_BYTES", raising=False)
    assert desk_byte_cap() == DEMO_DESK_CAP_BYTES
    padding = "p" * (6 * 1024 * 1024)
    stored: list[str] = []
    for index in range(8):
        audit_id = "aud_" + f"{index:032x}"
        save_audit(_audit(audit_id, f"2020-01-{index + 1:02d}T00:00:00Z", padding))
        stored.append(audit_id)
        assert path.stat().st_size <= DEMO_DESK_CAP_BYTES
    assert get_audit(stored[0]) is None
    assert get_audit(stored[-1]) is not None
    assert path.stat().st_size <= DEMO_DESK_CAP_BYTES


def test_demo_desk_rejects_one_audit_larger_than_thirty_two_mebibytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import time

    from fastapi import HTTPException

    from app.main import _persist_audit

    path = tmp_path / "desk.sqlite"
    monkeypatch.setenv("MANTIS_DB_PATH", str(path))
    monkeypatch.setenv("MANTIS_EXPOSURE", "demo")
    monkeypatch.delenv("MANTIS_MAX_DESK_BYTES", raising=False)
    huge = _audit("aud_" + "d" * 32, "2020-01-09T00:00:00Z", "z" * (DEMO_DESK_CAP_BYTES + 1024))
    with pytest.raises(DeskStorageLimit):
        save_audit(huge)
    assert get_audit(huge.audit_id) is None
    with pytest.raises(HTTPException) as caught:
        _persist_audit(huge, time.perf_counter())
    assert caught.value.status_code == 429
    assert get_audit(huge.audit_id) is None


def test_one_audit_larger_than_the_cap_is_not_stored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "desk.sqlite"
    monkeypatch.setenv("MANTIS_DB_PATH", str(path))
    monkeypatch.setenv("MANTIS_EXPOSURE", "local")
    monkeypatch.setenv("MANTIS_MAX_DESK_BYTES", "4096")
    huge = _audit("aud_" + "c" * 32, "2020-01-03T00:00:00Z", "z" * 20000)
    with pytest.raises(DeskStorageLimit):
        save_audit(huge)
    assert get_audit(huge.audit_id) is None
    assert b"z" * 1000 not in path.read_bytes()
