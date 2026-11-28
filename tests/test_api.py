"""API tests for the sample pack and upload validation."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from scripts.generate_samples import generate_samples


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("MANTIS_DB_PATH", str(tmp_path / "audits.db"))
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_MODEL", raising=False)
    monkeypatch.setattr("app.graph._ENV_FILE", tmp_path / "no.env")
    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


def test_health_and_desk(client: TestClient) -> None:
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok", "service": "mantis"}
    page = client.get("/")
    assert page.status_code == 200
    assert "Run 1-click sample audit" in page.text
    assert "Monitoring" in page.text


def test_sample_audit_verifies_citations_and_stores_metrics(client: TestClient) -> None:
    response = client.post("/api/audit/sample")
    assert response.status_code == 201, response.text
    assert response.headers["x-mantis-analysis"] == "offline"
    body = response.json()
    assert body["status"] == "completed"
    assert body["documents_analysed"] == [
        "vendor_contract.pdf",
        "invoice_q3.pdf",
        "procurement_policy.pdf",
    ]
    assert body["risk_score"] == 100
    assert body["citation_verification_rate"] == 1.0
    assert body["latency_ms"] >= 0
    summaries = {item["summary"] for item in body["discrepancies"]}
    assert any("£145" in summary for summary in summaries)
    assert any("Net 15" in summary for summary in summaries)
    assert any("Travel expenses" in summary for summary in summaries)
    assert any("4%" in summary for summary in summaries)
    assert any("CFO approval" in summary for summary in summaries)
    assert all(item["verified"] is True for item in body["discrepancies"])
    assert all(item["citations"] for item in body["discrepancies"])

    metrics = client.get("/api/metrics")
    assert metrics.status_code == 200
    assert metrics.json()["total_audits"] == 1
    history = client.get("/api/audits")
    assert history.status_code == 200
    assert history.json()[0]["audit_id"] == body["audit_id"]


def test_upload_rejects_a_non_pdf_and_accepts_the_sample_files(
    client: TestClient,
    tmp_path: Path,
) -> None:
    rejected = client.post(
        "/api/audit",
        files=[("files", ("notes.txt", b"not a pdf", "text/plain"))],
    )
    assert rejected.status_code == 400

    corrupt = client.post(
        "/api/audit",
        files=[("files", ("broken.pdf", b"%PDF-not-really", "application/pdf"))],
    )
    assert corrupt.status_code == 400

    sample_dir = generate_samples(tmp_path)
    uploads = []
    for path in sample_dir:
        uploads.append(("files", (path.name, path.read_bytes(), "application/pdf")))
    accepted = client.post("/api/audit", files=uploads)
    assert accepted.status_code == 201, accepted.text
    assert accepted.json()["citation_verification_rate"] == 1.0
