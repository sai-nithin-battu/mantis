"""Decimal calculations with expected results chosen independently of the model."""

from __future__ import annotations

from decimal import Decimal

from app.graph import verify_discrepancies
from app.money import calculate, confirmed_financial_total, quantize_money, summarise_financial_total
from app.schemas import Citation, Discrepancy, MoneyInput


def _input(
    name: str,
    amount: str,
    quote: str,
    *,
    currency: str | None = "GBP",
    document_name: str = "invoice.pdf",
    page_number: int = 1,
) -> MoneyInput:
    return MoneyInput(
        name=name,  # type: ignore[arg-type]
        amount=amount,
        currency=currency,  # type: ignore[arg-type]
        document_name=document_name,
        page_number=page_number,
        quote=quote,
    )


def test_half_up_rounding_boundary() -> None:
    assert quantize_money(Decimal("10.005")) == Decimal("10.01")
    assert quantize_money(Decimal("10.004")) == Decimal("10.00")


def test_quantity_overcharge_is_500() -> None:
    result = calculate(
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
    assert result.status == "confirmed"
    assert result.amount == "500.00"
    assert result.currency == "GBP"
    assert result.formula == "(160.00 - 110.00) * 10"


def test_missing_quantity_confirms_only_the_unit_difference() -> None:
    result = calculate(
        "unit_rate_overcharge",
        [
            _input("invoiced_rate", "160.00", "Hourly rate billed: £160/hr."),
            _input(
                "contracted_rate",
                "110",
                "The contracted hourly rate is £110/hr.",
                document_name="contract.pdf",
            ),
        ],
    )
    assert result.status == "review"
    assert result.amount is None
    assert result.unit_amount == "50.00"
    assert result.review_reason is not None
    assert "quantity" in result.review_reason.casefold()


def test_spending_limit_excess_is_150() -> None:
    result = calculate(
        "spending_limit",
        [
            _input("expenditure", "650", "Eligible expenditure: £650."),
            _input("limit", "500", "Approved cap: £500.", document_name="policy.pdf"),
        ],
    )
    assert result.status == "confirmed"
    assert result.amount == "150.00"
    assert result.formula == "650.00 - 500.00"


def test_vat_on_net_100_at_20_percent_is_20() -> None:
    result = calculate(
        "vat",
        [
            _input("net", "100", "Net amount: £100."),
            _input("vat_rate", "20", "VAT rate: 20%.", currency=None),
        ],
    )
    assert result.status == "confirmed"
    assert result.effect == "information"
    assert result.amount == "20.00"
    assert result.formula == "100.00 * 20 / 100"


def test_mixed_currency_is_not_confirmed() -> None:
    result = calculate(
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
    assert result.status == "review"
    assert result.amount is None


def test_equal_rates_confirm_no_overcharge() -> None:
    result = calculate(
        "unit_rate_overcharge",
        [
            _input("invoiced_rate", "110", "Hourly rate billed: £110/hr."),
            _input(
                "contracted_rate",
                "110",
                "The contracted hourly rate is £110/hr.",
                document_name="contract.pdf",
            ),
            _input("quantity", "10", "Hours worked: 10.", currency=None),
        ],
    )
    assert result.status == "confirmed"
    assert result.effect == "no_difference"
    assert result.amount == "0.00"


def test_lower_invoiced_rate_is_a_possible_credit_not_an_error() -> None:
    result = calculate(
        "unit_rate_overcharge",
        [
            _input("invoiced_rate", "80", "Hourly rate billed: £80/hr."),
            _input(
                "contracted_rate",
                "110",
                "The contracted hourly rate is £110/hr.",
                document_name="contract.pdf",
            ),
            _input("quantity", "10", "Hours worked: 10.", currency=None),
        ],
    )
    assert result.status == "review"
    assert result.amount is None
    assert result.review_reason is not None
    assert "credit" in result.review_reason.casefold()


def test_zero_quantity_does_not_invent_a_unit() -> None:
    result = calculate(
        "unit_rate_overcharge",
        [
            _input("invoiced_rate", "160", "Hourly rate billed: £160/hr."),
            _input(
                "contracted_rate",
                "110",
                "The contracted hourly rate is £110/hr.",
                document_name="contract.pdf",
            ),
            _input("quantity", "0", "Hours worked: 0.", currency=None),
        ],
    )
    assert result.status == "confirmed"
    assert result.effect == "no_difference"
    assert result.amount == "0.00"
    assert result.formula == "(160.00 - 110.00) * 0"


def test_unsafe_numbers_and_mismatched_documents_stay_in_review() -> None:
    cases = [
        ("NaN", "invalid"),
        ("Infinity", "invalid"),
        ("-Infinity", "invalid"),
        ("1000000000001", "range"),
        ("1.1234567", "precision"),
        ("twelve", "invalid"),
    ]
    for amount, needle in cases:
        result = calculate(
            "spending_limit",
            [
                _input("expenditure", amount, f"Eligible expenditure: {amount}."),
                _input("limit", "500", "Approved cap: £500.", document_name="policy.pdf"),
            ],
        )
        assert result.status == "review", amount
        assert result.amount is None
        assert result.effect == "review"
        assert result.review_reason is not None
        if needle == "range":
            assert "range" in result.review_reason.casefold()
        if needle == "precision":
            assert "precision" in result.review_reason.casefold()
    negative_quantity = calculate(
        "unit_rate_overcharge",
        [
            _input("invoiced_rate", "160", "Hourly rate billed: £160/hr."),
            _input(
                "contracted_rate",
                "110",
                "The contracted hourly rate is £110/hr.",
                document_name="contract.pdf",
            ),
            _input("quantity", "-2", "Hours worked: -2.", currency=None),
        ],
    )
    assert negative_quantity.status == "review"
    assert "credit" in (negative_quantity.review_reason or "").casefold()
    wrong_invoice = calculate(
        "unit_rate_overcharge",
        [
            _input("invoiced_rate", "160", "Hourly rate billed: £160/hr."),
            _input(
                "contracted_rate",
                "110",
                "The contracted hourly rate is £110/hr.",
                document_name="contract.pdf",
            ),
            _input(
                "quantity",
                "10",
                "Hours worked: 10.",
                currency=None,
                document_name="other-invoice.pdf",
            ),
        ],
    )
    assert wrong_invoice.status == "review"
    assert "same document" in (wrong_invoice.review_reason or "").casefold()
    same_page = calculate(
        "unit_rate_overcharge",
        [
            _input("invoiced_rate", "160", "Hourly rate billed: £160/hr."),
            _input("contracted_rate", "110", "The contracted hourly rate is £110/hr."),
            _input("quantity", "10", "Hours worked: 10.", currency=None),
        ],
    )
    assert same_page.status == "review"
    assert "same page" in (same_page.review_reason or "").casefold()
    vat_boundary = calculate(
        "vat",
        [
            _input("net", "10.025", "Net amount: £10.025."),
            _input("vat_rate", "20", "VAT rate: 20%.", currency=None),
        ],
    )
    assert vat_boundary.effect == "information"
    assert vat_boundary.amount == "2.01"
    assert confirmed_financial_total([vat_boundary]) is None


def test_invalid_amount_and_ambiguous_tax_stay_in_review() -> None:
    invalid = calculate(
        "spending_limit",
        [
            _input("expenditure", "not-money", "Eligible expenditure: none."),
            _input("limit", "500", "Approved cap: £500."),
        ],
    )
    assert invalid.status == "review"
    assert invalid.amount is None
    ambiguous = calculate(
        "vat",
        [
            _input("net", "100", "Net amount: £100."),
            _input("gross", "120", "Gross amount: £120."),
            _input("vat_rate", "20", "VAT rate: 20%.", currency=None),
        ],
    )
    assert ambiguous.status == "review"
    assert ambiguous.amount is None
    assert ambiguous.review_reason is not None
    assert "ambiguous" in ambiguous.review_reason.casefold()


def test_duplicate_and_separate_invoices_and_overlapping_rules() -> None:
    first = calculate(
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
    second = calculate(
        "unit_rate_overcharge",
        [
            _input("invoiced_rate", "160.00", "Hourly rate billed: £160.00/hr."),
            _input(
                "contracted_rate",
                "110.00",
                "The contracted hourly rate is £110/hr.",
                document_name="contract.pdf",
            ),
            _input("quantity", "10", "Hours worked: 10.", currency=None),
        ],
    )
    assert confirmed_financial_total([first, second]) == "500.00"
    other_invoice = calculate(
        "unit_rate_overcharge",
        [
            _input(
                "invoiced_rate",
                "160",
                "Hourly rate billed: £160/hr.",
                document_name="invoice-b.pdf",
            ),
            _input(
                "contracted_rate",
                "110",
                "The contracted hourly rate is £110/hr.",
                document_name="contract-b.pdf",
            ),
            _input(
                "quantity",
                "10",
                "Hours worked: 10.",
                currency=None,
                document_name="invoice-b.pdf",
            ),
        ],
    )
    assert confirmed_financial_total([first, other_invoice]) == "1000.00"
    overlapping_limit = calculate(
        "spending_limit",
        [
            _input("expenditure", "650", "Invoice total: £650."),
            _input("limit", "500", "Approved cap: £500.", document_name="policy.pdf"),
        ],
    )
    amount, status, reason = summarise_financial_total([first, overlapping_limit])
    assert amount is None
    assert status == "review"
    assert reason is not None
    vat = calculate(
        "vat",
        [
            _input("net", "100", "Net amount: £100."),
            _input("vat_rate", "20", "VAT rate: 20%.", currency=None),
        ],
    )
    assert vat.effect == "information"
    assert confirmed_financial_total([first, vat, result_zero(first)]) == "500.00"


def result_zero(template):
    return calculate(
        "unit_rate_overcharge",
        [
            _input("invoiced_rate", "110", "Hourly rate billed: £110/hr.", document_name="invoice-c.pdf"),
            _input(
                "contracted_rate",
                "110",
                "The contracted hourly rate is £110/hr.",
                document_name="contract-c.pdf",
            ),
            _input(
                "quantity",
                "10",
                "Hours worked: 10.",
                currency=None,
                document_name="invoice-c.pdf",
            ),
        ],
    )


def test_arithmetic_can_succeed_while_missing_evidence_blocks_impact() -> None:
    result = calculate(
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
    assert result.amount == "500.00"
    pages = [
        {
            "document_name": "invoice.pdf",
            "page_number": 1,
            "text": "Hourly rate billed: £160/hr.\nHours worked: 10.",
        },
        {
            "document_name": "contract.pdf",
            "page_number": 1,
            "text": "The contracted hourly rate is £110/hr.",
        },
    ]
    finding = Discrepancy(
        category="pricing",
        severity="high",
        summary="An hourly rate of £160 is billed against a stated rate of £110.",
        financial_impact="The model said £9,999.",
        citations=[
            Citation(
                document_name="invoice.pdf",
                page_number=1,
                quote="Hourly rate billed: £160/hr.",
            ),
            Citation(
                document_name="contract.pdf",
                page_number=1,
                quote="The contracted hourly rate is £110/hr.",
            ),
            Citation(document_name="invoice.pdf", page_number=1, quote="Hours worked: 999."),
        ],
    )
    checked, score = verify_discrepancies(pages, [finding.model_dump()])
    assert result.status == "confirmed"
    assert checked[0].verified is False
    assert checked[0].impact_confirmed is False
    assert checked[0].calculation is None
    assert checked[0].financial_impact == "The model said £9,999."
    assert score == 0


def test_a_validated_rate_confirms_500_and_keeps_the_model_text_separate() -> None:
    pages = [
        {
            "document_name": "invoice.pdf",
            "page_number": 1,
            "text": "Hourly rate billed: £160/hr.\nHours worked: 10.",
        },
        {
            "document_name": "contract.pdf",
            "page_number": 1,
            "text": "The contracted hourly rate is £110/hr.",
        },
    ]
    finding = Discrepancy(
        category="pricing",
        severity="high",
        summary="An hourly rate of £160 is billed against a stated rate of £110.",
        financial_impact="The model said £9,999.",
        citations=[
            Citation(document_name="invoice.pdf", page_number=1, quote="Hourly rate billed: £160/hr."),
            Citation(
                document_name="contract.pdf",
                page_number=1,
                quote="The contracted hourly rate is £110/hr.",
            ),
            Citation(document_name="invoice.pdf", page_number=1, quote="Hours worked: 10."),
        ],
    )
    checked, score = verify_discrepancies(pages, [finding.model_dump()])
    assert checked[0].verified is True
    assert checked[0].impact_confirmed is True
    assert checked[0].calculation is not None
    assert checked[0].calculation.amount == "500.00"
    assert checked[0].financial_impact == "The model said £9,999."
    assert score == 40


def test_the_only_hours_line_on_the_cited_invoice_page_is_used() -> None:
    pages = [
        {
            "document_name": "invoice.pdf",
            "page_number": 1,
            "text": "Hourly rate billed: £140/hr.\nHours worked: 5",
        },
        {
            "document_name": "policy.pdf",
            "page_number": 1,
            "text": "The contracted hourly rate is £100/hr.",
        },
    ]
    finding = Discrepancy(
        category="pricing",
        severity="high",
        summary="An hourly rate of £140 is billed against a stated rate of £100.",
        citations=[
            Citation(document_name="invoice.pdf", page_number=1, quote="Hourly rate billed: £140/hr."),
            Citation(document_name="policy.pdf", page_number=1, quote="The contracted hourly rate is £100/hr."),
        ],
    )
    checked, _score = verify_discrepancies(pages, [finding.model_dump()])
    assert checked[0].impact_confirmed is True
    assert checked[0].calculation is not None
    assert checked[0].calculation.amount == "200.00"


def test_each_line_item_keeps_its_own_adjacent_hours() -> None:
    pages = [
        {
            "document_name": "invoice.pdf",
            "page_number": 1,
            "text": "\n".join(
                [
                    "Tax invoice INV-100",
                    "Consulting",
                    "Hourly rate billed: £140/hr.",
                    "Hours worked: 5",
                    "Tax invoice INV-200",
                    "Travel",
                    "Hourly rate billed: £80/hr.",
                    "Hours worked: 2",
                ]
            ),
        },
        {
            "document_name": "policy.pdf",
            "page_number": 1,
            "text": "The contracted hourly rate is £100/hr.",
        },
    ]
    finding = Discrepancy(
        category="pricing",
        severity="high",
        summary="An hourly rate of £140 is billed against a stated rate of £100.",
        citations=[
            Citation(document_name="invoice.pdf", page_number=1, quote="Hourly rate billed: £140/hr."),
            Citation(document_name="policy.pdf", page_number=1, quote="The contracted hourly rate is £100/hr."),
        ],
    )
    checked, _score = verify_discrepancies(pages, [finding.model_dump()])
    assert checked[0].impact_confirmed is True
    assert checked[0].calculation is not None
    assert checked[0].calculation.amount == "200.00"


def test_two_rates_on_one_invoice_are_not_given_one_quantity() -> None:
    pages = [
        {
            "document_name": "invoice.pdf",
            "page_number": 1,
            "text": "\n".join(
                [
                    "Tax invoice INV-100",
                    "Consulting",
                    "Hourly rate billed: £140/hr.",
                    "Hours worked: 5",
                    "Travel",
                    "Hourly rate billed: £80/hr.",
                    "Hours worked: 2",
                ]
            ),
        },
        {
            "document_name": "policy.pdf",
            "page_number": 1,
            "text": "The contracted hourly rate is £100/hr.",
        },
    ]
    finding = Discrepancy(
        category="pricing",
        severity="high",
        summary="An hourly rate of £140 is billed against a stated rate of £100.",
        citations=[
            Citation(document_name="invoice.pdf", page_number=1, quote="Hourly rate billed: £140/hr."),
            Citation(document_name="policy.pdf", page_number=1, quote="The contracted hourly rate is £100/hr."),
        ],
    )
    checked, _score = verify_discrepancies(pages, [finding.model_dump()])
    assert checked[0].impact_confirmed is False
    assert checked[0].calculation is None
    assert "billed rates" in (checked[0].review_reason or "").casefold()


def test_hours_beside_the_rate_and_a_second_hours_line_are_ambiguous() -> None:
    pages = [
        {
            "document_name": "invoice.pdf",
            "page_number": 1,
            "text": "Hours worked: 5\nHourly rate billed: £140/hr.\nHours worked: 9",
        },
        {
            "document_name": "policy.pdf",
            "page_number": 1,
            "text": "The contracted hourly rate is £100/hr.",
        },
    ]
    finding = Discrepancy(
        category="pricing",
        severity="high",
        summary="An hourly rate of £140 is billed against a stated rate of £100.",
        citations=[
            Citation(document_name="invoice.pdf", page_number=1, quote="Hourly rate billed: £140/hr."),
            Citation(document_name="policy.pdf", page_number=1, quote="The contracted hourly rate is £100/hr."),
        ],
    )
    checked, _score = verify_discrepancies(pages, [finding.model_dump()])
    assert checked[0].impact_confirmed is False
    assert checked[0].calculation is not None
    assert checked[0].calculation.amount is None


def test_unrelated_hours_are_not_attached_to_the_billed_rate() -> None:
    pages = [
        {
            "document_name": "invoice.pdf",
            "page_number": 1,
            "text": "\n".join(
                [
                    "Tax invoice INV-100",
                    "Hourly rate billed: £140/hr.",
                    "Tax invoice INV-200",
                    "Hours worked: 9",
                ]
            ),
        },
        {
            "document_name": "policy.pdf",
            "page_number": 1,
            "text": "The contracted hourly rate is £100/hr.\nHours worked: 40",
        },
    ]
    finding = Discrepancy(
        category="pricing",
        severity="high",
        summary="An hourly rate of £140 is billed against a stated rate of £100.",
        citations=[
            Citation(document_name="invoice.pdf", page_number=1, quote="Hourly rate billed: £140/hr."),
            Citation(document_name="policy.pdf", page_number=1, quote="The contracted hourly rate is £100/hr."),
        ],
    )
    checked, _score = verify_discrepancies(pages, [finding.model_dump()])
    assert checked[0].verified is True
    assert checked[0].impact_confirmed is False
    assert checked[0].calculation is not None
    assert checked[0].calculation.amount is None


def test_two_hours_lines_are_not_chosen_for_the_model() -> None:
    pages = [
        {
            "document_name": "invoice.pdf",
            "page_number": 1,
            "text": "Hourly rate billed: £140/hr.\nHours worked: 5\nHours worked: 9",
        },
        {
            "document_name": "policy.pdf",
            "page_number": 1,
            "text": "The contracted hourly rate is £100/hr.",
        },
    ]
    finding = Discrepancy(
        category="pricing",
        severity="high",
        summary="An hourly rate of £140 is billed against a stated rate of £100.",
        citations=[
            Citation(document_name="invoice.pdf", page_number=1, quote="Hourly rate billed: £140/hr."),
            Citation(document_name="policy.pdf", page_number=1, quote="The contracted hourly rate is £100/hr."),
        ],
    )
    checked, _score = verify_discrepancies(pages, [finding.model_dump()])
    assert checked[0].impact_confirmed is False
    assert checked[0].calculation is not None
    assert checked[0].calculation.amount is None


def test_a_validated_rate_without_quantity_does_not_confirm_a_total() -> None:
    pages = [
        {
            "document_name": "invoice.pdf",
            "page_number": 1,
            "text": "Hourly rate billed: £160/hr.",
        },
        {
            "document_name": "contract.pdf",
            "page_number": 1,
            "text": "The contracted hourly rate is £110/hr.",
        },
    ]
    finding = Discrepancy(
        category="pricing",
        severity="high",
        summary="An hourly rate of £160 is billed against a stated rate of £110.",
        citations=[
            Citation(document_name="invoice.pdf", page_number=1, quote="Hourly rate billed: £160/hr."),
            Citation(
                document_name="contract.pdf",
                page_number=1,
                quote="The contracted hourly rate is £110/hr.",
            ),
        ],
    )
    checked, _score = verify_discrepancies(pages, [finding.model_dump()])
    assert checked[0].verified is True
    assert checked[0].impact_confirmed is False
    assert checked[0].calculation is not None
    assert checked[0].calculation.amount is None
    assert checked[0].calculation.unit_amount == "50.00"


def test_cfo_approval_threshold_is_not_a_confirmed_loss() -> None:
    """An invoice above an approval limit is calculated and is not a loss."""
    from app.money import calculation_for_finding

    finding = Discrepancy(
        category="policy_violation",
        severity="high",
        summary="The invoice total of £650 exceeds £500 and requires CFO approval.",
        citations=[
            Citation(document_name="invoice.pdf", page_number=1, quote="Invoice total: £650."),
            Citation(
                document_name="policy.pdf",
                page_number=1,
                quote="CFO approval is required for any single invoice over £500.",
            ),
        ],
    )
    calculation = calculation_for_finding(finding)
    assert calculation is not None
    assert calculation.status == "confirmed"
    assert calculation.amount == "150.00"
    assert calculation.effect == "information"
    assert confirmed_financial_total([calculation]) is None
    pages = [
        {"document_name": "invoice.pdf", "page_number": 1, "text": "Invoice total: £650."},
        {
            "document_name": "policy.pdf",
            "page_number": 1,
            "text": "CFO approval is required for any single invoice over £500.",
        },
    ]
    checked, _score = verify_discrepancies(pages, [finding.model_dump()])
    assert checked[0].verified is True
    assert checked[0].impact_confirmed is False
    assert checked[0].calculation is not None
    assert checked[0].calculation.amount == "150.00"
    assert checked[0].calculation.effect == "information"
