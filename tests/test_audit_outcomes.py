"""Failure semantics for a hosted auditor. No live provider calls."""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import fitz
import pytest
from fastapi.testclient import TestClient
from app.database import get_metrics, init_db
from app.gateway import GatewayError, note_hosted_failure, reserve_model_call, reset_for_tests
from app.graph import DiscrepancyBatch
from app.main import _verification_rate
from app.observe import reset_process_metrics
from app.provider_errors import describe_provider_failure
def _pdf(lines: list[str]) -> bytes:
    document = fitz.open()
    page = document.new_page()
    y = 72.0
    for line in lines:
        page.insert_text(fitz.Point(54, y), line, fontsize=11, fontname="helv")
        y += 18
    payload = document.tobytes()
    document.close()
    return payload


def _files(parts: list[tuple[str, list[str]]]) -> list[tuple[str, tuple[str, bytes, str]]]:
    return [("files", (name, _pdf(lines), "application/pdf")) for name, lines in parts]


POLICY = ["Procurement policy.", "The contracted hourly rate is GBP 100 / hr."]
OVERCHARGE = ["Tax invoice INV-100", "Hourly rate billed: GBP 140 / hr.", "Hours worked: 5"]
CLEAN = ["Tax invoice INV-200", "Hourly rate billed: GBP 100 / hr.", "Hours worked: 5"]


class _HostedStandIn:
    """Extractor succeeds. Later calls raise the supplied provider error."""

    def __init__(self, exc: BaseException) -> None:
        self.exc = exc
        self.invocations = 0
        self.active_model = "openai/gpt-oss-120b"
        self.provider = "groq"
        self.execution_mode = "groq"
        self.degraded = False
        self.offline = False
        self.llm_inference = True
        self.used_fallback = False

    def invoke(self, messages: Any, **kwargs: Any) -> Any:
        self.invocations += 1
        if self.invocations == 1:
            return SimpleNamespace(content="Hourly rate billed: GBP 140 / hr.")
        raise self.exc

    def with_structured_output(self, _schema: Any) -> _HostedStandIn:
        return self


class _SchemaRejection(Exception):
    def __init__(self) -> None:
        super().__init__(
            "Generated JSON does not match the expected schema. "
            "Hourly rate billed: GBP 140 / hr. gsk_should_not_appear"
        )
        self.status_code = 400
        self.body = {
            "error": {
                "message": "prompt and GBP 140 invoice line",
                "code": "json_validate_failed",
            }
        }
        self.response = SimpleNamespace(
            status_code=400,
            headers={"x-request-id": "req_safe_correlation_1"},
        )


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("MANTIS_DB_PATH", str(tmp_path / "audits.db"))
    monkeypatch.setenv("MANTIS_RETRIEVAL_STRATEGY", "lexical")
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.setenv("MANTIS_PROVIDER", "offline")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("MANTIS_LIVE_INFERENCE", raising=False)
    monkeypatch.setattr("app.graph._ENV_FILE", tmp_path / "no.env")
    reset_for_tests()
    reset_process_metrics()
    from app.main import app

    with TestClient(app) as test_client:
        yield test_client
    reset_for_tests()


def test_auditor_schema_is_groq_strict_json() -> None:
    """The hosted auditor asks for strict JSON schema, not a tool call."""
    from langchain_core.utils.function_calling import convert_to_json_schema

    from app.graph import AuditorBatch, auditor_output_options
    from app.gateway import build_model, reset_for_tests

    schema = convert_to_json_schema(AuditorBatch, strict=True)

    def walk(node: object) -> None:
        if not isinstance(node, dict):
            return
        properties = node.get("properties")
        if isinstance(properties, dict):
            assert node.get("additionalProperties") is False
            assert set(properties) <= set(node.get("required") or [])
            for child in properties.values():
                walk(child)
        items = node.get("items")
        if isinstance(items, dict):
            walk(items)
        for child in node.get("anyOf") or []:
            walk(child)

    walk(schema)
    reset_for_tests()
    os.environ["MANTIS_PROVIDER"] = "groq"
    os.environ["MANTIS_LIVE_INFERENCE"] = "1"
    os.environ["GROQ_API_KEY"] = "not-a-real-key"
    try:
        model = build_model("aud_" + "ab" * 16)
        assert auditor_output_options(model) == {
        "method": "json_schema",
        "strict": True,
        "include_raw": True,
    }
    finally:
        os.environ.pop("MANTIS_LIVE_INFERENCE", None)
        os.environ.pop("GROQ_API_KEY", None)
        os.environ["MANTIS_PROVIDER"] = "offline"
        reset_for_tests()


