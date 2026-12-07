"""Model routing, checkpoints, traces, and the repository MCP mode.

Hosted inference stays off. Provider failures are mocks.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from app.checkpoints import AuditCheckpointer, CheckpointRejected
from app.gateway import GatewayError, build_model, reset_for_tests
from app.graph import withhold_incomplete_context
from app.observe import duration_summary, note_duration, process_snapshot, reset_process_metrics, set_gauge
from app.prompts import AUDITOR_ID, checksum, describe
from app.schemas import Citation, Discrepancy, FinancialCalculation, MoneyInput
from app.telemetry import finished_spans, reset_for_tests as reset_spans, span
from app.tokens import measure


def _finding(amount: str = "50.00") -> Discrepancy:
    return Discrepancy(
        category="pricing",
        severity="high",
        summary="The invoice rate is above the contracted rate.",
        citations=[
            Citation(
                document_name="invoice.pdf",
                page_number=1,
                quote="Hourly rate billed: £140/hr for the named role.",
            )
        ],
        verified=True,
        finding_state="verified",
        impact_confirmed=True,
        calculation=FinancialCalculation(
            calculation_type="spending_limit",
            inputs=[
                MoneyInput(
                    name="expenditure",
                    amount=amount,
                    currency="GBP",
                    document_name="invoice.pdf",
                    page_number=1,
                    quote="Hourly rate billed: £140/hr for the named role.",
                )
            ],
            formula="expenditure minus limit",
            amount=amount,
            currency="GBP",
            status="confirmed",
            effect="discrepancy",
        ),
    )


def test_unknown_provider_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MANTIS_PROVIDER", "openai")
    with pytest.raises(GatewayError) as caught:
        build_model()
    assert caught.value.failure == "configuration"


def test_live_inference_stays_off_without_the_switch(monkeypatch: pytest.MonkeyPatch) -> None:
    reset_for_tests()
    monkeypatch.setenv("MANTIS_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "gsk-test")
    monkeypatch.delenv("MANTIS_LIVE_INFERENCE", raising=False)
    model = build_model()
    assert model.execution_mode == "offline"
    assert model.llm_inference is False


def test_quota_stops_hosted_inference_without_a_paid_model(monkeypatch: pytest.MonkeyPatch) -> None:
    reset_for_tests()
    reset_process_metrics()
    monkeypatch.setenv("MANTIS_PROVIDER", "mock")
    monkeypatch.setenv("MANTIS_MOCK_FAILURE", "quota")
    monkeypatch.setenv("MANTIS_PAID_FALLBACK", "gpt-4o")
    model = build_model("aud_quota")
    with pytest.raises(GatewayError) as caught:
        model.invoke([])
    assert caught.value.failure == "quota"
    monkeypatch.setenv("MANTIS_PROVIDER", "groq")
    monkeypatch.setenv("MANTIS_LIVE_INFERENCE", "1")
    monkeypatch.setenv("GROQ_API_KEY", "gsk-test")
    monkeypatch.setenv("GROQ_MODEL", "openai/gpt-oss-120b")

    def _forbid(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("A hosted client was constructed after quota exhaustion.")

    monkeypatch.setattr("app.graph._build_groq", _forbid)
    degraded = build_model("aud_quota")
    assert degraded.execution_mode == "offline"
    assert degraded.degraded is True
    assert degraded.llm_inference is False


def test_authentication_is_not_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    reset_for_tests()
    reset_process_metrics()
    monkeypatch.setenv("MANTIS_PROVIDER", "mock")
    monkeypatch.setenv("MANTIS_MOCK_FAILURE", "authentication")
    monkeypatch.setenv("MANTIS_MAX_RETRIES", "3")
    model = build_model("aud_auth")
    with pytest.raises(GatewayError) as caught:
        model.invoke([])
    assert caught.value.failure == "authentication"
    assert process_snapshot()["retries"] == 0


def test_retries_stop_at_the_configured_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    reset_for_tests()
    reset_process_metrics()
    monkeypatch.setenv("MANTIS_PROVIDER", "mock")
    monkeypatch.setenv("MANTIS_MOCK_FAILURE", "rate_limit")
    monkeypatch.setenv("MANTIS_MAX_RETRIES", "1")
    model = build_model("aud_retry")
    with pytest.raises(GatewayError) as caught:
        model.invoke([])
    assert caught.value.failure == "rate_limit"
    assert process_snapshot()["retries"] == 1


def test_timeout_is_classified(monkeypatch: pytest.MonkeyPatch) -> None:
    reset_for_tests()
    monkeypatch.setenv("MANTIS_PROVIDER", "mock")
    monkeypatch.setenv("MANTIS_MOCK_FAILURE", "timeout")
    monkeypatch.setenv("MANTIS_MAX_RETRIES", "0")
    model = build_model("aud_timeout")
    with pytest.raises(GatewayError) as caught:
        model.invoke([])
    assert caught.value.failure == "timeout"


def test_invalid_structured_response_is_not_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    reset_for_tests()
    reset_process_metrics()
    monkeypatch.setenv("MANTIS_PROVIDER", "mock")
    monkeypatch.setenv("MANTIS_MOCK_FAILURE", "invalid_response")
    monkeypatch.setenv("MANTIS_MAX_RETRIES", "2")
    model = build_model("aud_schema")
    with pytest.raises(GatewayError) as caught:
        model.invoke("Return JSON")
    assert caught.value.failure == "invalid_response"
    assert process_snapshot()["retries"] == 0


def test_offline_review_is_not_labelled_as_model_inference(monkeypatch: pytest.MonkeyPatch) -> None:
    reset_for_tests()
    monkeypatch.delenv("MANTIS_PROVIDER", raising=False)
    model = build_model()
    assert model.execution_mode == "offline"
    assert model.provider == "offline"
    assert model.llm_inference is False


def test_disallowed_groq_model_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    reset_for_tests()
    monkeypatch.setenv("MANTIS_PROVIDER", "groq")
    monkeypatch.setenv("MANTIS_LIVE_INFERENCE", "1")
    monkeypatch.setenv("GROQ_API_KEY", "gsk-test")
    monkeypatch.setenv("GROQ_MODEL", "gpt-4o")
    with pytest.raises(GatewayError) as caught:
        build_model()
    assert caught.value.failure == "configuration"


def test_request_size_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    reset_for_tests()
    monkeypatch.setenv("MANTIS_PROVIDER", "mock")
    monkeypatch.delenv("MANTIS_MOCK_FAILURE", raising=False)
    monkeypatch.setenv("MANTIS_MAX_REQUEST_CHARS", "8")
    model = build_model("aud_size")
    with pytest.raises(GatewayError) as caught:
        model.invoke("this message is longer than eight characters")
    assert caught.value.failure == "limit"


def test_token_report_separates_estimate_from_provider_usage() -> None:
    report = measure("hello world", provider_usage={"input_tokens": 9, "output_tokens": 4})
    assert report["characters"] == len("hello world")
    assert report["estimated_tokens"] == len("hello world") // 4
    assert report["actual_tokens"] == 2
    assert report["token_count_method"] == "tiktoken_cl100k_base"
    assert report["provider_input_tokens"] == 9
    assert report["provider_output_tokens"] == 4
    assert report["estimate_is_provider_limit"] is False
    missing = measure("hello")
    assert missing["provider_input_tokens"] is None
    assert missing["actual_tokens"] is not None


def test_prompt_version_is_stable_and_rejects_an_unknown_id() -> None:
    first = describe(AUDITOR_ID, model="rules")
    second = describe(AUDITOR_ID, model="rules")
    assert first["prompt_version"] == "2"
    assert first["prompt_checksum"] == second["prompt_checksum"]
    assert first["prompt_checksum"] == checksum(
        __import__("app.prompts", fromlist=["auditor_text"]).auditor_text()
    )
    assert "£" not in first["prompt_checksum"]
    with pytest.raises(KeyError):
        describe("user-supplied", model="gpt-4o")


def test_trace_parent_is_preserved_and_document_text_is_not_an_attribute() -> None:
    reset_spans()
    secret = "Hourly rate billed: £140/hr for the named role."
    with span("audit.request", audit_id="aud_trace", prompt=secret):
        with span("model.inference", provider="offline", execution_mode="offline"):
            pass
    spans = finished_spans()
    by_name = {item.name: item for item in spans}
    assert by_name["model.inference"].parent is not None
    assert by_name["model.inference"].parent.span_id == by_name["audit.request"].context.span_id
    rendered = json.dumps({item.name: dict(item.attributes) for item in spans})
    assert secret not in rendered
    assert "prompt" not in rendered


def test_duration_without_samples_is_not_zero() -> None:
    reset_process_metrics()
    assert duration_summary("model")["median_ms"] is None
    assert duration_summary("model")["count"] == 0
    assert process_snapshot()["queue_depth"] is None
    set_gauge("queue_depth", 0)
    assert process_snapshot()["queue_depth"] == 0
    note_duration("model", 12)
    summary = duration_summary("model")
    assert summary["median_ms"] == 12
    assert "below 20" in str(summary["note"])


def test_exporter_failure_is_counted(monkeypatch: pytest.MonkeyPatch) -> None:
    reset_spans()
    reset_process_metrics()
    from app import telemetry

    class _Broken:
        def get_tracer(self, _name: str) -> object:
            raise RuntimeError("exporter down")

    telemetry._install()
    monkeypatch.setattr(telemetry, "_provider", _Broken())
    with span("audit.request", audit_id="aud_export"):
        pass
    assert process_snapshot()["exporter_failures"] == 1


def test_legacy_pickle_checkpoint_is_rejected_and_kept(tmp_path: Path) -> None:
    path = tmp_path / "checkpoints.sqlite"
    path.write_bytes(b"SQLite format 3\x00legacy-pickle")
    saver = AuditCheckpointer(path)
    assert saver.persistent is False
    assert saver.load_error
    assert saver.holds("aud_abc") is False
    assert path.read_bytes().startswith(b"SQLite format 3")


def test_modified_checkpoint_checksum_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "checkpoints.json"
    saver = AuditCheckpointer(path)
    saver.storage["aud_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"]["ns"]["cp"] = (
        ("json", b"{}"),
        ("json", b"{}"),
        None,
    )
    saver._save()
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["body"]["threads"]["aud_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"]["ns"]["cp"]["parent"] = "tampered"
    path.write_text(json.dumps(payload), encoding="utf-8")
    reloaded = AuditCheckpointer(path)
    assert reloaded.persistent is False
    assert reloaded.holds("aud_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa") is False
    assert path.is_file()
    mode = path.stat().st_mode & 0o777
    assert mode == 0o666 or mode == 0o600


def test_checkpoint_file_mode_is_restricted(tmp_path: Path) -> None:
    path = tmp_path / "checkpoints.json"
    saver = AuditCheckpointer(path)
    saver.storage["aud_bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"][""]["1"] = (
        ("json", b'{"values":{}}'),
        ("json", b"{}"),
        None,
    )
    saver._save()
    assert path.stat().st_mode & 0o777 == 0o600
    assert AuditCheckpointer(path).holds("aud_bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb") is True


def test_unrelated_omitted_amount_does_not_block_a_rate_finding() -> None:
    pages = [
        {"document_name": "invoice.pdf", "page_number": 1, "text": "Hourly rate billed: £140/hr."},
        {
            "document_name": "policy.pdf",
            "page_number": 2,
            "text": "The cap on travel expenses is £800 for every approved journey.",
        },
    ]
    omitted = [{"document_name": "policy.pdf", "page_number": 2, "clause_id": "cap"}]
    kept = withhold_incomplete_context([_finding("50.00")], omitted, True, pages)
    assert kept[0].finding_state == "verified"
    assert kept[0].impact_confirmed is True


def test_omitted_same_subject_amount_blocks_confirmation() -> None:
    pages = [
        {"document_name": "invoice.pdf", "page_number": 1, "text": "Hourly rate billed: £140/hr."},
        {
            "document_name": "contract.pdf",
            "page_number": 2,
            "text": "The contracted hourly rate is £100/hr for this role.",
        },
    ]
    omitted = [{"document_name": "contract.pdf", "page_number": 2}]
    withheld = withhold_incomplete_context([_finding("50.00")], omitted, True, pages)
    assert withheld[0].finding_state == "unverified"
    assert withheld[0].impact_confirmed is False


def test_available_unrelated_page_keeps_a_verified_amount() -> None:
    pages = [
        {"document_name": "invoice.pdf", "page_number": 1, "text": "Hourly rate billed: £140/hr."},
        {"document_name": "policy.pdf", "page_number": 3, "text": "Office plants are watered on Friday."},
    ]
    omitted = [{"document_name": "policy.pdf", "page_number": 3}]
    kept = withhold_incomplete_context([_finding("50.00")], omitted, True, pages)
    assert kept[0].finding_state == "verified"
    assert kept[0].calculation is not None
    assert kept[0].calculation.amount == "50.00"


def test_unavailable_omitted_page_requires_review() -> None:
    omitted = [{"document_name": "policy.pdf", "page_number": 2}]
    withheld = withhold_incomplete_context([_finding()], omitted, True, [])
    assert withheld[0].finding_state == "unverified"
    assert "unavailable" in (withheld[0].review_reason or "")


def test_repository_mcp_stdio_is_scoped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    url = f"sqlite:///{tmp_path / 'jobs.sqlite'}"
    monkeypatch.setenv("MANTIS_DATABASE_URL", url)
    from decimal import Decimal

    from app.persistence.session import reset_engines
    from app.persistence import repository

    reset_engines()
    repository.enqueue(url=url)
    job_id = repository.claim("worker-a", url=url)
    assert job_id
    fence = repository.get_job(job_id, url=url)["fence"]
    audit_id = "aud_" + "ab" * 16
    repository.complete(
        job_id,
        audit_id,
        [
            {
                "summary": "Rate gap",
                "finding_state": "verified",
                "citations": [{"document_name": "invoice.pdf", "page_number": 1}],
                "calculation": {"amount": Decimal("50.00"), "currency": "GBP", "effect": "discrepancy"},
            },
            {"summary": "Needs a person", "finding_state": "unverified", "citations": []},
        ],
        [("invoice.pdf", "invoice")],
        owner="worker-a",
        fence=fence,
        url=url,
    )
    import asyncio

    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    env = dict(os.environ)
    env["MANTIS_MCP_SOURCE"] = "repository"
    env["MANTIS_MCP_AUDIT_ID"] = audit_id
    env["MANTIS_DATABASE_URL"] = url
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
    parameters = StdioServerParameters(command="python3", args=["-m", "app.mcp_server"], env=env)

    async def _session() -> None:
        async with stdio_client(parameters) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                summary = await session.call_tool("get_audit_summary", {"audit_id": audit_id})
                body = json.loads(summary.content[0].text)
                assert body["ok"] is True
                assert body["source"] == "repository"
                assert body["summary"]["documents"][0]["document_name"] == "invoice.pdf"
                other = await session.call_tool("get_audit_summary", {"audit_id": "aud_" + "cd" * 16})
                refused = json.loads(other.content[0].text)
                assert refused["error"] == "unauthorised_audit"
                evidence = await session.call_tool(
                    "get_evidence_reference",
                    {"audit_id": audit_id, "document_name": "invoice.pdf", "page_number": 1},
                )
                reference = json.loads(evidence.content[0].text)
                assert reference["quote_stored"] is False
                assert "pdf" not in json.dumps(reference).lower() or reference["document_name"].endswith(".pdf")
                findings = await session.call_tool("get_verified_findings", {"audit_id": audit_id})
                found = json.loads(findings.content[0].text)
                assert len(found["findings"]) == 1
                assert found["source"] == "repository"

    asyncio.run(_session())


def test_fixture_mcp_source_stays_distinct() -> None:
    from app.mcp_server import _source

    assert _source() == "fixture"
