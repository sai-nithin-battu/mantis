"""Deterministic GBP calculations.

The model may name the inputs. It does not choose the confirmed amount.
Missing values are not invented, and a negative difference is not treated
as an error when it may be a credit note.
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

from app.schemas import Discrepancy, FinancialCalculation, MoneyInput

_TWOPLACES = Decimal("0.01")
_MAX_AMOUNT = Decimal("1000000000000")
_MAX_SCALE = 6
_HOURS = re.compile(r"hours worked:\s*([\d,]+(?:\.\d+)?)", re.IGNORECASE)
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
_INVOICE_TOTAL = re.compile(
    r"invoice total:\s*(?:£|gbp)\s*([\d,]+(?:\.\d+)?)",
    re.IGNORECASE,
)
_APPROVAL_LIMIT = re.compile(
    r"invoice over\s*(?:£|gbp)\s*([\d,]+(?:\.\d+)?)",
    re.IGNORECASE,
)
_NET = re.compile(
    r"net amount:\s*(?:£|gbp)\s*([\d,]+(?:\.\d+)?)",
    re.IGNORECASE,
)
_VAT_RATE = re.compile(r"vat rate:\s*([\d,]+(?:\.\d+)?)\s*%", re.IGNORECASE)
_GROSS = re.compile(
    r"gross amount:\s*(?:£|gbp)\s*([\d,]+(?:\.\d+)?)",
    re.IGNORECASE,
)


def quantize_money(value: Decimal) -> Decimal:
    """Round a money amount to pence with half-up rounding."""
    return value.quantize(_TWOPLACES, rounding=ROUND_HALF_UP)


def _parse(raw: str) -> Decimal | None:
    cleaned = raw.strip().replace("£", "").replace(",", "")
    if not cleaned or any(character in cleaned for character in "eE"):
        return None
    try:
        value = Decimal(cleaned)
    except InvalidOperation:
        return None
    if not value.is_finite():
        return None
    return value


def _decimal_scale(raw: str) -> int:
    cleaned = raw.strip().replace("£", "").replace(",", "")
    if "." not in cleaned:
        return 0
    return len(cleaned.split(".", 1)[1])


def _money_text(value: Decimal) -> str:
    return format(quantize_money(value), "f")


def _plain(value: Decimal) -> str:
    if value == value.to_integral():
        return str(value.to_integral())
    return format(value.normalize(), "f")


def _review(
    calculation_type: str,
    inputs: list[MoneyInput],
    reason: str,
    *,
    formula: str = "",
    unit_amount: str | None = None,
) -> FinancialCalculation:
    return FinancialCalculation(
        calculation_type=calculation_type,  # type: ignore[arg-type]
        inputs=inputs,
        formula=formula,
        amount=None,
        unit_amount=unit_amount,
        currency=None,
        status="review",
        effect="review",
        review_reason=reason,
    )


def _confirmed(
    calculation_type: str,
    inputs: list[MoneyInput],
    formula: str,
    amount: Decimal,
    *,
    unit_amount: str | None = None,
    effect: str | None = None,
) -> FinancialCalculation:
    rounded = quantize_money(amount)
    if effect is None:
        effect = "no_difference" if rounded == 0 else "discrepancy"
    return FinancialCalculation(
        calculation_type=calculation_type,  # type: ignore[arg-type]
        inputs=inputs,
        formula=formula,
        amount=_money_text(rounded),
        unit_amount=unit_amount,
        currency="GBP",
        status="confirmed",
        effect=effect,  # type: ignore[arg-type]
        review_reason=None,
    )


def _named(inputs: list[MoneyInput], name: str) -> list[MoneyInput]:
    return [item for item in inputs if item.name == name]


def _one(inputs: list[MoneyInput], name: str) -> tuple[str, MoneyInput | None]:
    found = _named(inputs, name)
    if not found:
        return "missing", None
    amounts = [_parse(item.amount) for item in found]
    if any(amount is None for amount in amounts):
        return "invalid", found[0]
    if any(amount != amounts[0] for amount in amounts):
        return "conflict", found[0]
    currencies = {item.currency for item in found}
    if len(currencies) > 1:
        return "mixed", found[0]
    return "ok", found[0]


def _gbp_problem(item: MoneyInput | None) -> str | None:
    if item is None:
        return "missing"
    if item.currency != "GBP":
        return "currency"
    parsed = _parse(item.amount)
    if parsed is None:
        return "invalid"
    if abs(parsed) > _MAX_AMOUNT:
        return "range"
    if _decimal_scale(item.amount) > _MAX_SCALE:
        return "precision"
    return None


def _problem_reason(problem: str) -> str:
    if problem == "currency":
        return "Currencies are mixed or not GBP. No conversion is applied."
    if problem == "range":
        return "An amount is outside the supported range."
    if problem == "precision":
        return "An amount has more precision than this calculator accepts."
    return "An amount could not be read as a monetary value."


def calculate(calculation_type: str, inputs: list[MoneyInput]) -> FinancialCalculation:
    """Run one approved calculation. Invalid inputs stay unconfirmed."""
    if calculation_type == "unit_rate_overcharge":
        return _unit_rate(inputs)
    if calculation_type == "spending_limit":
        return _limit(inputs)
    if calculation_type == "vat":
        return _vat(inputs)
    return _review(
        "unit_rate_overcharge",
        inputs or [
            MoneyInput(
                name="quantity",
                amount="0",
                document_name="unknown",
                page_number=1,
                quote="No calculation inputs were supplied.",
            )
        ],
        "This calculation type is not supported.",
    )


def _unit_rate(inputs: list[MoneyInput]) -> FinancialCalculation:
    kind = "unit_rate_overcharge"
    invoiced_state, invoiced = _one(inputs, "invoiced_rate")
    contracted_state, contracted = _one(inputs, "contracted_rate")
    quantity_state, quantity = _one(inputs, "quantity")
    if "conflict" in (invoiced_state, contracted_state, quantity_state):
        return _review(kind, inputs, "The same input is given conflicting values.")
    if invoiced_state == "invalid" or contracted_state == "invalid":
        return _review(kind, inputs, "A rate could not be read as a monetary amount.")
    if invoiced is None or contracted is None:
        return _review(kind, inputs, "The contracted rate or the invoiced rate is missing.")
    for item in (invoiced, contracted):
        problem = _gbp_problem(item)
        if problem is not None:
            return _review(kind, inputs, _problem_reason(problem))
    if (
        contracted.document_name == invoiced.document_name
        and contracted.page_number == invoiced.page_number
    ):
        return _review(
            kind,
            inputs,
            "The contracted rate and the invoiced rate are on the same page, so they are not confirmed as two sides of the transaction.",
        )
    invoiced_amount = _parse(invoiced.amount)
    contracted_amount = _parse(contracted.amount)
    if invoiced_amount is None or contracted_amount is None:
        return _review(kind, inputs, "A rate could not be read as a monetary amount.")
    if invoiced_amount < 0 or contracted_amount < 0:
        return _review(
            kind,
            inputs,
            "A negative rate is not confirmed as an overcharge. It may be a credit note.",
        )
    difference = invoiced_amount - contracted_amount
    unit = quantize_money(difference)
    formula_pair = f"({_money_text(invoiced_amount)} - {_money_text(contracted_amount)})"
    if difference < 0:
        return _review(
            kind,
            inputs,
            "The invoiced rate is below the contracted rate. This may be a credit note, so no overcharge is confirmed.",
            formula=formula_pair,
            unit_amount=_money_text(difference),
        )
    if quantity_state == "missing":
        return _review(
            kind,
            inputs,
            "Quantity is missing, so the total overcharge is not confirmed.",
            formula=formula_pair,
            unit_amount=_money_text(difference) if difference > 0 else None,
        )
    if quantity_state == "invalid" or quantity is None:
        return _review(kind, inputs, "The quantity could not be read.")
    if quantity.currency is not None:
        return _review(kind, inputs, "Quantity is not a currency amount.")
    quantity_amount = _parse(quantity.amount)
    if quantity_amount is None:
        return _review(kind, inputs, "The quantity could not be read.")
    if quantity_amount < 0:
        return _review(
            kind,
            inputs,
            "A negative quantity is not used. It may be a credit note.",
        )
    if (
        quantity.document_name != invoiced.document_name
        or quantity.page_number != invoiced.page_number
    ):
        return _review(
            kind,
            inputs,
            "The quantity is not from the same document and page as the invoiced rate.",
        )
    if _decimal_scale(quantity.amount) > _MAX_SCALE or (
        quantity_amount is not None and abs(quantity_amount) > _MAX_AMOUNT
    ):
        return _review(kind, inputs, "The quantity is outside the supported range or precision.")
    total = quantize_money(difference * quantity_amount)
    formula = f"{formula_pair} * {_plain(quantity_amount)}"
    return _confirmed(kind, inputs, formula, total, unit_amount=_money_text(unit))


def _limit(inputs: list[MoneyInput]) -> FinancialCalculation:
    kind = "spending_limit"
    spent_state, spent = _one(inputs, "expenditure")
    limit_state, limit = _one(inputs, "limit")
    if "conflict" in (spent_state, limit_state):
        return _review(kind, inputs, "The same input is given conflicting values.")
    if spent is None or limit is None:
        return _review(kind, inputs, "The expenditure or the approved limit is missing.")
    for item in (spent, limit):
        problem = _gbp_problem(item)
        if problem is not None:
            return _review(kind, inputs, _problem_reason(problem))
    if spent.document_name == limit.document_name and spent.quote == limit.quote:
        return _review(
            kind,
            inputs,
            "The expenditure and the limit come from the same line, so the rule is not confirmed.",
        )
    spent_amount = _parse(spent.amount)
    limit_amount = _parse(limit.amount)
    if spent_amount is None or limit_amount is None:
        return _review(kind, inputs, "An amount could not be read.")
    if spent_amount < 0 or limit_amount < 0:
        return _review(
            kind,
            inputs,
            "A negative amount is not confirmed as spend above a limit. It may be a credit note.",
        )
    excess = quantize_money(spent_amount - limit_amount)
    formula = f"{_money_text(spent_amount)} - {_money_text(limit_amount)}"
    if excess < 0:
        return _confirmed(kind, inputs, formula, Decimal("0.00"))
    return _confirmed(kind, inputs, formula, excess)


def _vat(inputs: list[MoneyInput]) -> FinancialCalculation:
    kind = "vat"
    if _named(inputs, "gross") and _named(inputs, "net"):
        return _review(
            kind,
            inputs,
            "Tax treatment is ambiguous because both a net and a gross amount were supplied.",
        )
    net_state, net = _one(inputs, "net")
    rate_state, rate = _one(inputs, "vat_rate")
    if "conflict" in (net_state, rate_state):
        return _review(kind, inputs, "The same input is given conflicting values.")
    if net is None or rate is None:
        return _review(kind, inputs, "VAT needs both the net amount and the rate.")
    net_problem = _gbp_problem(net)
    if net_problem is not None:
        return _review(kind, inputs, _problem_reason(net_problem))
    if net.document_name != rate.document_name or net.page_number != rate.page_number:
        return _review(
            kind,
            inputs,
            "The net amount and the VAT rate are not from the same document and page.",
        )
    if rate.currency is not None:
        return _review(kind, inputs, "The VAT rate is not a currency amount.")
    net_amount = _parse(net.amount)
    rate_amount = _parse(rate.amount)
    if net_amount is None or rate_amount is None:
        return _review(kind, inputs, "The net amount or the VAT rate could not be read.")
    if net_amount < 0 or rate_amount < 0:
        return _review(
            kind,
            inputs,
            "A negative net amount or VAT rate is not confirmed. The tax treatment needs review.",
        )
    tax = quantize_money(net_amount * rate_amount / Decimal("100"))
    if _decimal_scale(rate.amount) > 4:
        return _review(kind, inputs, "The VAT rate has more precision than this calculator accepts.")
    formula = f"{_money_text(net_amount)} * {_plain(rate_amount)} / 100"
    return _confirmed(kind, inputs, formula, tax, effect="information")


def _input_from_match(
    name: str,
    amount: str,
    currency: str | None,
    document_name: str,
    page_number: int,
    quote: str,
) -> MoneyInput:
    return MoneyInput(
        name=name,  # type: ignore[arg-type]
        amount=amount.replace(",", ""),
        currency=currency,  # type: ignore[arg-type]
        document_name=document_name,
        page_number=page_number,
        quote=quote,
    )


def sole_hours_line(text: str) -> str | None:
    """Return the only hours line on a page.

    Zero lines and more than one line both return None. The caller does not
    choose between them.
    """
    lines = [line.strip() for line in text.splitlines() if line.strip() and _HOURS.search(line)]
    if len(lines) != 1:
        return None
    return lines[0]


def _nonempty_lines(text: str) -> list[str]:
    return [" ".join(line.split()) for line in text.splitlines() if line.strip()]


def _invoice_sections(lines: list[str]) -> list[list[str]]:
    """Split a page on invoice headings. A page with none is one section."""
    sections: list[list[str]] = []
    current: list[str] = []
    for line in lines:
        if current and re.search(r"(?:tax invoice|credit invoice)\s+", line, re.IGNORECASE):
            sections.append(current)
            current = [line]
        else:
            current.append(line)
    if current:
        sections.append(current)
    return sections


def associated_hours_line(page_text: str, billed_quote: str) -> str | None:
    """Return the hours line that belongs to one cited billed rate.

    The hours line must sit on the line immediately before or after that rate,
    inside the same invoice section. A second hours line in that section is
    accepted only when it sits beside a different billed rate. Anything else
    stays unconfirmed.
    """
    quote = " ".join(billed_quote.split())
    if not quote:
        return None
    sections = _invoice_sections(_nonempty_lines(page_text))
    chosen: str | None = None
    for section in sections:
        indexes = [index for index, line in enumerate(section) if quote in line and _BILLED_RATE.search(line)]
        if len(indexes) != 1:
            continue
        if chosen is not None:
            return None
        rate_index = indexes[0]
        hours_indexes = [index for index, line in enumerate(section) if _HOURS.search(line)]
        adjacent = [index for index in hours_indexes if abs(index - rate_index) == 1]
        if len(adjacent) != 1:
            return None
        rate_indexes = [index for index, line in enumerate(section) if _BILLED_RATE.search(line)]
        for hours_index in hours_indexes:
            if hours_index in adjacent:
                continue
            owners = [
                index
                for index in rate_indexes
                if index != rate_index and abs(index - hours_index) == 1
            ]
            if len(owners) != 1:
                return None
        chosen = section[adjacent[0]]
    return chosen


def calculation_for_finding(discrepancy: Discrepancy) -> FinancialCalculation | None:
    """Build calculator inputs from the finding's own citations.

    The reported ``financial_impact`` string is ignored.
    """
    summary = " ".join(discrepancy.summary.replace("\u2019", "'").split())
    citations = discrepancy.citations
    if summary.casefold().startswith("an hourly rate of"):
        invoiced = contracted = None
        for citation in citations:
            text = citation.quote.replace("\u2019", "'")
            billed = _BILLED_RATE.search(text)
            agreed = _CONTRACT_RATE.search(text)
            if billed is not None and invoiced is None:
                invoiced = _input_from_match(
                    "invoiced_rate",
                    billed.group(1),
                    "GBP",
                    citation.document_name,
                    citation.page_number,
                    citation.quote,
                )
            if agreed is not None and contracted is None:
                contracted = _input_from_match(
                    "contracted_rate",
                    agreed.group(1),
                    "GBP",
                    citation.document_name,
                    citation.page_number,
                    citation.quote,
                )
        if invoiced is None or contracted is None:
            return None
        inputs = [invoiced, contracted]
        hours = None
        for citation in citations:
            match = _HOURS.search(citation.quote)
            if match is not None:
                hours = _input_from_match(
                    "quantity",
                    match.group(1),
                    None,
                    citation.document_name,
                    citation.page_number,
                    citation.quote,
                )
                break
        if hours is not None:
            inputs.append(hours)
        return calculate("unit_rate_overcharge", inputs)
    if summary.casefold().startswith("travel expenses of"):
        return _pair_calculation(
            citations,
            _TRAVEL_CHARGE,
            _TRAVEL_CAP,
        )
    if summary.casefold().startswith("the invoice total of"):
        return _pair_calculation(
            citations,
            _INVOICE_TOTAL,
            _APPROVAL_LIMIT,
            counts_as_loss=False,
        )
    if "vat" in summary.casefold():
        net = rate = gross = None
        for citation in citations:
            net_match = _NET.search(citation.quote)
            rate_match = _VAT_RATE.search(citation.quote)
            gross_match = _GROSS.search(citation.quote)
            if net_match is not None and net is None:
                net = _input_from_match(
                    "net",
                    net_match.group(1),
                    "GBP",
                    citation.document_name,
                    citation.page_number,
                    citation.quote,
                )
            if rate_match is not None and rate is None:
                rate = _input_from_match(
                    "vat_rate",
                    rate_match.group(1),
                    None,
                    citation.document_name,
                    citation.page_number,
                    citation.quote,
                )
            if gross_match is not None and gross is None:
                gross = _input_from_match(
                    "gross",
                    gross_match.group(1),
                    "GBP",
                    citation.document_name,
                    citation.page_number,
                    citation.quote,
                )
        inputs = [item for item in (net, rate, gross) if item is not None]
        if not inputs:
            return None
        return calculate("vat", inputs)
    return None


def _pair_calculation(
    citations: list,
    spent_pattern: re.Pattern[str],
    limit_pattern: re.Pattern[str],
    *,
    counts_as_loss: bool = True,
) -> FinancialCalculation | None:
    spent = limit = None
    for citation in citations:
        spent_match = spent_pattern.search(citation.quote)
        limit_match = limit_pattern.search(citation.quote)
        if spent_match is not None and spent is None:
            spent = _input_from_match(
                "expenditure",
                spent_match.group(1),
                "GBP",
                citation.document_name,
                citation.page_number,
                citation.quote,
            )
        if limit_match is not None and limit is None:
            limit = _input_from_match(
                "limit",
                limit_match.group(1),
                "GBP",
                citation.document_name,
                citation.page_number,
                citation.quote,
            )
    if spent is None or limit is None:
        return None
    result = calculate("spending_limit", [spent, limit])
    if counts_as_loss or result.effect != "discrepancy":
        return result
    return result.model_copy(
        update={
            "effect": "information",
            "review_reason": (
                "The amount above the approval threshold is not a confirmed loss."
            ),
        }
    )


def calculation_fingerprint(calculation: FinancialCalculation) -> tuple[str, ...]:
    """Identity used to stop the same confirmed amount being added twice."""
    parts = [calculation.calculation_type]
    for item in sorted(calculation.inputs, key=lambda entry: (entry.name, entry.document_name, entry.page_number)):
        parsed = _parse(item.amount)
        if parsed is None:
            shown = item.amount
        elif item.currency:
            shown = _money_text(parsed)
        else:
            shown = _plain(parsed)
        parts.append(
            "|".join(
                (
                    item.name,
                    shown,
                    item.currency or "",
                    item.document_name,
                    str(item.page_number),
                )
            )
        )
    return tuple(parts)


def _charged_place(calculation: FinancialCalculation) -> tuple[str, int] | None:
    """Document and page of the invoiced or spent side."""
    for name in ("invoiced_rate", "expenditure", "net"):
        for item in calculation.inputs:
            if item.name == name:
                return item.document_name, item.page_number
    return None


def summarise_financial_total(calculations: list[FinancialCalculation]) -> tuple[str | None, str, str | None]:
    """Sum confirmed losses once, or withhold the total when rules may overlap.

    A VAT figure and a zero difference are valid calculations. They are not
    losses, so they are not added. Two findings with the same evidence are
    one loss. Two invoices stay separate. Different rules on the same
    document and page are not added together.
    """
    losses: list[FinancialCalculation] = []
    for calculation in calculations:
        if calculation.status != "confirmed" or calculation.effect != "discrepancy":
            continue
        if calculation.amount is None or calculation.currency != "GBP":
            continue
        amount = _parse(calculation.amount)
        if amount is None or amount <= 0:
            continue
        losses.append(calculation)
    if not losses:
        return None, "confirmed", None
    places: dict[tuple[str, int], set[str]] = {}
    for calculation in losses:
        place = _charged_place(calculation)
        if place is None:
            return (
                None,
                "review",
                "A confirmed loss has no source document, so the total is withheld.",
            )
        places.setdefault(place, set()).add(calculation.calculation_type)
    if any(len(kinds) > 1 for kinds in places.values()):
        return (
            None,
            "review",
            "More than one rule applies to the same document and page, so the losses may overlap. The confirmed total is withheld.",
        )
    seen: set[tuple[str, ...]] = set()
    total = Decimal("0.00")
    for calculation in losses:
        key = calculation_fingerprint(calculation)
        if key in seen:
            continue
        seen.add(key)
        amount = _parse(calculation.amount or "")
        if amount is None:
            continue
        total += quantize_money(amount)
    return _money_text(total), "confirmed", None


def publish_financial_total(
    findings: list[Any],
) -> tuple[str | None, str, str | None]:
    """Publish a confirmed total, or withhold it when a rate conflict is unresolved.

    A finished clean audit has no conflict and stays ``confirmed`` with a null
    amount. A null amount is not used to hide an unresolved conflict.
    """
    calculations = [
        item.calculation
        for item in findings
        if getattr(item, "calculation", None) is not None
    ]
    amount, status, reason = summarise_financial_total(calculations)
    conflict = _unresolved_conflict(findings)
    if conflict is None:
        return amount, status, reason
    return None, "review", conflict


def _unresolved_conflict(findings: list[Any]) -> str | None:
    markers = (
        "conflicting contract",
        "conflicting billed",
        "incompatible hourly rates",
    )
    for item in findings:
        reason = getattr(item, "review_reason", None)
        summary = getattr(item, "summary", None)
        for text in (reason, summary):
            if not isinstance(text, str):
                continue
            folded = text.casefold()
            if any(marker in folded for marker in markers):
                return text
    return None


def confirmed_financial_total(calculations: list[FinancialCalculation]) -> str | None:
    """Return the confirmed loss total, or None when it is withheld or empty."""
    amount, status, _reason = summarise_financial_total(calculations)
    if status != "confirmed":
        return None
    return amount