def test_zero_evaluated_citations_have_no_rate() -> None:
    assert _verification_rate([], []) is None
    assert _verification_rate([{"document_name": "invoice.pdf", "page_number": 1, "text": "x"}], []) is None


def test_successful_clean_audit_confirms_no_loss(client: TestClient) -> None:
    response = client.post("/api/audit", files=_files([("invoice.pdf", CLEAN), ("policy.pdf", POLICY)]))
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "completed"
    assert body["financial_total_status"] == "confirmed"
    assert body["confirmed_financial_total"] is None
    assert body["scoring_label"] == "confirmed"
    assert body["provider_failures"] == []
    assert body["discrepancies"]
    assert body["discrepancies"][0]["impact_confirmed"] is False
    calculation = body["discrepancies"][0]["calculation"]
    assert calculation is None or calculation["effect"] != "discrepancy"
    assert body["citation_verification_rate"] == 1.0


def test_conflicting_contract_rates_withhold_the_total(client: TestClient) -> None:
    response = client.post(
        "/api/audit",
        files=_files(
            [
                ("invoice.pdf", OVERCHARGE),
                (
                    "policy.pdf",
                    [
                        "Procurement policy.",
                        "The contracted hourly rate is GBP 100 / hr.",
                        "The contracted hourly rate is GBP 120 / hr.",
                    ],
                ),
            ]
        ),
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "completed"
    assert body["confirmed_financial_total"] is None
    assert body["financial_total_status"] == "review"
    assert body["financial_total_reason"]
    assert "conflict" in body["financial_total_reason"].casefold() or "incompatible" in body["financial_total_reason"].casefold()
    assert body["discrepancies"]
    assert all(item["impact_confirmed"] is False for item in body["discrepancies"])


def test_genuine_verified_discrepancy_is_unchanged(client: TestClient) -> None:
    response = client.post("/api/audit", files=_files([("invoice.pdf", OVERCHARGE), ("policy.pdf", POLICY)]))
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "completed"
    assert body["financial_total_status"] == "confirmed"
    assert body["confirmed_financial_total"] == "200.00"
    assert body["citation_verification_rate"] == 1.0
    assert body["discrepancies"][0]["finding_state"] == "verified"
    assert body["discrepancies"][0]["impact_confirmed"] is True


def test_structured_output_failure_is_incomplete(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    stand_in = _HostedStandIn(_SchemaRejection())
    monkeypatch.setattr("app.graph.get_chat_model", lambda: stand_in)
    response = client.post("/api/audit", files=_files([("invoice.pdf", OVERCHARGE), ("policy.pdf", POLICY)]))
    assert response.status_code == 200, response.text
    body = response.json()
    text = json.dumps(body)
    assert body["status"] == "incomplete"
    assert body["discrepancies"] == []
    assert body["financial_total_status"] == "not_applicable"
    assert body["confirmed_financial_total"] is None
    assert body["scoring_label"] is None
    assert body["citation_verification_rate"] is None
    assert body["confirmed_risk_score"] is None
    assert [item["category"] for item in body["provider_failures"]] == ["invalid_response", "invalid_response"]
    assert body["provider_failures"][0]["http_status"] == 400
    assert body["provider_failures"][0]["provider_code"] == "json_validate_failed"
    assert body["provider_failures"][0]["stage"] == "auditor"
    assert body["provider_failures"][0]["model"] == "openai/gpt-oss-120b"
    assert body["provider_failures"][0]["retry_eligible"] is False
    assert body["provider_failures"][0]["provider_request_id"] == "req_safe_correlation_1"
    assert "gsk_should_not_appear" not in text
    assert "GBP 140" not in text
    stored = client.get("/api/audits").json()
    assert stored[0]["status"] == "incomplete"


def test_exhausted_model_call_budget_does_not_confirm_a_clean_invoice(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MANTIS_MAX_PROCESS_CALLS", "1")
    monkeypatch.setenv("MANTIS_MAX_MODEL_CALLS", "1")
    reset_for_tests()
    reserve_model_call("aud_budget")
    with pytest.raises(GatewayError) as raised:
        reserve_model_call("aud_budget")
    assert raised.value.failure == "limit"

    stand_in = _HostedStandIn(GatewayError("limit", "The per-audit model-call limit has been reached."))
    monkeypatch.setattr("app.graph.get_chat_model", lambda: stand_in)
    response = client.post("/api/audit", files=_files([("invoice.pdf", OVERCHARGE), ("policy.pdf", POLICY)]))
    body = response.json()
    assert response.status_code == 200
    assert stand_in.invocations == 2
    assert body["status"] == "incomplete"
    assert body["financial_total_status"] == "not_applicable"
    assert body["provider_failures"][0]["category"] == "limit"
    assert body["provider_failures"][0]["retry_eligible"] is False
    assert len(body["provider_failures"]) == 1


def test_authentication_failure_is_not_a_completed_audit(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MANTIS_PROVIDER", "mock")
    monkeypatch.setenv("MANTIS_MOCK_FAILURE", "authentication")
    response = client.post("/api/audit", files=_files([("invoice.pdf", OVERCHARGE), ("policy.pdf", POLICY)]))
    assert response.status_code == 503
    assert response.json()["detail"] == "The model call was not retried."
    assert "GBP 140" not in response.text


def test_quota_exhaustion_degrades_the_next_audit_instead_of_clearing_it(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MANTIS_PROVIDER", "mock")
    monkeypatch.setenv("MANTIS_MOCK_FAILURE", "quota")
    denied = client.post("/api/audit", files=_files([("invoice.pdf", OVERCHARGE), ("policy.pdf", POLICY)]))
    assert denied.status_code == 503

    monkeypatch.setenv("MANTIS_PROVIDER", "groq")
    monkeypatch.setenv("MANTIS_LIVE_INFERENCE", "1")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    response = client.post("/api/audit", files=_files([("invoice.pdf", OVERCHARGE), ("policy.pdf", POLICY)]))
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "degraded"
    assert body["degraded"] is True
    assert body["execution_mode"] == "offline"
    assert body["confirmed_financial_total"] == "200.00"
    assert body["financial_total_status"] == "confirmed"
    assert body["scoring_label"] is None
    assert body["discrepancies"][0]["finding_state"] == "verified"


def test_provider_record_drops_the_exception_text() -> None:
    record = describe_provider_failure(
        _SchemaRejection(),
        stage="auditor",
        model="openai/gpt-oss-120b",
        attempt=2,
    )
    text = json.dumps(record)
    assert "gsk_should_not_appear" not in text
    assert "GBP 140" not in text
    assert record["attempt"] == 2
    assert record["retry_eligible"] is False


def test_missing_citation_rate_is_left_out_of_the_average(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MANTIS_DB_PATH", str(tmp_path / "audits.db"))
    init_db()
    from app.database import get_connection

    confirmed = {"scoring_label": "confirmed", "citation_verification_rate": None, "discrepancies": []}
    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO audits (
                audit_id, status, risk_score, discrepancy_count,
                citation_verification_rate, latency_ms, documents_json,
                result_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("aud_" + "cd" * 16, "completed", 0, 0, None, 40, "[]", json.dumps(confirmed), "2026-12-07T04:00:00Z"),
        )
    metrics = get_metrics()
    assert metrics["confirmed_audit_count"] == 1
    assert metrics["avg_verification_rate"] == 0.0


def test_published_job_keeps_an_incomplete_audit_status(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    url = f"sqlite:///{tmp_path / 'jobs.sqlite'}"
    monkeypatch.setenv("MANTIS_DATABASE_URL", url)
    from app.persistence import repository
    from app.persistence.session import reset_engines

    reset_engines()
    view, _created = repository.enqueue(url=url)
    repository.claim("worker-a", url=url)
    fence = repository.get_job(view["id"], url=url)["fence"]
    repository.complete(
        view["id"],
        "aud_incomplete",
        [],
        [("invoice.pdf", "invoice")],
        owner="worker-a",
        fence=fence,
        url=url,
        audit_status="incomplete",
    )
    published = repository.published_audit("aud_incomplete", url=url)
    assert published is not None
    assert published["status"] == "incomplete"
    assert repository.get_job(view["id"], url=url)["state"] == "completed"
    reset_engines()


def test_tool_use_failed_is_not_retried_as_an_outage() -> None:
    from app.gateway import classify_failure

    class _Failure(Exception):
        status_code = 400

    failure = _Failure("tool_use_failed")
    assert classify_failure(failure) == "invalid_response"


def test_token_budget_stops_before_another_call(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.gateway import GatewayError, enforce_token_budget
    from app.observe import record_usage, reset_process_metrics

    reset_process_metrics()
    monkeypatch.setenv("MANTIS_MAX_PROCESS_TOKENS", "100")
    monkeypatch.setenv("MANTIS_MAX_OUTPUT_TOKENS", "32")
    record_usage({"input_tokens": 80, "output_tokens": 10, "total_tokens": 90}, provider="groq")
    with pytest.raises(GatewayError) as raised:
        enforce_token_budget("x" * 80)
    assert raised.value.failure == "limit"
    reset_process_metrics()


def test_direct_quota_note_opens_the_circuit() -> None:
    reset_for_tests()
    note_hosted_failure(GatewayError("quota", "mock quota exhaustion"))
    from app.gateway import circuit_open

    assert circuit_open() is True
    reset_for_tests()
