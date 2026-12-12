"""Release checks for the money rules. These are not a new benchmark."""

from __future__ import annotations

from app.money import calculate, calculation_for_finding, confirmed_financial_total
from app.schemas import Citation, Discrepancy, MoneyInput


def _input(
    name: str,
    amount: str,
    quote: str,
    *,
    currency: str | None = "GBP",
    document_name: str = "invoice.pdf",
) -> MoneyInput:
    return MoneyInput(
        name=name,  # type: ignore[arg-type]
        amount=amount,
        currency=currency,  # type: ignore[arg-type]
        document_name=document_name,
        page_number=1,
        quote=quote,
    )


def test_approval_threshold_never_enters_the_confirmed_total() -> None:
    finding = Discrepancy(
        category="policy_violation",
        severity="high",
        summary="The invoice total of £32900 exceeds £25000 and requires CFO approval.",
        citations=[
            Citation(document_name="invoice.pdf", page_number=1, quote="Invoice total: £32,900."),
            Citation(
                document_name="policy.pdf",
                page_number=1,
                quote="CFO approval is required for any single invoice over £25,000.",
            ),
        ],
    )
    calculation = calculation_for_finding(finding)
    assert calculation is not None
    assert calculation.effect == "information"
    assert calculation.amount == "7900.00"
    assert confirmed_financial_total([calculation]) is None
    rate = calculate(
        "unit_rate_overcharge",
        [
            _input("invoiced_rate", "160", "Hourly rate billed: £160/hr."),
            _input(
                "contracted_rate",
                "110",
                "The contracted hourly rate is £110/hr.",
                document_name="contract.pdf",
            ),
            _input("quantity", "10", "Hours worked: 10.", currency=None),
        ],
    )
    assert confirmed_financial_total([rate, calculation]) == "500.00"


def test_mixed_currency_missing_quantity_and_unsupported_claim_abstain() -> None:
    mixed = calculate(
        "unit_rate_overcharge",
        [
            _input("invoiced_rate", "160", "Hourly rate billed: £160/hr.", currency="USD"),
            _input(
                "contracted_rate",
                "110",
                "The contracted hourly rate is £110/hr.",
                document_name="contract.pdf",
            ),
            _input("quantity", "10", "Hours worked: 10.", currency=None),
        ],
    )
    assert mixed.status == "review"
    assert mixed.amount is None
    missing = calculate(
        "unit_rate_overcharge",
        [
            _input("invoiced_rate", "160", "Hourly rate billed: £160/hr."),
            _input(
                "contracted_rate",
                "110",
                "The contracted hourly rate is £110/hr.",
                document_name="contract.pdf",
            ),
        ],
    )
    assert missing.status == "review"
    assert missing.amount is None
    late = Discrepancy(
        category="policy_violation",
        severity="high",
        summary="A late fee of 4% exceeds the 2% maximum set by policy.",
        citations=[
            Citation(document_name="invoice.pdf", page_number=1, quote="Late fee of 4%."),
            Citation(document_name="policy.pdf", page_number=1, quote="Late fees above 2% are not allowed."),
        ],
    )
    assert calculation_for_finding(late) is None
    assert confirmed_financial_total([mixed, missing]) is None
