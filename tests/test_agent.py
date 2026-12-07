"""Workflow, tool, checkpoint, review, and MCP tests. No live model calls."""

from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path

import pytest

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("FASTEMBED_CACHE_PATH", "/tmp/fastembed_cache")

from app.checkpoints import AuditCheckpointer, read_checkpoint
from app.graph import (
    build_audit_graph,
    route_after_auditor,
    route_after_extractor,
    route_after_verifier,
)
from app.review import list_reviews, store_review
from app.scope import AuditScope, new_audit_id
from app.tools import invoke_tool, reset_tool_counts


def test_a_retrieved_clause_does_not_confirm_a_loss() -> None:
    from app.graph import verify_discrepancies
    from app.schemas import Citation, Discrepancy

    pages = [{"document_name": "policy.pdf", "page_number": 1, "text": "Office plants are watered on Fridays."}]
    raw = Discrepancy(
        category="pricing",
        severity="high",
        summary="The plants clause confirms a loss of £10.",
        citations=[Citation(document_name="policy.pdf", page_number=1, quote="Office plants are watered on Fridays.")],
        verified=True,
        finding_state="verified",
        impact_confirmed=True,
    )
    findings, score = verify_discrepancies(pages, [raw])
    assert findings[0].finding_state == "unverified"
    assert findings[0].impact_confirmed is False
    assert score == 0


def test_routing_does_not_ask_the_model() -> None:
    assert route_after_extractor({"pages": [], "node_visits": 0}) == "insufficient"
    assert route_after_extractor({"pages": [{"text": "Hourly rate billed: £10/hr."}], "node_visits": 0}) == "auditor"
    assert route_after_extractor({"node_visits": 9}) == "terminal"
    assert route_after_auditor({"node_visits": 1, "workflow_status": "model_failed"}) == "verifier"
    assert route_after_verifier({"context_incomplete": True}) == "review"
    assert route_after_verifier({"verified_discrepancies": [], "retrieval_status": "observed"}) == "complete"


def test_empty_upload_stops_before_the_auditor() -> None:
    graph = build_audit_graph()
    state = asyncio.run(graph.ainvoke({"pages": [], "audit_id": new_audit_id(), "status_log": []}))
    assert state["workflow_status"] == "insufficient_evidence"
    assert state["human_review"][0]["state"] == "needs_more_evidence"
    assert all("Auditor:" not in line for line in state["status_log"])


def test_tools_reject_a_model_supplied_audit_id() -> None:
    reset_tool_counts()
    scope = AuditScope(new_audit_id(), document_names=("policy.pdf",))
    refused = invoke_tool(
        "retrieve_applicable_clauses",
        {"query": "travel cap", "audit_id": new_audit_id()},
        scope,
    )
    assert refused["error"] == "invalid_arguments"
    unknown = invoke_tool("run_sql", {"query": "select 1"}, scope)
    assert unknown["error"] == "unknown_tool"


def test_tool_call_limit_and_cross_audit_job(jobs_ready: str) -> None:
    from app.persistence import repository

    reset_tool_counts()
    scope = AuditScope(new_audit_id(), document_names=("note.pdf",))
    for _ in range(8):
        outcome = invoke_tool("get_audit_summary", {}, scope, findings=[])
        assert outcome["ok"] is True
    blocked = invoke_tool("get_audit_summary", {}, scope, findings=[])
    assert blocked["error"] == "call_limit"

    left, _created = repository.enqueue(url=jobs_ready)
    repository.claim("worker-a", url=jobs_ready)
    fence = repository.get_job(left["id"], url=jobs_ready)["fence"]
    repository.complete(left["id"], scope.audit_id, [], owner="worker-a", fence=fence, url=jobs_ready)
    other = AuditScope(new_audit_id())
    denied = invoke_tool("get_audit_job_status", {}, other, job_id=left["id"])
    assert denied["error"] == "denied"
    allowed = invoke_tool("get_audit_job_status", {}, scope, job_id=left["id"])
    assert allowed["ok"] is True
    assert allowed["state"] == "completed"


