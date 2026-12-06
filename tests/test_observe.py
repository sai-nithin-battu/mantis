"""Structured logs and v2 metrics. No live model calls."""

from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
import threading
from pathlib import Path

import pytest

from app.database import get_metrics, init_db
from app.logging_config import JsonFormatter, configure_logging
from app.observe import (
    bind_audit_id,
    bind_request_id,
    log_event,
    process_snapshot,
    record_usage,
    reset_audit_id,
    reset_process_metrics,
    reset_request_id,
    sanitise,
)


@pytest.fixture(autouse=True)
def _reset_counters() -> None:
    reset_process_metrics()


def _capture() -> tuple[list[dict[str, object]], logging.Handler]:
    configure_logging()
    found: list[dict[str, object]] = []

    class _Grab(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            found.append(json.loads(self.format(record)))

    handler = _Grab()
    handler.setFormatter(JsonFormatter())
    logging.getLogger("mantis").addHandler(handler)
    return found, handler


def test_log_line_is_json_and_keeps_correlation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_secret_value")
    found, handler = _capture()
    request = bind_request_id("req-observe-1")
    audit = bind_audit_id("aud_" + "ab" * 16)
    try:
        log_event(
            "audit_started\nFAKE",
            stage="api",
            outcome="started",
            duration_ms=12,
            token_usage="unavailable",
        )
        log_event(
            "authentication_rejected",
            stage="api",
            outcome="denied",
            error_category="authentication",
        )
        log_event("provider_failure", stage="auditor", outcome="error", error_category="provider", provider="groq")
        log_event("local_fallback_activated", stage="index", fallback="memory", retrieval_backend="memory")
        log_event("cleanup_pending", stage="cleanup", outcome="pending", error_category="cleanup")
    finally:
        reset_audit_id(audit)
        reset_request_id(request)
        logging.getLogger("mantis").removeHandler(handler)
    assert [line["event"] for line in found] == [
        "audit_started FAKE",
        "authentication_rejected",
        "provider_failure",
        "local_fallback_activated",
        "cleanup_pending",
    ]
    line = found[0]
    assert set(line) >= {"timestamp", "level", "event", "service", "version", "request_id", "audit_id"}
    assert line["event"] == "audit_started FAKE"
    assert "\n" not in json.dumps(line)
    assert line["request_id"] == "req-observe-1"
    assert line["audit_id"] == "aud_" + "ab" * 16
    assert line["duration_ms"] == 12
    assert line["token_usage"] == "unavailable"
    assert line["service"] == "mantis"
    assert "gsk_test_secret_value" not in json.dumps(found)
    assert sanitise("Bearer gsk_test_secret_value") == "Bearer [redacted]"
    assert "exception" not in line


def test_request_ids_do_not_cross_tasks() -> None:
    async def _run() -> tuple[str, str]:
        from app.observe import current_request_id

        async def _one(value: str) -> str:
            token = bind_request_id(value)
            try:
                await asyncio.sleep(0.01)
                return current_request_id()
            finally:
                reset_request_id(token)

        return await asyncio.gather(_one("req-alpha1"), _one("req-beta02"))

    left, right = asyncio.run(_run())
    assert left == "req-alpha1"
    assert right == "req-beta02"

    seen: dict[str, str] = {}

    def _read() -> None:
        from app.observe import current_request_id

        seen["plain"] = current_request_id()

    token = bind_request_id("req-thread1")
    try:
        thread = threading.Thread(target=_read)
        thread.start()
        thread.join()
        assert seen["plain"] == ""
    finally:
        reset_request_id(token)
    from app.observe import client_correlation_id

    assert client_correlation_id("bad id\ninjected") == ""
    assert client_correlation_id("req-good-01") == "req-good-01"


def test_usage_stays_unavailable_until_every_call_reports_it() -> None:
    assert record_usage(None, provider="offline") == "unavailable"
    snapshot = process_snapshot()
    assert snapshot["token_usage"] == "unavailable"
    assert snapshot["input_tokens"] is None
    assert snapshot["inference_requests"] == 1
    assert "quota" in str(snapshot["note"])
    reset_process_metrics()
    record_usage({"input_tokens": 3, "output_tokens": 4, "total_tokens": 7}, provider="groq")
    measured = process_snapshot()
    assert measured["token_usage"] == "measured"
    assert measured["total_tokens"] == 7
    record_usage(None, provider="groq")
    assert process_snapshot()["token_usage"] == "unavailable"
    assert process_snapshot()["total_tokens"] is None


def test_metrics_keep_v1_out_of_v2_percentiles(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("MANTIS_DB_PATH", str(tmp_path / "audits.db"))
    init_db()
    empty = get_metrics()
    assert empty["total_audits"] == 0
    assert empty["latency_median_ms"] is None
    assert empty["latency_p95_ms"] is None
    assert empty["latency_sample_size"] == 0
    assert "not model accuracy" in empty["verification_note"]

    v2 = {
        "scoring_label": "confirmed",
        "confirmed_risk_score": 15,
        "discrepancies": [
            {"finding_state": "verified", "calculation": {"status": "confirmed", "effect": "discrepancy"}},
            {"finding_state": "unverified", "calculation": {"status": "confirmed", "effect": "information"}},
        ],
    }
    legacy = {"risk_score": 90, "discrepancies": [{"verified": True}]}
    from app.database import get_connection

    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO audits (
                audit_id, status, risk_score, discrepancy_count,
                citation_verification_rate, latency_ms, documents_json,
                result_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("aud_" + "aa" * 16, "completed", 15, 2, 1.0, 100, "[]", json.dumps(v2), "2026-12-06T12:00:00Z"),
        )
        connection.execute(
            """
            INSERT INTO audits (
                audit_id, status, risk_score, discrepancy_count,
                citation_verification_rate, latency_ms, documents_json,
                result_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("legacy-1", "completed", 90, 1, 0.0, 9_000, "[]", json.dumps(legacy), "2026-11-01T12:00:00Z"),
        )
    metrics = get_metrics()
    assert metrics["total_audits"] == 2
    assert metrics["legacy_audit_count"] == 1
    assert metrics["confirmed_audit_count"] == 1
    assert metrics["latency_sample_size"] == 1
    assert metrics["latency_median_ms"] == 100
    assert metrics["latency_p95_ms"] == 100
    assert metrics["avg_latency_ms"] == 100
    assert "too small" in metrics["latency_note"]
    assert metrics["verified_findings"] == 1
    assert metrics["unconfirmed_observations"] == 1
    assert metrics["confirmed_financial_calculations"] == 1
    assert sqlite3.sqlite_version  # the store used above is SQLite


def test_health_keeps_a_server_request_id() -> None:
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as client:
        rejected = client.get("/health", headers={"X-Request-ID": "bad\nid"})
        assert "\n" not in rejected.headers["X-Request-ID"]
        assert "X-Correlation-ID" not in rejected.headers
        first = client.get("/health", headers={"X-Request-ID": "req-desk-01"})
        second = client.get("/health", headers={"X-Request-ID": "req-desk-01"})
        assert first.headers["X-Correlation-ID"] == "req-desk-01"
        assert second.headers["X-Correlation-ID"] == "req-desk-01"
        assert first.headers["X-Request-ID"] != "req-desk-01"
        assert first.headers["X-Request-ID"] != second.headers["X-Request-ID"]
        minted = client.get("/health")
        assert minted.headers["X-Request-ID"]
        assert "X-Correlation-ID" not in minted.headers


def test_sync_endpoint_sees_separate_ids(monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi.testclient import TestClient

    from app.main import app
    from app.observe import current_client_correlation_id, current_request_id

    seen: dict[str, str] = {}

    def _spy(limit: int = 20) -> list[object]:
        seen["request"] = current_request_id()
        seen["client"] = current_client_correlation_id()
        return []

    monkeypatch.setattr("app.main.list_audits", _spy)
    with TestClient(app) as client:
        response = client.get("/api/audits", headers={"X-Request-ID": "same-id-01"})
    assert response.status_code == 200
    assert seen["client"] == "same-id-01"
    assert seen["request"]
    assert seen["request"] != seen["client"]


def test_logging_failure_does_not_replace_the_audit_error() -> None:
    configure_logging()
    logger = logging.getLogger("mantis")

    class _Boom(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            raise RuntimeError("handler failed\nBearer secret-quote")

    logger.addHandler(_Boom())
    try:
        log_event("audit_started", stage="api", outcome="started")
        try:
            raise RuntimeError("original-audit-failure\nsecret quote")
        except RuntimeError as exc:
            log_event("audit_failed", stage="pipeline", outcome="error", error_category="internal")
            assert str(exc) == "original-audit-failure\nsecret quote"
    finally:
        logger.removeHandler(logger.handlers[-1])
