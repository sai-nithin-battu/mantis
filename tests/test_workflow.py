"""The n8n definition is validated as JSON. The steps run through the API."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.persistence.session import reset_engines
from app.persistence.worker import run_once
from app.workflow import classify_result, run_submission

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / "automation" / "n8n" / "mantis-audit.json"


def test_n8n_definition_is_import_shaped_and_has_no_secret() -> None:
    payload = json.loads(WORKFLOW.read_text(encoding="utf-8"))
    names = {node["name"] for node in payload["nodes"]}
    assert "Submit synthetic invoice" in names
    assert "Poll job status" in names
    assert "Classify the result" in names
    assert "Human-review record" in names
    assert "Completion record" in names
    for source, links in payload["connections"].items():
        assert source in names
        for branch in links["main"]:
            for link in branch:
                assert link["node"] in names
    rendered = WORKFLOW.read_text(encoding="utf-8")
    assert "sk-" not in rendered
    assert "gsk_" not in rendered
    assert payload["meta"]["executed"] is False
    assert "n8n-nodes-base.emailSend" not in rendered
    submit = next(node for node in payload["nodes"] if node["name"] == "Submit synthetic invoice")
    fields = submit["parameters"]["bodyParameters"]["parameters"]
    assert submit["typeVersion"] == 4.2
    assert [field["name"] for field in fields] == ["files", "files"]
    assert {field["parameterType"] for field in fields} == {"formBinaryData"}
    assert "MANTIS_API_TOKEN" in rendered
    assert "Bearer " in rendered and "Bearer ey" not in rendered


def test_classification_keeps_verified_and_unverified_apart() -> None:
    assert classify_result("failed", []) == "failed"
    assert classify_result("running", []) == "interrupted"
    assert classify_result("completed", [{"finding_state": "unverified"}]) == "human_review"
    assert classify_result("completed", [{"finding_state": "verified"}]) == "completed"
    mixed = [{"finding_state": "verified"}, {"finding_state": "unverified"}]
    assert classify_result("completed", mixed) == "human_review"


def test_api_workflow_uses_an_idempotency_key_and_bounds_polls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MANTIS_DATABASE_URL", f"sqlite:///{tmp_path / 'jobs.sqlite'}")
    monkeypatch.setenv("MANTIS_JOB_DIR", str(tmp_path / "files"))
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("MANTIS_LIVE_INFERENCE", raising=False)
    reset_engines()
    from app.main import app

    pdf = (ROOT / "sample_docs" / "invoice_q3.pdf").read_bytes()

    def _worker() -> None:
        run_once(lambda job_id: tmp_path / "files" / job_id)

    with TestClient(app) as client:
        first = run_submission(
            client,
            [("invoice_q3.pdf", pdf)],
            "synthetic-invoice-1",
            run_worker=_worker,
            max_polls=3,
        )
        second = client.post(
            "/api/jobs",
            files=[("files", ("invoice_q3.pdf", pdf, "application/pdf"))],
            headers={"Idempotency-Key": "synthetic-invoice-1"},
        )
    assert first["polls"] <= 3
    assert first["classification"] in {"completed", "human_review", "failed"}
    assert first["classification"] == classify_result(str(first["state"]), first["findings"])
    if first["classification"] == "human_review":
        assert first["notification"]["channel"] == "local-record"
    assert second.status_code == 200
    assert second.json()["id"] == first["job_id"]


def test_completed_job_publishes_findings_over_http(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MANTIS_DATABASE_URL", f"sqlite:///{tmp_path / 'jobs.sqlite'}")
    monkeypatch.setenv("MANTIS_JOB_DIR", str(tmp_path / "files"))
    reset_engines()
    from app.main import app
    from app.persistence import repository

    view, _created = repository.enqueue("audit-route", "d" * 64)
    repository.claim("worker-a")
    fence = repository.get_job(view["id"])["fence"]
    repository.complete(
        view["id"],
        "aud_" + "ab" * 16,
        [{"summary": "Rate gap", "finding_state": "verified", "calculation": {"amount": "200.00", "currency": "GBP", "effect": "discrepancy"}}],
        owner="worker-a",
        fence=fence,
    )
    waiting, _created = repository.enqueue("audit-route-waiting", "e" * 64)
    with TestClient(app) as client:
        published = client.get(f"/api/jobs/{view['id']}/audit")
        early = client.get(f"/api/jobs/{waiting['id']}/audit")
        missing = client.get("/api/jobs/missing/audit")
    assert published.status_code == 200
    assert published.json()["findings"][0]["finding_state"] == "verified"
    assert published.json()["findings"][0]["calculation"]["amount"] == "200.00"
    assert early.status_code == 409
    assert missing.status_code == 404


def test_polling_stops_and_records_an_interrupted_job(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MANTIS_DATABASE_URL", f"sqlite:///{tmp_path / 'jobs.sqlite'}")
    monkeypatch.setenv("MANTIS_JOB_DIR", str(tmp_path / "files"))
    reset_engines()
    from app.main import app

    pdf = (ROOT / "sample_docs" / "invoice_q3.pdf").read_bytes()
    with TestClient(app) as client:
        result = run_submission(
            client,
            [("invoice_q3.pdf", pdf)],
            "synthetic-invoice-wait",
            run_worker=lambda: None,
            max_polls=2,
        )
    assert result["polls"] == 2
    assert result["classification"] == "interrupted"
    assert result["notification"] is None
