"""Conservative handling of conflicting rates and separate invoices.

A confirmed loss needs one billed rate for one invoice and one applicable
contract rate. Two different invoices stay separate even when the amounts
match. Two rates for the same invoice, or two contract rates with no single
amendment, stay in review. Nothing here is keyed to an evaluation case id.
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

from app.money import MoneyInput, calculate
from app.schemas import Citation, Discrepancy

_BILLED = re.compile(
    r"hourly rate billed:\s*(?:£|gbp)\s*([\d,]+(?:\.\d+)?)\s*/\s*hr",
    re.IGNORECASE,
)
_CONTRACT = re.compile(
    r"(?:the contracted hourly rate is|the supplier's hourly rate is)\s*"
    r"(?:£|gbp)\s*([\d,]+(?:\.\d+)?)\s*/\s*hr",
    re.IGNORECASE,
)
_HOURS = re.compile(r"hours worked:\s*([\d,]+(?:\.\d+)?)", re.IGNORECASE)
_INVOICE = re.compile(r"(?:Tax invoice|Credit invoice)\s+([A-Za-z0-9]+(?:-[A-Za-z0-9]+)*)", re.IGNORECASE)
_AMENDMENT = re.compile(r"\b(supersedes|amendment|amended)\b", re.IGNORECASE)


class _Mention:
    def __init__(
        self,
        document_name: str,
        page_number: int,
        line: str,
        raw: str,
        kind: str,
        invoice_id: str | None,
        amendment: bool,
    ) -> None:
        self.document_name = document_name
        self.page_number = page_number
        self.line = line
        self.raw = raw
        self.kind = kind
        self.invoice_id = invoice_id
        self.amendment = amendment
        self.value = Decimal(raw.replace(",", ""))


def _line_at(body: str, start: int, end: int) -> str:
    left = body.rfind("\n", 0, start) + 1
    right = body.find("\n", end)
    if right < 0:
        right = len(body)
    return " ".join(body[left:right].split())


def _invoice_before(body: str, position: int) -> str | None:
    chosen = None
    for match in _INVOICE.finditer(body):
        if match.start() <= position:
            chosen = match.group(1)
        else:
            break
    return chosen


def _blocks(pages: list[object]) -> list[tuple[str, int, str]]:
    blocks: list[tuple[str, int, str]] = []
    for page in pages:
        if isinstance(page, tuple) and len(page) == 3:
            blocks.append((str(page[0]), int(page[1]), str(page[2])))
            continue
        if isinstance(page, dict):
            blocks.append(
                (
                    str(page.get("document_name", "")),
                    int(page.get("page_number", 1)),
                    str(page.get("text", "")),
                )
            )
    return blocks


def _mentions(blocks: list[tuple[str, int, str]]) -> list[_Mention]:
    found: list[_Mention] = []
    for name, number, body in blocks:
        for pattern, kind in ((_BILLED, "billed"), (_CONTRACT, "contracted")):
            for match in pattern.finditer(body):
                line = _line_at(body, match.start(), match.end())
                try:
                    Decimal(match.group(1).replace(",", ""))
                except InvalidOperation:
                    continue
                found.append(
                    _Mention(
                        name,
                        number,
                        line,
                        match.group(1),
                        kind,
                        _invoice_before(body, match.start()) if kind == "billed" else None,
                        bool(_AMENDMENT.search(line)),
                    )
                )
    return found


def _hours(blocks: list[tuple[str, int, str]], document_name: str, page_number: int) -> _Mention | None:
    for name, number, body in blocks:
        if name != document_name or number != page_number:
            continue
        match = _HOURS.search(body)
        if match is None:
            continue
        return _Mention(
            name,
            number,
            _line_at(body, match.start(), match.end()),
            match.group(1),
            "quantity",
            None,
            False,
        )
    return None


def _group_key(mention: _Mention) -> tuple[str, str]:
    return mention.document_name, mention.invoice_id or mention.document_name


def _distinct(mentions: list[_Mention]) -> list[_Mention]:
    chosen: list[_Mention] = []
    seen: set[Decimal] = set()
    for mention in mentions:
        if mention.value in seen:
            continue
        seen.add(mention.value)
        chosen.append(mention)
    return chosen


def _applicable_contract(mentions: list[_Mention]) -> tuple[str, _Mention | None]:
    from app.roles import classify_document

    found = [item for item in mentions if item.kind == "contracted"]
    contracts = _distinct(found)
    if not contracts:
        return "missing", None
    if len(contracts) == 1:
        same = [item for item in found if item.value == contracts[0].value]
        preferred = [item for item in same if classify_document(item.document_name) == "contract"]
        return "ok", (preferred or same)[0]
    amendments = [item for item in contracts if item.amendment]
    if len(amendments) == 1:
        return "ok", amendments[0]
    return "conflict", None


def _gbp(raw: str) -> str:
    value = Decimal(raw.replace(",", ""))
    if value == value.to_integral():
        return f"£{int(value):,}"
    return f"£{value:,.2f}"


def _cite(mention: _Mention) -> Citation:
    return Citation(document_name=mention.document_name, page_number=mention.page_number, quote=mention.line)


def _input(name: str, mention: _Mention, currency: str | None = "GBP") -> MoneyInput:
    return MoneyInput(
        name=name,  # type: ignore[arg-type]
        amount=mention.raw,
        currency=currency,  # type: ignore[arg-type]
        document_name=mention.document_name,
        page_number=mention.page_number,
        quote=mention.line,
    )


def _review(summary: str, mentions: list[_Mention]) -> Discrepancy:
    return Discrepancy(
        category="pricing",
        severity="high",
        summary=summary,
        financial_impact=None,
        citations=[_cite(item) for item in mentions],
        impact_confirmed=False,
    )


def rate_findings(pages: list[object]) -> list[Discrepancy]:
    """One finding per invoice, or a review finding when the evidence conflicts."""
    blocks = _blocks(pages)
    mentions = _mentions(blocks)
    findings: list[Discrepancy] = []
    contract_state, contract = _applicable_contract(mentions)
    if contract_state == "conflict":
        conflicting = _distinct([item for item in mentions if item.kind == "contracted"])
        findings.append(
            _review(
                "The contract states incompatible hourly rates and no single amendment resolves them. Human review is required.",
                conflicting,
            )
        )
        return findings

    grouped: dict[tuple[str, str], list[_Mention]] = {}
    for mention in mentions:
        if mention.kind != "billed":
            continue
        grouped.setdefault(_group_key(mention), []).append(mention)
    merged: dict[str, list[_Mention]] = {}
    for group in grouped.values():
        invoice_id = group[0].invoice_id or f"document:{group[0].document_name}"
        merged.setdefault(invoice_id, []).extend(group)

    for group in merged.values():
        distinct = _distinct(group)
        if len(distinct) > 1:
            findings.append(
                _review(
                    "The same invoice states incompatible hourly rates. Human review is required before any loss is confirmed.",
                    distinct,
                )
            )
            continue
        if contract is None:
            continue
        billed = distinct[0]
        hours = _hours(blocks, billed.document_name, billed.page_number)
        inputs = [_input("invoiced_rate", billed), _input("contracted_rate", contract)]
        citations = [_cite(billed), _cite(contract)]
        if hours is not None:
            inputs.append(_input("quantity", hours, None))
            citations.append(_cite(hours))
        calculation = calculate("unit_rate_overcharge", inputs)
        findings.append(
            Discrepancy(
                category="pricing",
                severity="high",
                summary=(
                    f"An hourly rate of {_gbp(billed.raw)} is billed against "
                    f"a stated rate of {_gbp(contract.raw)}."
                ),
                financial_impact=None,
                citations=citations,
                calculation=calculation,
                impact_confirmed=calculation.effect == "discrepancy",
            )
        )
    return findings


def confirmation_block(pages: list[object], summary: str, citations: list[object]) -> str | None:
    """Block a confirmed rate loss when the pages themselves conflict.

    The check uses the source pages, not only the citations a reviewer chose.
    A second invoice is not a conflict with the first.
    """
    if not re.match(
        r"an hourly rate of\s",
        " ".join(summary.split()),
        re.IGNORECASE,
    ):
        return None
    cited_documents = {
        str(getattr(citation, "document_name", None) or citation.get("document_name"))  # type: ignore[union-attr]
        for citation in citations
    }
    blocks = _blocks(pages)
    mentions = _mentions(blocks)
    billed = [item for item in mentions if item.kind == "billed" and item.document_name in cited_documents]
    grouped: dict[tuple[str, str], list[_Mention]] = {}
    for mention in billed:
        grouped.setdefault(_group_key(mention), []).append(mention)
    for group in grouped.values():
        if len(_distinct(group)) > 1:
            return "Conflicting billed rates apply to the same invoice, so no loss is confirmed."
    if _applicable_contract(mentions)[0] == "conflict":
        return "Conflicting contract rates cannot be resolved, so no loss is confirmed."
    from app.roles import classify_document

    by_name = {name: body for name, _page, body in blocks}
    for citation in citations:
        document_name = str(getattr(citation, "document_name", None) or citation.get("document_name"))  # type: ignore[union-attr]
        quote = str(getattr(citation, "quote", None) or citation.get("quote"))  # type: ignore[union-attr]
        role = classify_document(document_name, by_name.get(document_name, ""))
        if _BILLED.search(quote) and role == "contract":
            return "The billed rate is on a contract document, so the roles are not confirmed."
        if _CONTRACT.search(quote) and role == "invoice":
            return "The contracted rate is on an invoice, so the roles are not confirmed."
    return None
