"""Release-safety checks for budgets, traces, checkpoints, and audit scope."""

from __future__ import annotations

import json
import threading
from decimal import Decimal
from pathlib import Path

import pytest

from app.checkpoints import AuditCheckpointer
from app.gateway import GatewayError, build_model, reserve_model_call, reset_for_tests
from app.graph import GroqModelRouter
from app.observe import duration_summary, note_duration, reset_process_metrics
from app.telemetry import finished_spans, reset_for_tests as reset_spans
from app.telemetry import span


def test_span_retention_is_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MANTIS_MAX_SPANS", "3")
    reset_spans()
    for _index in range(6):
        with span("audit.request", audit_id="aud_span"):
            pass
    assert len(finished_spans()) == 3


def test_duration_samples_are_bounded() -> None:
    reset_process_metrics()
    for _index in range(250):
        note_duration("model", 5)
    assert duration_summary("model")["count"] == 200


def test_concurrent_calls_share_the_process_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    reset_for_tests()
    monkeypatch.setenv("MANTIS_PROVIDER", "mock")
    monkeypatch.delenv("MANTIS_MOCK_FAILURE", raising=False)
    monkeypatch.setenv("MANTIS_MAX_PROCESS_CALLS", "1")
    monkeypatch.setenv("MANTIS_MAX_RETRIES", "0")
    first = build_model("aud_one")
    second = build_model("aud_two")
    failures: list[str] = []
    lock = threading.Lock()

    def _call(model: object) -> None:
        try:
            model.invoke("ok")  # type: ignore[attr-defined]
        except GatewayError as exc:
            with lock:
                failures.append(exc.failure)

    threads = [threading.Thread(target=_call, args=(model,)) for model in (first, second)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert failures == ["limit"]


def test_retries_share_the_call_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    reset_for_tests()
    monkeypatch.setenv("MANTIS_PROVIDER", "mock")
    monkeypatch.setenv("MANTIS_MOCK_FAILURE", "timeout")
    monkeypatch.setenv("MANTIS_MAX_RETRIES", "1")
    monkeypatch.setenv("MANTIS_MAX_PROCESS_CALLS", "1")
    model = build_model("aud_retry_budget")
    with pytest.raises(GatewayError) as caught:
        model.invoke("ok")
    assert caught.value.failure == "limit"


def test_secondary_model_shares_the_audit_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    reset_for_tests()
    monkeypatch.setenv("MANTIS_MAX_MODEL_CALLS", "1")

    class _Primary:
        def invoke(self, *_args: object, **_kwargs: object) -> None:
            raise TimeoutError("timed out")

    class _Secondary:
        called = False

        def invoke(self, *_args: object, **_kwargs: object) -> str:
            _Secondary.called = True
            return "called"

    router = GroqModelRouter(_Primary(), _Secondary(), "openai/gpt-oss-120b", "openai/gpt-oss-20b")
    router.audit_id = "aud_secondary"
    with pytest.raises(GatewayError) as caught:
        router.invoke([])
    assert caught.value.failure == "limit"
    assert _Secondary.called is False


def test_authentication_does_not_call_an_unapproved_model(monkeypatch: pytest.MonkeyPatch) -> None:
    reset_for_tests()
    monkeypatch.delenv("MANTIS_MAX_MODEL_CALLS", raising=False)

    class _Primary:
        def invoke(self, *_args: object, **_kwargs: object) -> None:
            error = RuntimeError("invalid api key")
            error.status_code = 401  # type: ignore[attr-defined]
            raise error

    class _Other:
        called = False

        def invoke(self, *_args: object, **_kwargs: object) -> str:
            _Other.called = True
            return "paid"

    router = GroqModelRouter(_Primary(), _Other(), "openai/gpt-oss-120b", "openai/gpt-oss-20b")
    router.audit_id = "aud_auth_budget"
    with pytest.raises(RuntimeError):
        router.invoke([])
    assert _Other.called is False


def test_quota_blocks_a_later_reserve(monkeypatch: pytest.MonkeyPatch) -> None:
    reset_for_tests()
    monkeypatch.setenv("MANTIS_PROVIDER", "mock")
    monkeypatch.setenv("MANTIS_MOCK_FAILURE", "quota")
    monkeypatch.setenv("MANTIS_MAX_RETRIES", "3")
    model = build_model("aud_quota_block")
    with pytest.raises(GatewayError) as caught:
        model.invoke("ok")
    assert caught.value.failure == "quota"
    with pytest.raises(GatewayError) as later:
        reserve_model_call("aud_later")
    assert later.value.failure == "quota"


def test_pickle_payload_inside_json_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "checkpoints.json"
    body = {
        "schema_version": 1,
        "threads": {
            "aud_abc": {
                "": {
                    "1": {
                        "checkpoint": {"type": "pickle", "data": "AAAA"},
                        "metadata": {"type": "json", "data": "e30="},
                        "parent": None,
                    }
                }
            }
        },
        "writes": [],
        "blobs": [],
    }
    raw = json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
    import hashlib

    envelope = {"schema_version": 1, "sha256": hashlib.sha256(raw).hexdigest(), "body": body}
    path.write_text(json.dumps(envelope), encoding="utf-8")
    saver = AuditCheckpointer(path)
    assert saver.persistent is False
    assert saver.holds("aud_abc") is False
    assert path.is_file()


def test_repository_audit_does_not_leak_another_audit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    url = f"sqlite:///{tmp_path / 'jobs.sqlite'}"
    monkeypatch.setenv("MANTIS_DATABASE_URL", url)
    from app.persistence import repository
    from app.persistence.session import reset_engines

    reset_engines()
    repository.enqueue(url=url)
    repository.enqueue(url=url)
    first = repository.claim("worker-a", url=url)
    second = repository.claim("worker-a", url=url)
    assert first and second
    first_fence = repository.get_job(first, url=url)["fence"]
    second_fence = repository.get_job(second, url=url)["fence"]
    audit_a = "aud_" + "aa" * 16
    audit_b = "aud_" + "bb" * 16
    repository.complete(
        first,
        audit_a,
        [{"summary": "A", "finding_state": "verified", "citations": [{"document_name": "a.pdf", "page_number": 1}], "calculation": {"amount": Decimal("10.00"), "currency": "GBP", "effect": "discrepancy"}}],
        [("a.pdf", "invoice")],
        owner="worker-a",
        fence=first_fence,
        url=url,
    )
    repository.complete(
        second,
        audit_b,
        [{"summary": "B", "finding_state": "verified", "citations": [{"document_name": "b.pdf", "page_number": 1}]}],
        [("b.pdf", "invoice")],
        owner="worker-a",
        fence=second_fence,
        url=url,
    )
    published = repository.published_audit(audit_a, url=url)
    assert published is not None
    rendered = json.dumps(published)
    assert "b.pdf" not in rendered
    assert "a.pdf" in rendered


def test_missing_embedding_cache_is_an_explicit_prerequisite(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FASTEMBED_CACHE_PATH", str(tmp_path / "empty-cache"))
    from app.model_cache import MODEL_ID, available, requirement_message

    assert MODEL_ID == "BAAI/bge-small-en-v1.5"
    assert available() is False
    message = requirement_message()
    assert "INTEGRATION PREREQUISITE UNAVAILABLE" in message
    assert "aa8f8b060edb00e03bfdd08813a2949946c8ba55" in message


def test_sqlite_backup_restores_records_while_the_connection_stays_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "source.sqlite"
    url = f"sqlite:///{source}"
    monkeypatch.setenv("MANTIS_DATABASE_URL", url)
    from app.persistence import repository
    from app.persistence.session import reset_engines

    reset_engines()
    repository.enqueue(url=url)
    job_id = repository.claim("worker-a", url=url)
    assert job_id
    fence = repository.get_job(job_id, url=url)["fence"]
    audit_id = "aud_" + "cc" * 16
    repository.complete(
        job_id,
        audit_id,
        [{
            "summary": "Rate gap",
            "finding_state": "verified",
            "citations": [{"document_name": "invoice.pdf", "page_number": 1}],
            "calculation": {"amount": Decimal("50.00"), "currency": "GBP", "effect": "discrepancy"},
        }],
        [("invoice.pdf", "invoice")],
        owner="worker-a",
        fence=fence,
        url=url,
    )
    upload = tmp_path / "files" / "invoice.pdf"
    upload.parent.mkdir()
    upload.write_bytes(b"%PDF-1.4 synthetic")
    checkpoint = tmp_path / "checkpoint.json"
    checkpoint.write_text("{}", encoding="utf-8")
    import sqlite3

    from app.backup import backup_sqlite

    held = sqlite3.connect(source)
    restored = tmp_path / "restored.sqlite"
    status = backup_sqlite(source, restored)
    assert held.execute("SELECT 1").fetchone() == (1,)
    held.close()
    assert status == "ok"
    reset_engines()
    found = repository.published_audit(audit_id, url=f"sqlite:///{restored}")
    assert found is not None
    assert found["findings"][0]["calculation"]["amount"] == "50.00"
    assert found["findings"][0]["evidence"][0]["page_number"] == 1
    assert found["documents"][0]["document_name"] == "invoice.pdf"
    assert found["job"]["state"] == "completed"
    check = sqlite3.connect(restored)
    review = check.execute(
        "SELECT status FROM stored_review WHERE audit_id = ?",
        (audit_id,),
    ).fetchone()
    check.close()
    assert review == ("pending",)
    assert upload.read_bytes().startswith(b"%PDF")
    assert not restored.samefile(upload)
