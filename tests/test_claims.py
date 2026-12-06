"""Closed claim checks. A matching number is not a validated business claim."""

from __future__ import annotations

from app.claims import assess_claim
from app.graph import verify_discrepancies
from app.schemas import Citation, Discrepancy

CONTRACT = "The contracted hourly rate is £110/hr."
INVOICE = "Hourly rate billed: £160/hr."
PAGES = [
    {
        "document_name": "contract.pdf",
        "page_number": 1,
        "text": (
            "The contracted hourly rate is £110/hr.\n"
            "The cap on travel expenses is £1,200 per engagement.\n"
            "Payment terms are Net 30 from the invoice date."
        ),
    },
    {
        "document_name": "invoice.pdf",
        "page_number": 1,
        "text": (
            "Hourly rate billed: £160/hr.\n"
            "Travel expenses: £2,450.\n"
            "Invoice total: £27,500.\n"
            "A late fee of 6% per month applies.\n"
            "Hourly rate billed: £160/hr. Office code 44 and budget 9000."
        ),
    },
    {
        "document_name": "policy.pdf",
        "page_number": 1,
        "text": (
            "CFO approval is required for any single invoice over £20,000.\n"
            "Late fees above 2% are banned."
        ),
    },
]


def _cite(document_name: str, quote: str, page_number: int = 1) -> Citation:
    return Citation(document_name=document_name, page_number=page_number, quote=quote)


def _claim(summary: str, citations: list[Citation], severity: str = "high") -> Discrepancy:
    return Discrepancy(
        category="pricing",
        severity=severity,  # type: ignore[arg-type]
        summary=summary,
        citations=citations,
    )


def test_labelled_rate_difference_is_validated() -> None:
    finding = _claim(
        "An hourly rate of £160.00 is billed against a stated rate of GBP 110.",
        [_cite("invoice.pdf", INVOICE), _cite("contract.pdf", CONTRACT)],
    )
    checked, score = verify_discrepancies(PAGES, [finding.model_dump()])
    assert checked[0].finding_state == "verified"
    assert checked[0].verified is True
    assert score == 40
    assert assess_claim(finding).evidence_relevant is True


def test_reversed_rate_roles_stay_unverified() -> None:
    finding = _claim(
        "An hourly rate of £110 is billed against a stated rate of £160.",
        [_cite("invoice.pdf", INVOICE), _cite("contract.pdf", CONTRACT)],
    )
    assessment = assess_claim(finding)
    assert assessment.evidence_relevant is True
    assert assessment.validated is False
    checked, score = verify_discrepancies(PAGES, [finding.model_dump()])
    assert checked[0].finding_state == "unverified"
    assert score == 0


def test_reversed_cap_and_charge_stay_unverified() -> None:
    finding = _claim(
        "Travel expenses of £1,200 exceed the £2,450 cap.",
        [
            _cite("invoice.pdf", "Travel expenses: £2,450."),
            _cite("contract.pdf", "The cap on travel expenses is £1,200 per engagement."),
        ],
    )
    assert assess_claim(finding).validated is False


def test_numbers_on_the_wrong_fields_stay_unverified() -> None:
    finding = _claim(
        "Travel expenses of £160 exceed the £110 cap.",
        [_cite("invoice.pdf", INVOICE), _cite("contract.pdf", CONTRACT)],
    )
    assessment = assess_claim(finding)
    assert assessment.evidence_relevant is False
    assert assessment.validated is False


def test_an_exception_in_the_evidence_blocks_confirmation() -> None:
    finding = _claim(
        "Travel expenses of £2,450 exceed the £1,200 cap.",
        [
            _cite("invoice.pdf", "Travel expenses: £2,450."),
            _cite(
                "contract.pdf",
                "The cap on travel expenses is £1,200 per engagement unless the CFO agrees an exception.",
            ),
        ],
    )
    assessment = assess_claim(finding)
    assert assessment.evidence_relevant is True
    assert assessment.validated is False
    assert assessment.review_reason is not None
    assert "exception" in assessment.review_reason.casefold()


def test_extra_numbers_do_not_become_the_rate() -> None:
    noisy = "Hourly rate billed: £160/hr. Office code 44 and budget 9000."
    wrong = _claim(
        "An hourly rate of £44 is billed against a stated rate of £110.",
        [_cite("invoice.pdf", noisy), _cite("contract.pdf", CONTRACT)],
    )
    right = _claim(
        "An hourly rate of £160 is billed against a stated rate of £110.",
        [_cite("invoice.pdf", noisy), _cite("contract.pdf", CONTRACT)],
    )
    assert assess_claim(wrong).validated is False
    assert assess_claim(right).validated is True


def test_a_real_quote_does_not_validate_an_unrelated_claim() -> None:
    finding = _claim(
        "The board approved a new office.",
        [_cite("contract.pdf", CONTRACT)],
    )
    assessment = assess_claim(finding)
    assert assessment.validated is False
    checked, score = verify_discrepancies(PAGES, [finding.model_dump()])
    assert checked[0].citations[0].quote_on_page is True
    assert checked[0].finding_state == "unverified"
    assert score == 0


def test_currency_formatting_still_matches_the_same_amount() -> None:
    finding = _claim(
        "Travel expenses of £2,450.00 exceed the GBP 1,200 cap.",
        [
            _cite("invoice.pdf", "Travel expenses: £2450."),
            _cite("contract.pdf", "The cap on travel expenses is £1,200.00 per engagement."),
        ],
    )
    assert assess_claim(finding).validated is True


def test_conflicting_citations_for_one_field_stay_unverified() -> None:
    finding = _claim(
        "An hourly rate of £160 is billed against a stated rate of £110.",
        [
            _cite("invoice.pdf", "Hourly rate billed: £160/hr."),
            _cite("invoice.pdf", "Hourly rate billed: £200/hr."),
            _cite("contract.pdf", CONTRACT),
        ],
    )
    assessment = assess_claim(finding)
    assert assessment.evidence_relevant is True
    assert assessment.validated is False
    assert assessment.review_reason is not None
    assert "disagree" in assessment.review_reason.casefold()


def test_severity_is_not_evidence() -> None:
    finding = _claim(
        "This breach is high severity.",
        [_cite("invoice.pdf", INVOICE), _cite("contract.pdf", CONTRACT)],
        severity="high",
    )
    checked, score = verify_discrepancies(PAGES, [finding.model_dump()])
    assert checked[0].severity == "high"
    assert checked[0].finding_state == "unverified"
    assert score == 0
