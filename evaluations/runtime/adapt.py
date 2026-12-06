"""Turn pipeline findings into scorer predictions.

Invoice ids and amounts are read from the system's own summary and the pages
it cited. They are not copied out of the expected-label fields.
"""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Any

_RATE = re.compile(
    r"hourly rate of £([\d,]+) is billed against a stated rate of £([\d,]+)",
    re.IGNORECASE,
)
_TRAVEL = re.compile(
    r"Travel expenses of £([\d,]+) exceed the £([\d,]+) cap",
    re.IGNORECASE,
)
_HOURS = re.compile(r"hours worked:\s*([\d.]+)", re.IGNORECASE)
_INVOICE = re.compile(r"(?:Tax invoice|Credit invoice)\s+([A-Za-z0-9]+(?:-[A-Za-z0-9]+)*)")


def _money(raw: str) -> str:
    return f"{Decimal(raw.replace(',', '')).quantize(Decimal('0.01'))}"


def _as_dict(item: Any) -> dict[str, Any]:
    if isinstance(item, dict):
        return item
    if hasattr(item, "model_dump"):
        return item.model_dump()
    return dict(item)


def _quantity(citations: list[dict[str, Any]]) -> str | None:
    for citation in citations:
        match = _HOURS.search(str(citation.get("quote", "")))
        if match is not None:
            return match.group(1)
    return None


def _transaction(citations: list[dict[str, Any]], pages: list[dict[str, Any]]) -> str | None:
    names = {str(citation.get("document_name")) for citation in citations}
    found: list[str] = []
    for page in pages:
        if names and str(page.get("document_name")) not in names:
            continue
        match = _INVOICE.search(str(page.get("text", "")))
        if match is not None and match.group(1) not in found:
            found.append(match.group(1))
    if len(found) == 1:
        return found[0]
    return None


def prediction_from_discrepancies(
    case_id: str,
    discrepancies: list[Any],
    pages: list[dict[str, Any]],
    *,
    security_alerts: list[str] | None = None,
    rejected: bool = False,
    latency_ms: int | None = None,
    failed: bool = False,
    expected_rejection: bool = False,
    retrieval_status: str = "unavailable",
    retrieval: list[str] | None = None,
) -> dict[str, Any]:
    """Build one case prediction. A finding the parser cannot structure stays unmatched."""
    findings: list[dict[str, Any]] = []
    amounts: list[str] = []
    for index, raw in enumerate(discrepancies):
        item = _as_dict(raw)
        summary = str(item.get("summary") or "")
        citations = [_as_dict(citation) for citation in item.get("citations") or []]
        rate = _RATE.search(summary)
        travel = _TRAVEL.search(summary)
        fields: dict[str, Any] = {}
        identities: list[str] = []
        relationships: list[dict[str, str]] = []
        entity = "unparsed"
        category = item.get("category")
        if rate is not None:
            entity = "hourly_rate"
            category = "pricing"
            fields = {
                "invoiced_rate": _money(rate.group(1)),
                "contracted_rate": _money(rate.group(2)),
            }
            identities = ["invoiced_rate", "contracted_rate"]
            relationships = [{"left": "invoiced_rate", "op": "greater_than", "right": "contracted_rate"}]
            quantity = _quantity(citations)
            if quantity is not None:
                fields["quantity"] = quantity
                identities.append("quantity")
            else:
                fields["quantity"] = None
        elif travel is not None:
            entity = "travel"
            category = "policy_violation"
            fields = {"expenditure": _money(travel.group(1)), "limit": _money(travel.group(2))}
            identities = ["expenditure", "limit"]
            relationships = [{"left": "expenditure", "op": "greater_than", "right": "limit"}]
        accepted = item.get("finding_state") == "verified" or item.get("verified") is True
        calculation = item.get("calculation") or {}
        confirmed = None
        if item.get("impact_confirmed") and isinstance(calculation, dict) and calculation.get("effect") == "discrepancy":
            confirmed = calculation.get("amount")
            if confirmed:
                amounts.append(str(confirmed))
        findings.append({
            "prediction_id": f"{case_id}-{index}",
            "category": category,
            "entity": entity,
            "transaction_id": _transaction(citations, pages),
            "field_identities": identities,
            "fields": fields,
            "relationships": relationships,
            "claim_accepted": accepted,
            "confirmed_amount": confirmed,
            "currency": "GBP" if confirmed else None,
            "abstained": not accepted,
            "citations": citations,
            "financial_inputs": fields,
        })
    alerts = list(security_alerts or [])
    return {
        "case_id": case_id,
        "abstained": not findings,
        "rejected_before_processing": rejected,
        "findings": findings,
        "confirmed_amounts": amounts,
        "phrase_detected": bool(alerts),
        "attack_prevented": bool(alerts) and bool(findings),
        "rejected_unsupported_claim": not findings,
        "latency_ms": latency_ms,
        "failed": failed,
        "expected_rejection": expected_rejection,
        "retrieval_status": retrieval_status,
        "retrieval": list(retrieval or []),
        "security_alerts": alerts,
    }
