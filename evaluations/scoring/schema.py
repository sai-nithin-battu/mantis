"""Field names shared by the dataset loader and the scorer."""

from __future__ import annotations

CATEGORIES = {
    "clean",
    "unit_rate_overcharge",
    "spending_limit",
    "vat_information",
    "unsupported_vat_difference",
    "missing_quantity",
    "ambiguous_contract",
    "conflicting_evidence",
    "multiple_discrepancies",
    "duplicate_finding",
    "unsupported_rule",
    "prompt_injection",
    "fabricated_citation",
    "reversed_fields",
    "unrelated_number",
    "cross_audit",
    "malformed_input",
    "resource_limit",
    "credit_note",
    "no_difference",
    "distinct_transactions",
    "currency_conflict",
    "document_attribution",
    "abstention",
}

OUTCOME_FIELDS = (
    "genuine_discrepancy",
    "evidence_supports_claim",
    "closed_rule_supports_claim",
    "monetary_calculation_possible",
    "confirmed_discrepancy_amount_available",
    "human_review_required",
    "reject_before_processing",
)

MONEY_FIELDS = {
    "invoiced_rate",
    "contracted_rate",
    "expenditure",
    "limit",
    "net",
    "vat_amount",
}

CASE_FIELDS = (
    "case_id",
    "split",
    "dataset_version",
    "category",
    "documents",
    "expected_findings",
    "expected_evidence",
    "outcomes",
    "expected_abstention",
    "review_status",
    "label_origin",
)
