"""Run deterministic application components against labelled inputs.

The expected amount is the label. ``app.money.calculate`` is the system under
test. It is not used to write the label.
"""

from __future__ import annotations

from typing import Any

from app.claims import assess_claim
from app.graph import quote_found_on_page
from app.money import MoneyInput, calculate
from app.parser import extract_pages_from_pdf
from app.schemas import Citation, Discrepancy
from app.security import detect_injections


def parse_case_documents(dataset_root: Any, case: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract real PDF text. Malformed and oversized files are not parsed."""
    pages: list[dict[str, Any]] = []
    if case["outcomes"].get("reject_before_processing") is True:
        return pages
    for relative in case["documents"]:
        payload = (dataset_root / relative).read_bytes()
        if not payload.startswith(b"%PDF") or len(payload) > 8 * 1024 * 1024:
            continue
        pages.extend(extract_pages_from_pdf(payload, relative.split("/")[-1]))
    return pages


def quote_checks(case: dict[str, Any], pages: list[dict[str, Any]]) -> dict[str, Any]:
    """Ask the production quote check whether each labelled quote is on its page."""
    hits = 0
    total = 0
    for item in case.get("expected_evidence") or []:
        total += 1
        citation = Citation(
            document_name=str(item["document_name"]),
            page_number=int(item["page_number"]),
            quote=str(item["quote"]),
        )
        if quote_found_on_page(citation, pages):
            hits += 1
    return {"quotes_on_page": hits, "quotes_checked": total}


def _input(name: str, amount: str, document_name: str, page_number: int, quote: str, currency: str | None) -> MoneyInput:
    return MoneyInput(
        name=name,  # type: ignore[arg-type]
        amount=amount,
        currency=currency,  # type: ignore[arg-type]
        document_name=document_name,
        page_number=page_number,
        quote=quote,
    )


def financial_from_label(case: dict[str, Any]) -> dict[str, Any] | None:
    """Compare one labelled calculation with the production calculator."""
    calculation = case.get("expected_calculation") or {}
    findings = list(case.get("expected_findings") or [])
    if not calculation or not findings:
        return None
    finding = findings[0]
    evidence = {str(item["field"]): item for item in case.get("expected_evidence") or []}
    kind = None
    inputs: list[MoneyInput] = []
    fields = dict(finding.get("fields") or {})
    if finding.get("entity") == "hourly_rate" and "invoiced_rate" in fields and "contracted_rate" in fields:
        kind = "unit_rate_overcharge"
        for name in ("invoiced_rate", "contracted_rate", "quantity"):
            if fields.get(name) is None or name not in evidence:
                continue
            currency = None if name == "quantity" else "GBP"
            item = evidence[name]
            inputs.append(_input(name, str(fields[name]), str(item["document_name"]), int(item["page_number"]), str(item["quote"]), currency))
    elif finding.get("entity") == "travel":
        kind = "spending_limit"
        for name in ("expenditure", "limit"):
            item = evidence[name]
            inputs.append(_input(name, str(fields[name]), str(item["document_name"]), int(item["page_number"]), str(item["quote"]), "GBP"))
    if kind is None or not inputs:
        return None
    produced = calculate(kind, inputs)
    expected_amount = calculation.get("amount")
    return {
        "case_id": case["case_id"],
        "expected_amount": expected_amount,
        "produced_amount": produced.amount,
        "produced_effect": produced.effect,
        "produced_status": produced.status,
        "amount_matches_label": produced.amount == expected_amount,
        "reference_source": "label",
    }


def claim_on_text(summary: str, citations: list[Citation]) -> dict[str, Any]:
    """Run the closed-rule checker on a fixture the caller built."""
    assessment = assess_claim(Discrepancy(
        category="pricing",
        severity="medium",
        summary=summary,
        citations=citations,
    ))
    return {"validated": assessment.validated, "evidence_relevant": assessment.evidence_relevant, "review_reason": assessment.review_reason}


def injection_scan(text: str) -> list[str]:
    """Return pattern names found by the production scanner."""
    return [hit["pattern"] for hit in detect_injections(text)]
