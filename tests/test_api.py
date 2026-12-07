"""API, parser, and verifier tests that do not call Groq."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.parser import extract_pages_from_pdf
from app.schemas import Citation, Discrepancy
from app.graph import verifier_node

ROOT = Path(__file__).resolve().parents[1]
VENDOR_CONTRACT = ROOT / "sample_docs" / "vendor_contract.pdf"
REAL_QUOTE = "The Supplier's hourly rate is £120/hr."


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """Serve the API against a temporary SQLite file and no Groq key."""
    monkeypatch.setenv("MANTIS_DB_PATH", str(tmp_path / "audits.db"))
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_MODEL", raising=False)
    monkeypatch.delenv("PINECONE_API_KEY", raising=False)
    monkeypatch.setattr("app.graph._ENV_FILE", tmp_path / "no.env")
    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


def test_health_returns_200(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "mantis", "exposure": "local"}


def test_parser_extracts_vendor_contract_and_rejects_corrupt_bytes() -> None:
    pages = extract_pages_from_pdf(VENDOR_CONTRACT.read_bytes(), VENDOR_CONTRACT.name)
    assert pages
    assert pages[0]["document_name"] == "vendor_contract.pdf"
    assert pages[0]["page_number"] == 1
    assert REAL_QUOTE in pages[0]["text"]

    with pytest.raises(ValueError):
        extract_pages_from_pdf(b"this is not a pdf", "corrupt.pdf")


def test_verifier_node_accepts_real_quotes_and_rejects_hallucinations() -> None:
    pages = extract_pages_from_pdf(VENDOR_CONTRACT.read_bytes(), VENDOR_CONTRACT.name)
    real = Discrepancy(
        category="pricing",
        severity="high",
        summary=REAL_QUOTE,
        financial_impact="£120 per hour",
        citations=[
            Citation(
                document_name="vendor_contract.pdf",
                page_number=1,
                quote=REAL_QUOTE,
            )
        ],
    )
    invented = Discrepancy(
        category="other",
        severity="low",
        summary="A waiver that does not appear in the contract.",
        citations=[
            Citation(
                document_name="vendor_contract.pdf",
                page_number=1,
                quote="The board waived £50,000 of fees.",
            )
        ],
    )
    state: dict[str, Any] = {
        "pages": pages,
        "extracted_facts": "",
        "raw_discrepancies": [real.model_dump(), invented.model_dump()],
        "verified_discrepancies": [],
        "risk_score": 0,
        "status_log": [],
    }
    result = verifier_node(state)
    verified = result["verified_discrepancies"]
    assert verified[0].citations[0].quote_on_page is True
    assert verified[0].verified is False
    assert verified[0].finding_state == "unverified"
    assert verified[1].citations[0].quote_on_page is False
    assert verified[1].verified is False


class _FakeGroq:
    """Stand-in whose structured reply quotes a line that is really on the page."""

    offline = False

    def invoke(self, messages: Any) -> Any:
        blob = " ".join(str(getattr(message, "content", "")) for message in messages)
        if "Extracted facts:" in blob:
            return Discrepancy(
                category="pricing",
                severity="high",
                summary="The agreement states an hourly rate of £120/hr.",
                financial_impact="£120 per hour",
                citations=[
                    Citation(
                        document_name="vendor_contract.pdf",
                        page_number=1,
                        quote=REAL_QUOTE,
                    )
                ],
            )
        return SimpleNamespace(content=f"Commercial term: {REAL_QUOTE}")

    def with_structured_output(self, _schema: Any) -> _FakeGroq:
        return self


def test_policy_index_retrieves_clauses_without_pinecone(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Indexing and retrieval use the in-memory LlamaIndex fallback when no key is set."""
    monkeypatch.delenv("PINECONE_API_KEY", raising=False)
    monkeypatch.setattr("app.graph._ENV_FILE", tmp_path / "no.env")
    from app.policy_index import (
        index_policy_pages,
        reset_local_policy_index,
        retrieve_policy_clauses,
    )
    from app.scope import AuditScope, new_audit_id

    reset_local_policy_index()
    scope = AuditScope(new_audit_id(), document_names=("procurement_policy.pdf",))
    indexed = index_policy_pages(
        "procurement_policy.pdf",
        [
            {
                "document_name": "procurement_policy.pdf",
                "page_number": 1,
                "text": (
                    "CFO approval is required for any single invoice over £25,000. "
                    "Late fees above 2% are banned."
                ),
            }
        ],
        scope,
    )
    assert indexed == 1
    clauses = retrieve_policy_clauses("What is the maximum late fee?", scope, top_k=3)
    assert clauses
    assert clauses[0]["doc_name"] == "procurement_policy.pdf"
    assert clauses[0]["page_number"] == 1
    assert "2%" in clauses[0]["text"]


def test_sample_audit_is_persisted_and_visible_in_metrics(client: TestClient) -> None:
    with patch("app.graph.get_chat_model", return_value=_FakeGroq()):
        response = client.post("/api/audit/sample")

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "completed"
    assert "vendor_contract.pdf" in body["documents_analysed"]
    assert body["discrepancies"]
    assert body["discrepancies"][0]["verified"] is False
    assert body["discrepancies"][0]["finding_state"] == "unverified"
    assert body["discrepancies"][0]["citations"][0]["quote_on_page"] is True
    assert body["risk_score"] == 0
    assert body["discrepancies"][0]["citations"][0]["quote"] == REAL_QUOTE
    assert body["citation_verification_rate"] == 1.0

    metrics = client.get("/api/metrics")
    assert metrics.status_code == 200
    payload = metrics.json()
    assert payload["total_audits"] == 1
    assert payload["avg_verification_rate"] == 1.0
