"""Turn raw prediction objects into the fields the matcher reads.

Wording is dropped. A missing amount stays missing. It is not rewritten as zero.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any


def canonical_amount(value: Any) -> str | None:
    """Return a two-decimal string, or None when the prediction omitted the amount."""
    if value is None or value == "":
        return None
    try:
        amount = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError(f"Amount {value!r} is not a decimal") from exc
    if not amount.is_finite():
        raise ValueError(f"Amount {value!r} is not finite")
    return f"{amount.quantize(Decimal('0.01'))}"


def normalise_finding(raw: dict[str, Any]) -> dict[str, Any]:
    """Keep identity fields and drop summary text so wording cannot create a match."""
    fields = dict(raw.get("fields") or {})
    normalised_fields: dict[str, Any] = {}
    for name, value in fields.items():
        if value is None or value == "":
            normalised_fields[name] = None
        elif name == "quantity":
            normalised_fields[name] = str(value)
        else:
            normalised_fields[name] = canonical_amount(value)
    return {
        "prediction_id": str(raw["prediction_id"]),
        "category": raw.get("category"),
        "entity": raw.get("entity"),
        "transaction_id": raw.get("transaction_id"),
        "field_identities": list(raw.get("field_identities") or []),
        "fields": normalised_fields,
        "relationships": list(raw.get("relationships") or []),
        "claim_accepted": bool(raw.get("claim_accepted", False)),
        "confirmed_amount": canonical_amount(raw.get("confirmed_amount")),
        "currency": raw.get("currency"),
        "abstained": bool(raw.get("abstained", False)),
        "citations": list(raw.get("citations") or []),
        "financial_inputs": {
            key: canonical_amount(amount)
            for key, amount in dict(raw.get("financial_inputs") or {}).items()
        },
    }


def normalise_prediction(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalise one case prediction. An omitted confirmed amount stays None."""
    return {
        "case_id": str(raw["case_id"]),
        "abstained": bool(raw.get("abstained", False)),
        "rejected_before_processing": bool(raw.get("rejected_before_processing", False)),
        "findings": [normalise_finding(item) for item in raw.get("findings") or []],
        "retrieval": list(raw.get("retrieval") or []),
        "retrieval_status": raw.get("retrieval_status") or "unavailable",
        "phrase_detected": raw.get("phrase_detected"),
        "attack_prevented": raw.get("attack_prevented"),
        "rejected_unsupported_claim": bool(raw.get("rejected_unsupported_claim", False)),
        "security_inconclusive": bool(raw.get("security_inconclusive", False)),
        "confirmed_amounts": [canonical_amount(item) for item in raw.get("confirmed_amounts") or []],
        "latency_ms": raw.get("latency_ms"),
        "failed": bool(raw.get("failed", False)),
        "expected_rejection": bool(raw.get("expected_rejection", False)),
    }