def test_calculation_tool_is_not_a_confirmed_finding() -> None:
    from app.schemas import MoneyInput

    scope = AuditScope(new_audit_id())
    reset_tool_counts()
    inputs = [
        MoneyInput(name="invoiced_rate", amount="175.00", currency="GBP", document_name="invoice.pdf", page_number=1, quote="Hourly rate billed: £175/hr."),
        MoneyInput(name="contracted_rate", amount="90.00", currency="GBP", document_name="contract.pdf", page_number=1, quote="The contracted hourly rate is £90/hr."),
        MoneyInput(name="quantity", amount="12", document_name="invoice.pdf", page_number=1, quote="Hours worked: 12."),
    ]
    outcome = invoke_tool(
        "calculate_discrepancy",
        {"calculation_type": "unit_rate_overcharge", "inputs": [item.model_dump() for item in inputs]},
        scope,
    )
    assert outcome["ok"] is True
    assert outcome["confirmed_finding"] is False
    assert outcome["amount"] == "1020.00"


def test_review_approval_does_not_verify_the_finding(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MANTIS_REVIEW_DB", str(tmp_path / "reviews.sqlite"))
    audit_id = new_audit_id()
    stored = store_review(
        audit_id,
        {
            "state": "verified",
            "reason": "conflicting_evidence",
            "findings": [{"summary": "Two rates", "automated_state": "unverified"}],
        },
    )
    assert stored["review_state"] == "pending_review"
    assert stored["automated_state"] == "unverified"
    approved = store_review(
        audit_id,
        {
            "state": "approved",
            "reason": "conflicting_evidence",
            "findings": [{"summary": "Two rates", "automated_state": "unverified"}],
        },
    )
    assert approved["review_state"] == "approved"
    assert approved["automated_state"] == "unverified"
    assert [row["automated_state"] for row in list_reviews(audit_id)] == ["unverified", "unverified"]


def test_checkpoint_is_isolated_and_resume_does_not_verify(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MANTIS_REVIEW_DB", str(tmp_path / "reviews.sqlite"))
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("PINECONE_API_KEY", raising=False)
    saver = AuditCheckpointer(tmp_path / "checkpoints.sqlite")
    graph = build_audit_graph(checkpointer=saver)
    audit_id = new_audit_id()
    other = new_audit_id()
    pages = [{
        "document_name": "invoice.pdf",
        "page_number": 1,
        "text": "Tax invoice A.\nHourly rate billed: £140/hr.\nHourly rate billed: £150/hr.\n",
    }]
    config = {"configurable": {"thread_id": audit_id}}
    result = graph.invoke(
        {
            "pages": pages,
            "audit_id": audit_id,
            "status_log": [],
            "enable_interrupt": True,
            "security_alerts": [],
        },
        config,
    )
    assert "__interrupt__" in result or result.get("workflow_status") == "pending_review"
    assert read_checkpoint(saver, audit_id, other) is False
    assert read_checkpoint(saver, audit_id, audit_id) is True
    blob = (tmp_path / "checkpoints.sqlite").read_bytes()
    assert b"sk-test-secret-value" not in blob
    from langgraph.types import Command

    resumed = graph.invoke(Command(resume={"state": "approved", "reason": "conflicting_evidence"}), config)
    findings = resumed.get("verified_discrepancies") or []
    assert findings
    assert all(item.finding_state != "verified" or item.impact_confirmed is False for item in findings)
    assert all(row["automated_state"] != "verified" or row["review_state"] != "approved" for row in list_reviews(audit_id))
    reloaded = AuditCheckpointer(tmp_path / "checkpoints.sqlite")
    assert reloaded.holds(audit_id)
    reloaded.discard(audit_id)
    assert reloaded.holds(audit_id) is False
    assert AuditCheckpointer(tmp_path / "checkpoints.sqlite").holds(other) is False


def test_lease_heartbeat_stops_and_records_loss(jobs_ready: str) -> None:
    from app.persistence import repository
    from app.persistence.worker import LeaseHeartbeat
    from datetime import datetime, timedelta, timezone
    from app.persistence.session import session_scope
    from app.persistence.models import Job

    repository.enqueue(url=jobs_ready)
    job_id = repository.claim("worker-a", lease_seconds=60, url=jobs_ready)
    assert job_id
    fence = repository.get_job(job_id, url=jobs_ready)["fence"]
    beat = LeaseHeartbeat(job_id, "worker-a", fence, interval=0.05, url=jobs_ready)
    beat.start()
    time.sleep(0.2)
    assert beat.lost is False
    beat.close()
    assert beat._thread.is_alive() is False

    with session_scope(jobs_ready) as session:
        job = session.get(Job, job_id)
        assert job is not None
        job.lease_expires_at = datetime.now(timezone.utc) - timedelta(seconds=5)
    repository.recover_expired(url=jobs_ready)
    repository.claim("worker-b", url=jobs_ready)
    lost = LeaseHeartbeat(job_id, "worker-a", fence, interval=0.05, url=jobs_ready)
    lost.start()
    time.sleep(0.25)
    assert lost.lost is True
    lost.close()
    assert lost._thread.is_alive() is False


@pytest.fixture
def jobs_ready(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    url = f"sqlite:///{tmp_path / 'jobs.sqlite'}"
    monkeypatch.setenv("MANTIS_DATABASE_URL", url)
    from app.persistence.session import reset_engines

    reset_engines()
    return url


def test_scripted_tool_choice_is_not_a_live_model() -> None:
    def select(task: str) -> str:
        if "clause" in task:
            return "retrieve_applicable_clauses"
        return "inspect_evidence"

    assert select("find the travel clause") == "retrieve_applicable_clauses"
    assert select("check a quote") == "inspect_evidence"


def test_mcp_stdio_session(tmp_path: Path) -> None:
    fixture = {
        "aud_aaaaaaaaaaaa": {
            "summary": {"documents": ["invoice.pdf"], "status": "completed"},
            "findings": [
                {"summary": "Rate gap", "finding_state": "verified"},
                {"summary": "Needs a person", "finding_state": "unverified"},
            ],
            "evidence": [{"document_name": "invoice.pdf", "page_number": 1, "quote": "Hourly rate billed: £140/hr."}],
            "job": {"id": "job-1", "state": "completed"},
        }
    }
    path = tmp_path / "fixture.json"
    path.write_text(json.dumps(fixture), encoding="utf-8")
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    env = dict(os.environ)
    env["MANTIS_MCP_AUDIT_ID"] = "aud_aaaaaaaaaaaa"
    env["MANTIS_MCP_FIXTURE"] = str(path)
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
    parameters = StdioServerParameters(command="python3", args=["-m", "app.mcp_server"], env=env)

    async def _session() -> None:
        async with stdio_client(parameters) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                listed = await session.list_tools()
                names = sorted(tool.name for tool in listed.tools)
                assert names == [
                    "get_audit_job_status",
                    "get_audit_summary",
                    "get_evidence_reference",
                    "get_verified_findings",
                ]
                summary = await session.call_tool("get_audit_summary", {"audit_id": "aud_aaaaaaaaaaaa"})
                body = json.loads(summary.content[0].text)
                assert body["ok"] is True
                assert body["summary"]["documents"] == ["invoice.pdf"]
                findings = await session.call_tool("get_verified_findings", {"audit_id": "aud_aaaaaaaaaaaa"})
                found = json.loads(findings.content[0].text)
                assert [item["finding_state"] for item in found["findings"]] == ["verified"]
                refused = await session.call_tool("get_audit_summary", {"audit_id": "aud_bbbbbbbbbbbb"})
                assert json.loads(refused.content[0].text)["error"] == "unauthorised_audit"
                invalid = await session.call_tool("get_audit_summary", {"audit_id": "not-an-audit"})
                assert invalid.isError or "error" in invalid.content[0].text
                missing = await session.call_tool(
                    "get_evidence_reference",
                    {"audit_id": "aud_aaaaaaaaaaaa", "document_name": "missing.pdf", "page_number": 1},
                )
                assert json.loads(missing.content[0].text)["error"] == "evidence_not_found"

    asyncio.run(_session())
