"""Rules-based stand-in used when ``GROQ_API_KEY`` is not configured.

It speaks the same two methods as the chat model (``invoke`` and
``with_structured_output``) and only quotes lines that appear in the
page-tagged documents. The verifier still checks those quotes.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from app.money import calculate
from app.schemas import Citation, Discrepancy, MoneyInput

# Stop at the next page tag or at the end of an untrusted-document wrapper.
# A later section must not be attributed to the page that came before it.
_PAGE_BLOCK = re.compile(
    r"\[document:\s*(?P<name>.*?)\s*\|\s*page:\s*(?P<page>\d+)\]\n"
    r"(?P<body>.*?)(?=\n\[document: |\n</untrusted_vendor_document>|\Z)",
    re.DOTALL,
)
_RATE = re.compile(r"£\s*([\d,]+(?:\.\d+)?)\s*/\s*hr", re.IGNORECASE)
_NET = re.compile(r"\bNet\s+(\d+)\b", re.IGNORECASE)
_MONEY = re.compile(r"£\s*([\d,]+(?:\.\d+)?)")
_HOURS = re.compile(r"hours worked:\s*([\d,]+(?:\.\d+)?)", re.IGNORECASE)
_LATE_FEE = re.compile(r"late fee of\s+(\d+(?:\.\d+)?)\s*%", re.IGNORECASE)
_LATE_CAP = re.compile(r"late fees above\s+(\d+(?:\.\d+)?)\s*%", re.IGNORECASE)
_THRESHOLD = re.compile(
    r"invoice over\s+£\s*([\d,]+(?:\.\d+)?)",
    re.IGNORECASE,
)
_TOTAL = re.compile(r"invoice total:\s*£\s*([\d,]+(?:\.\d+)?)", re.IGNORECASE)


@dataclass(frozen=True)
class _Hit:
    """One figure located on a specific source line."""

    document_name: str
    page_number: int
    line: str
    value: float
    raw: str


def _money(raw: str) -> float:
    return float(raw.replace(",", ""))


def _pages_from_tagged_text(tagged: str) -> list[tuple[str, int, str]]:
    """Recover ``(document_name, page_number, body)`` from tagged prompt text."""
    pages: list[tuple[str, int, str]] = []
    for match in _PAGE_BLOCK.finditer(tagged):
        pages.append((match.group("name").strip(), int(match.group("page")), match.group("body")))
    return pages


def _message_text(messages: Any) -> str:
    if isinstance(messages, str):
        return messages
    parts: list[str] = []
    for message in messages or []:
        content = getattr(message, "content", "")
        if isinstance(content, str):
            parts.append(content)
    return "\n".join(parts)


def _gbp(amount: float) -> str:
    if amount.is_integer():
        return f"£{int(amount):,}"
    return f"£{amount:,.2f}"


def _first_by_value(hits: list[_Hit]) -> list[_Hit]:
    """Keep the first line for each distinct numeric value."""
    chosen: list[_Hit] = []
    seen: set[float] = set()
    for hit in hits:
        if hit.value in seen:
            continue
        seen.add(hit.value)
        chosen.append(hit)
    return chosen


def _quote(body: str, start: int, end: int) -> str:
    """Return the source line, or the match itself when it crosses a line break.

    Whitespace is collapsed. The verifier compares case-insensitively after the
    same collapse, so the quote still has to come from this page.
    """
    if "\n" in body[start:end]:
        return " ".join(body[start:end].split())
    left = body.rfind("\n", 0, start) + 1
    right = body.find("\n", end)
    if right < 0:
        right = len(body)
    return " ".join(body[left:right].split())


def _hits(pages: list[tuple[str, int, str]], pattern: re.Pattern[str]) -> list[_Hit]:
    found: list[_Hit] = []
    for name, number, body in pages:
        for match in pattern.finditer(body):
            found.append(
                _Hit(
                    name,
                    number,
                    _quote(body, match.start(), match.end()),
                    _money(match.group(1)),
                    match.group(1),
                )
            )
    return found


def _collect_rates(pages: list[tuple[str, int, str]]) -> list[_Hit]:
    return _hits(pages, _RATE)


def _collect_terms(pages: list[tuple[str, int, str]]) -> list[_Hit]:
    return _hits(pages, _NET)


def _collect_money_lines(
    pages: list[tuple[str, int, str]],
    predicate: Any,
) -> list[_Hit]:
    hits: list[_Hit] = []
    for name, number, body in pages:
        for match in _MONEY.finditer(body):
            quote = _quote(body, match.start(), match.end())
            if not predicate(quote):
                continue
            hits.append(_Hit(name, number, quote, _money(match.group(1)), match.group(1)))
    return hits


def _hours(pages: list[tuple[str, int, str]]) -> _Hit | None:
    for name, number, body in pages:
        match = _HOURS.search(body)
        if match is not None:
            return _Hit(
                name,
                number,
                _quote(body, match.start(), match.end()),
                _money(match.group(1)),
                match.group(1),
            )
    return None


def _input(name: str, hit: _Hit, currency: str | None = "GBP") -> MoneyInput:
    return MoneyInput(
        name=name,  # type: ignore[arg-type]
        amount=hit.raw,
        currency=currency,  # type: ignore[arg-type]
        document_name=hit.document_name,
        page_number=hit.page_number,
        quote=hit.line,
    )


def _citation(hit: _Hit) -> Citation:
    return Citation(
        document_name=hit.document_name,
        page_number=hit.page_number,
        quote=hit.line,
    )


def review_tagged_text(tagged: str) -> list[Discrepancy]:
    """Cross-check rates, terms, travel, late fees, and approval thresholds."""
    pages = _pages_from_tagged_text(tagged)
    findings: list[Discrepancy] = []

    rates = _first_by_value(_collect_rates(pages))
    if len(rates) >= 2:
        low = min(rates, key=lambda hit: hit.value)
        high = max(rates, key=lambda hit: hit.value)
        if high.value > low.value:
            hours = _hours(pages)
            inputs = [_input("invoiced_rate", high), _input("contracted_rate", low)]
            citations = [_citation(high), _citation(low)]
            if hours is not None:
                inputs.append(_input("quantity", hours, None))
                citations.append(_citation(hours))
            calculation = calculate("unit_rate_overcharge", inputs)
            findings.append(
                Discrepancy(
                    category="pricing",
                    severity="high",
                    summary=(
                        f"An hourly rate of {_gbp(high.value)} is billed against "
                        f"a stated rate of {_gbp(low.value)}."
                    ),
                    financial_impact=None,
                    citations=citations,
                    calculation=calculation,
                    impact_confirmed=calculation.effect == "discrepancy",
                )
            )

    terms = _first_by_value(_collect_terms(pages))
    if len(terms) >= 2:
        shortest = min(terms, key=lambda hit: hit.value)
        longest = max(terms, key=lambda hit: hit.value)
        findings.append(
            Discrepancy(
                category="terms",
                severity="medium",
                summary=(
                    f"Payment terms of Net {shortest.value:g} do not match "
                    f"the stated Net {longest.value:g} terms."
                ),
                financial_impact=None,
                citations=[_citation(shortest), _citation(longest)],
            )
        )

    caps = _collect_money_lines(
        pages,
        lambda line: "travel" in line.casefold() and "cap" in line.casefold(),
    )
    charges = _collect_money_lines(
        pages,
        lambda line: "travel" in line.casefold() and "cap" not in line.casefold(),
    )
    if caps and charges:
        cap = min(caps, key=lambda hit: hit.value)
        for charge in charges:
            if charge.value > cap.value:
                calculation = calculate(
                    "spending_limit",
                    [_input("expenditure", charge), _input("limit", cap)],
                )
                findings.append(
                    Discrepancy(
                        category="policy_violation",
                        severity="high",
                        summary=(
                            f"Travel expenses of {_gbp(charge.value)} exceed "
                            f"the {_gbp(cap.value)} cap."
                        ),
                        financial_impact=None,
                        citations=[_citation(charge), _citation(cap)],
                        calculation=calculation,
                        impact_confirmed=calculation.effect == "discrepancy",
                    )
                )

    late_fees: list[_Hit] = []
    late_caps: list[_Hit] = []
    for name, number, body in pages:
        for fee in _LATE_FEE.finditer(body):
            late_fees.append(
                _Hit(name, number, _quote(body, fee.start(), fee.end()), float(fee.group(1)), fee.group(1))
            )
        for ceiling in _LATE_CAP.finditer(body):
            late_caps.append(
                _Hit(
                    name,
                    number,
                    _quote(body, ceiling.start(), ceiling.end()),
                    float(ceiling.group(1)),
                    ceiling.group(1),
                )
            )
    if late_fees and late_caps:
        ceiling = min(late_caps, key=lambda hit: hit.value)
        for fee in late_fees:
            if fee.value > ceiling.value:
                findings.append(
                    Discrepancy(
                        category="policy_violation",
                        severity="high",
                        summary=(
                            f"A late fee of {fee.value:g}% exceeds the "
                            f"{ceiling.value:g}% maximum set by policy."
                        ),
                        financial_impact=None,
                        citations=[_citation(fee), _citation(ceiling)],
                    )
                )

    thresholds: list[_Hit] = []
    totals: list[_Hit] = []
    for name, number, body in pages:
        for threshold in _THRESHOLD.finditer(body):
            thresholds.append(
                _Hit(
                    name,
                    number,
                    _quote(body, threshold.start(), threshold.end()),
                    _money(threshold.group(1)),
                    threshold.group(1),
                )
            )
        for total in _TOTAL.finditer(body):
            totals.append(
                _Hit(
                    name,
                    number,
                    _quote(body, total.start(), total.end()),
                    _money(total.group(1)),
                    total.group(1),
                )
            )
    if thresholds and totals:
        threshold = min(thresholds, key=lambda hit: hit.value)
        for total in totals:
            if total.value > threshold.value:
                calculation = calculate(
                    "spending_limit",
                    [_input("expenditure", total), _input("limit", threshold)],
                )
                findings.append(
                    Discrepancy(
                        category="policy_violation",
                        severity="high",
                        summary=(
                            f"The invoice total of {_gbp(total.value)} exceeds "
                            f"{_gbp(threshold.value)} and requires CFO approval."
                        ),
                        financial_impact=None,
                        citations=[_citation(total), _citation(threshold)],
                        calculation=calculation,
                        impact_confirmed=calculation.effect == "discrepancy",
                    )
                )

    return findings


def extract_facts(tagged: str) -> str:
    """List the commercial lines a reviewer needs, each tied to its page."""
    points: list[str] = []
    for name, number, body in _pages_from_tagged_text(tagged):
        for line in body.splitlines():
            stripped = line.strip()
            folded = stripped.casefold()
            if not stripped:
                continue
            if any(
                token in folded
                for token in ("£", "net ", "approval", "late fee", "hourly", "travel", "invoice total")
            ):
                points.append(f"- {name}, page {number}: {stripped}")
    if not points:
        return "No rates, payment terms, or policy rules were found in the documents."
    return "Commercial terms taken from the source pages:\n" + "\n".join(points)


class _StructuredReview:
    """Adapter so the auditor can call ``with_structured_output``."""

    def __init__(self, reviewer: OfflineReviewer) -> None:
        self._reviewer = reviewer

    def invoke(self, messages: Any) -> list[Discrepancy]:
        return review_tagged_text(_message_text(messages))


class OfflineReviewer:
    """Local replacement for ChatGroq. ``offline`` is always true."""

    offline: bool = True

    def invoke(self, messages: Any) -> Any:
        """Return extracted facts, or JSON when the auditor asks for a fallback."""
        text = _message_text(messages)
        if "Reply with one JSON object only" in text:
            payload = {
                "discrepancies": [item.model_dump() for item in review_tagged_text(text)]
            }
            content = json.dumps(payload)
        else:
            content = extract_facts(text)
        return type("OfflineMessage", (), {"content": content})()

    def with_structured_output(self, _schema: Any) -> _StructuredReview:
        return _StructuredReview(self)
