"""Run deterministic application components against labelled inputs.

The expected amount is the label. ``app.money.calculate`` is the system under
test. It is not used to write the label.
"""

from __future__ import annotations

from decimal import Decimal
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


def _evidence_for(finding: dict[str, Any], evidence_items: list[dict[str, Any]], field: str) -> dict[str, Any] | None:
    matches = [item for item in evidence_items if item.get("field") == field]
    if len(matches) <= 1:
        return matches[0] if matches else None
    token = str(finding.get("finding_id", "")).split("-")[-1]
    for item in matches:
        if token and token in str(item.get("document_name", "")):
            return item
    return None


def _calculate_finding(finding: dict[str, Any], evidence_items: list[dict[str, Any]]) -> Any:
    fields = dict(finding.get("fields") or {})
    entity = finding.get("entity")
    if entity == "hourly_rate" and fields.get("invoiced_rate") and fields.get("contracted_rate"):
        kind = "unit_rate_overcharge"
        names = ["invoiced_rate", "contracted_rate"]
        if fields.get("quantity") is not None:
            names.append("quantity")
    elif entity == "travel" and fields.get("expenditure") and fields.get("limit"):
        kind = "spending_limit"
        names = ["expenditure", "limit"]
    else:
        return None
    inputs: list[MoneyInput] = []
    for name in names:
        item = _evidence_for(finding, evidence_items, name) or _evidence_for(finding, evidence_items, "invoiced_rate")
        if item is None or fields.get(name) is None:
            return None
        currency = None if name == "quantity" else "GBP"
        inputs.append(_input(name, str(fields[name]), str(item["document_name"]), int(item["page_number"]), str(item["quote"]), currency))
    return calculate(kind, inputs)


def financial_from_label(case: dict[str, Any]) -> dict[str, Any] | None:
    """Compare one labelled calculation with the production calculator."""
    calculation = case.get("expected_calculation") or {}
    findings = list(case.get("expected_findings") or [])
    if not calculation or not findings:
        return None
    produced_amounts: list[str | None] = []
    for finding in findings:
        produced = _calculate_finding(finding, list(case.get("expected_evidence") or []))
        if produced is None:
            return None
        produced_amounts.append(produced.amount if produced.effect == "discrepancy" else None)
    expected_amount = calculation.get("amount")
    if len(findings) == 1:
        produced_amount = produced_amounts[0]
        matches = produced_amount == expected_amount
    else:
        if any(amount is None for amount in produced_amounts):
            produced_amount = None
            matches = False
        else:
            total = sum((Decimal(amount) for amount in produced_amounts if amount is not None), Decimal("0.00"))
            produced_amount = f"{total.quantize(Decimal('0.01'))}"
            matches = produced_amount == expected_amount
    return {
        "case_id": case["case_id"],
        "expected_amount": expected_amount,
        "produced_amount": produced_amount,
        "produced_effect": "discrepancy" if matches else "review",
        "produced_status": "confirmed" if matches else "review",
        "amount_matches_label": matches,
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
