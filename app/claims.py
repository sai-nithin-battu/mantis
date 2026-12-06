"""Closed checks for a small set of commercial claims.

A quote on the page is not a validated claim. These patterns bind a value to
a named field in the summary and to the same field in a citation. A claim
outside this set is not confirmed. This is not a general reading of the
contract.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from app.schemas import Citation, Discrepancy

_EXCEPTION = re.compile(
    r"\b(unless|except|exception|notwithstanding|does not apply|waived)\b",
    re.IGNORECASE,
)
_BILLED_RATE = re.compile(
    r"hourly rate billed:\s*(?:£|gbp)\s*([\d,]+(?:\.\d+)?)\s*/\s*hr",
    re.IGNORECASE,
)
_CONTRACT_RATE = re.compile(
    r"(?:the contracted hourly rate is|the supplier's hourly rate is)\s*"
    r"(?:£|gbp)\s*([\d,]+(?:\.\d+)?)\s*/\s*hr",
    re.IGNORECASE,
)
_TRAVEL_CHARGE = re.compile(
    r"travel expenses:\s*(?:£|gbp)\s*([\d,]+(?:\.\d+)?)",
    re.IGNORECASE,
)
_TRAVEL_CAP = re.compile(
    r"cap on travel expenses is\s*(?:£|gbp)\s*([\d,]+(?:\.\d+)?)",
    re.IGNORECASE,
)
_LATE_FEE = re.compile(r"late fee of\s+([\d,]+(?:\.\d+)?)\s*%", re.IGNORECASE)
_LATE_MAX = re.compile(r"late fees above\s+([\d,]+(?:\.\d+)?)\s*%", re.IGNORECASE)
_INVOICE_TOTAL = re.compile(
    r"invoice total:\s*(?:£|gbp)\s*([\d,]+(?:\.\d+)?)",
    re.IGNORECASE,
)
_APPROVAL_LIMIT = re.compile(
    r"invoice over\s*(?:£|gbp)\s*([\d,]+(?:\.\d+)?)",
    re.IGNORECASE,
)
_SUMMARY_RATE = re.compile(
    r"^an hourly rate of\s*(?:£|gbp)\s*([\d,]+(?:\.\d+)?)\s+is billed against "
    r"a stated rate of\s*(?:£|gbp)\s*([\d,]+(?:\.\d+)?)\.?$",
    re.IGNORECASE,
)
_SUMMARY_TRAVEL = re.compile(
    r"^travel expenses of\s*(?:£|gbp)\s*([\d,]+(?:\.\d+)?)\s+exceed the\s*"
    r"(?:£|gbp)\s*([\d,]+(?:\.\d+)?)\s+cap\.?$",
    re.IGNORECASE,
)
_SUMMARY_LATE = re.compile(
    r"^a late fee of\s+([\d,]+(?:\.\d+)?)%\s+exceeds the\s+"
    r"([\d,]+(?:\.\d+)?)%\s+maximum set by policy\.?$",
    re.IGNORECASE,
)
_SUMMARY_TOTAL = re.compile(
    r"^the invoice total of\s*(?:£|gbp)\s*([\d,]+(?:\.\d+)?)\s+exceeds\s*"
    r"(?:£|gbp)\s*([\d,]+(?:\.\d+)?)\s+and requires cfo approval\.?$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ClaimAssessment:
    """The two claim questions, kept apart from citation existence.

    ``evidence_relevant`` means the citations contain the fields the summary
    names. ``validated`` means those fields support the stated relationship.
    A false result is an unconfirmed observation, not a finding that the
    claim is false.
    """

    evidence_relevant: bool
    validated: bool
    review_reason: str | None


def _prepare(text: str) -> str:
    return " ".join(text.replace("\u2019", "'").split())


def _decimal(raw: str) -> Decimal | None:
    try:
        return Decimal(raw.replace(",", ""))
    except InvalidOperation:
        return None


def _amount(pattern: re.Pattern[str], text: str) -> Decimal | None:
    match = pattern.search(_prepare(text))
    if match is None:
        return None
    return _decimal(match.group(1))


def _field(
    citations: list[Citation],
    pattern: re.Pattern[str],
) -> tuple[str, Decimal | None]:
    """Return one bound value, or why the field cannot be used."""
    found: list[Decimal] = []
    for citation in citations:
        amount = _amount(pattern, citation.quote)
        if amount is None:
            continue
        if _EXCEPTION.search(_prepare(citation.quote)):
            return "exception", None
        found.append(amount)
    if not found:
        return "missing", None
    if any(amount != found[0] for amount in found):
        return "conflict", None
    return "ok", found[0]


def _compare(
    citations: list[Citation],
    left_pattern: re.Pattern[str],
    right_pattern: re.Pattern[str],
    claimed_left: Decimal,
    claimed_right: Decimal,
    *,
    relation: str,
) -> ClaimAssessment:
    left_state, left = _field(citations, left_pattern)
    right_state, right = _field(citations, right_pattern)
    if "exception" in (left_state, right_state):
        return ClaimAssessment(
            True,
            False,
            "The evidence states an exception, so the breach is not confirmed.",
        )
    if "conflict" in (left_state, right_state):
        return ClaimAssessment(
            True,
            False,
            "The citations disagree about the same financial field.",
        )
    if left_state != "ok" or right_state != "ok" or left is None or right is None:
        return ClaimAssessment(
            False,
            False,
            "The citations do not contain both financial fields named in the claim.",
        )
    if left != claimed_left or right != claimed_right:
        return ClaimAssessment(
            True,
            False,
            "A cited value is not the field the claim assigns it to.",
        )
    holds = left > right if relation == "above" else left != right
    if not holds:
        return ClaimAssessment(
            True,
            False,
            "The cited values do not support the relationship in the claim.",
        )
    return ClaimAssessment(True, True, None)


def assess_claim(discrepancy: Discrepancy) -> ClaimAssessment:
    """Validate a structured claim. Any other wording stays unconfirmed."""
    summary = _prepare(discrepancy.summary)
    citations = list(discrepancy.citations)
    rate = _SUMMARY_RATE.match(summary)
    if rate is not None:
        billed = _decimal(rate.group(1))
        stated = _decimal(rate.group(2))
        if billed is None or stated is None:
            return ClaimAssessment(False, False, "A rate in the claim could not be read.")
        return _compare(
            citations,
            _BILLED_RATE,
            _CONTRACT_RATE,
            billed,
            stated,
            relation="differ",
        )
    travel = _SUMMARY_TRAVEL.match(summary)
    if travel is not None:
        charge = _decimal(travel.group(1))
        cap = _decimal(travel.group(2))
        if charge is None or cap is None:
            return ClaimAssessment(False, False, "A travel amount in the claim could not be read.")
        return _compare(
            citations,
            _TRAVEL_CHARGE,
            _TRAVEL_CAP,
            charge,
            cap,
            relation="above",
        )
    late = _SUMMARY_LATE.match(summary)
    if late is not None:
        fee = _decimal(late.group(1))
        ceiling = _decimal(late.group(2))
        if fee is None or ceiling is None:
            return ClaimAssessment(False, False, "A late-fee percentage could not be read.")
        return _compare(
            citations,
            _LATE_FEE,
            _LATE_MAX,
            fee,
            ceiling,
            relation="above",
        )
    total = _SUMMARY_TOTAL.match(summary)
    if total is not None:
        invoiced = _decimal(total.group(1))
        limit = _decimal(total.group(2))
        if invoiced is None or limit is None:
            return ClaimAssessment(False, False, "An invoice amount in the claim could not be read.")
        return _compare(
            citations,
            _INVOICE_TOTAL,
            _APPROVAL_LIMIT,
            invoiced,
            limit,
            relation="above",
        )
    return ClaimAssessment(
        False,
        False,
        "This observation is not covered by a validation rule, so it is not confirmed.",
    )


def claim_is_supported(discrepancy: Discrepancy) -> bool:
    """True only when a closed rule validates the claim."""
    return assess_claim(discrepancy).validated
