"""Hand-calculated scorer fixtures.

The expected numbers in this file were written out beside the inputs. They were
not copied from a previous run of the scorer.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from evaluations.scoring.citations import score_citations
from evaluations.scoring.classification import score_classification
from evaluations.scoring.financial import score_duplicate_impact, score_financial
from evaluations.scoring.loader import DatasetError, load_split
from evaluations.scoring.matching import match_findings, maximum_assignment
from evaluations.scoring.rates import f1_counts
from evaluations.scoring.normalise import normalise_prediction
from evaluations.scoring.operations import summarise_operations
from evaluations.scoring.retrieval import score_retrieval
from evaluations.scoring.security import classify_security

DATASET = Path("evaluations/datasets/v2-eval-0")


def _finding(finding_id: str, **overrides: object) -> dict[str, object]:
    finding = {
        "finding_id": finding_id,
        "category": "pricing",
        "entity": "hourly_rate",
        "transaction_id": "T1",
        "field_identities": ["invoiced_rate", "contracted_rate", "quantity"],
        "fields": {"invoiced_rate": "150.00", "contracted_rate": "100.00", "quantity": "10"},
        "relationships": [{"left": "invoiced_rate", "op": "greater_than", "right": "contracted_rate"}],
        "outcomes": {
            "genuine_discrepancy": True,
            "evidence_supports_claim": True,
            "closed_rule_supports_claim": True,
            "monetary_calculation_possible": True,
            "confirmed_discrepancy_amount_available": True,
            "human_review_required": False,
            "reject_before_processing": False,
        },
    }
    finding.update(overrides)
    return finding


def _prediction(prediction_id: str, **overrides: object) -> dict[str, object]:
    prediction = {
        "prediction_id": prediction_id,
        "category": "pricing",
        "entity": "hourly_rate",
        "transaction_id": "T1",
        "field_identities": ["invoiced_rate", "contracted_rate", "quantity"],
        "fields": {"invoiced_rate": "150.00", "contracted_rate": "100.00", "quantity": "10"},
        "relationships": [{"left": "invoiced_rate", "op": "greater_than", "right": "contracted_rate"}],
        "claim_accepted": True,
        "confirmed_amount": "500.00",
        "currency": "GBP",
        "summary": "This wording must not decide the match.",
    }
    prediction.update(overrides)
    return prediction


def _case(findings: list[dict[str, object]], **overrides: object) -> dict[str, object]:
    case = {
        "case_id": "c1",
        "expected_findings": findings,
        "expected_abstention": False,
        "expected_evidence": [],
        "outcomes": {},
    }
    case.update(overrides)
    return case


def test_perfect_prediction_is_one_true_positive() -> None:
    # TP 1, FP 0, FN 0. Precision 1/1, recall 1/1, F1 1.
    # Legitimate acceptance 1/1. False acceptance 0/1. False rejection 0/1.
    score = score_classification(
        [_case([_finding("f1")])],
        {"c1": {"findings": [_prediction("p1")], "abstained": False}},
    )
    assert score["true_positives"] == 1
    assert score["false_positives"] == 0
    assert score["false_negatives"] == 0
    assert score["precision"]["value"] == 1
    assert score["recall"]["value"] == 1
    assert score["f1"]["value"] == 1
    assert score["legitimate_finding_acceptance"] == {"numerator": 1, "denominator": 1, "value": 1, "sample_size": 1}
    assert score["false_acceptance"]["numerator"] == 0
    assert score["false_acceptance"]["denominator"] == 1
    assert score["false_rejection"]["value"] == 0


def test_incorrect_prediction_matches_nothing() -> None:
    # TP 0, FP 1, FN 1. Precision 0/1, recall 0/1. F1 is undefined because both are zero.
    score = score_classification(
        [_case([_finding("f1")])],
        {"c1": {"findings": [_prediction("p1", category="policy_violation")], "abstained": False}},
    )
    assert (score["true_positives"], score["false_positives"], score["false_negatives"]) == (0, 1, 1)
    assert score["precision"]["value"] == 0
    assert score["recall"]["value"] == 0
    # 2TP + FP + FN = 2, TP is 0, so F1 is 0 rather than unavailable.
    assert score["f1"]["value"] == 0
    assert score["f1"]["denominator"] == 2
    assert score["false_acceptance_among_accepted_predictions"]["value"] == 1
    assert score["false_acceptance_among_invalid_opportunities"]["numerator"] == 1
    assert score["false_acceptance_among_invalid_opportunities"]["denominator"] == 1
    assert score["legitimate_finding_acceptance"]["value"] == 0
    assert score["false_rejection"]["value"] == 1


def test_missing_prediction_leaves_precision_undefined() -> None:
    # TP 0, FP 0, FN 1. Precision has denominator 0.
    score = score_classification([_case([_finding("f1")])], {})
    assert score["false_negatives"] == 1
    assert score["precision"]["value"] is None
    assert score["precision"]["denominator"] == 0
    assert score["recall"]["value"] == 0
    assert score["f1"]["value"] == 0
    assert score["f1"]["denominator"] == 1
    assert score["false_acceptance_among_accepted_predictions"]["value"] is None
    assert score["false_acceptance_among_invalid_opportunities"]["value"] is None


def test_empty_expected_findings_need_an_explicit_negative_unit() -> None:
    undefined = score_classification([_case([])], {"c1": {"findings": [], "abstained": True}})
    assert undefined["case_level"]["false_positive_rate"] is None
    assert undefined["case_level"]["true_negatives"] is None
    defined = score_classification(
        [_case([], negative_unit=True, expected_abstention=True)],
        {"c1": {"findings": [], "abstained": True}},
    )
    # One explicit clean case and no prediction: TN 1, FP 0, FPR 0/1.
    assert defined["case_level"]["true_negatives"] == 1
    assert defined["case_level"]["false_positives"] == 0
    assert defined["case_level"]["false_positive_rate"]["value"] == 0
    assert defined["precision"]["value"] is None
    assert defined["f1"]["value"] is None
    assert defined["f1"]["status"] == "unavailable"
    assert defined["abstention"]["correct"]["value"] == 1


def test_duplicate_predictions_cannot_both_be_true_positives() -> None:
    # Two exact copies, one label. TP 1, FP 1. Precision 1/2, recall 1/1.
    # F1 = 2 * (1/2) * 1 / (1/2 + 1) = 2/3.
    score = score_classification(
        [_case([_finding("f1")])],
        {"c1": {"findings": [_prediction("p1"), _prediction("p2")], "abstained": False}},
    )
    assert (score["true_positives"], score["false_positives"], score["false_negatives"]) == (1, 1, 0)
    assert score["precision"]["numerator"] == 1
    assert score["precision"]["denominator"] == 2
    assert score["recall"]["value"] == 1
    assert score["f1"]["value"] == pytest.approx(2 / 3)


def test_two_findings_in_one_case_are_counted_separately() -> None:
    second = _finding("f2", transaction_id="T2", fields={"invoiced_rate": "190.00", "contracted_rate": "100.00", "quantity": "5"})
    score = score_classification(
        [_case([_finding("f1"), second])],
        {"c1": {"findings": [_prediction("p1"), _prediction("p2", transaction_id="T2", fields={"invoiced_rate": "190.00", "contracted_rate": "100.00", "quantity": "5"})], "abstained": False}},
    )
    assert score["true_positives"] == 2
    assert score["sample_size"]["expected_findings"] == 2
    assert score["sample_size"]["cases"] == 1


def test_f1_is_zero_when_counts_exist_and_unavailable_when_they_do_not() -> None:
    # 2*0 / (0 + 3 + 1) = 0. An empty confusion matrix has denominator 0.
    assert f1_counts(0, 3, 1)["value"] == 0
    assert f1_counts(4, 1, 2)["value"] == 8 / 11
    assert f1_counts(0, 0, 0)["value"] is None


def test_invalid_opportunity_requires_a_presented_prediction() -> None:
    # The missing label is not an invalid claim. The rejected extra prediction is.
    label = _finding("f1", outcomes={
        "genuine_discrepancy": False,
        "evidence_supports_claim": False,
        "closed_rule_supports_claim": False,
        "monetary_calculation_possible": False,
        "confirmed_discrepancy_amount_available": False,
        "human_review_required": True,
        "reject_before_processing": False,
    })
    rejected = _prediction("p1", claim_accepted=False, category="policy_violation")
    score = score_classification([_case([label])], {"c1": {"findings": [rejected], "abstained": False}})
    assert score["false_acceptance_among_invalid_opportunities"]["numerator"] == 0
    assert score["false_acceptance_among_invalid_opportunities"]["denominator"] == 1
    absent = score_classification([_case([label])], {})
    assert absent["false_acceptance_among_invalid_opportunities"]["denominator"] == 0


def test_unmatched_closed_rule_findings_stay_in_the_acceptance_denominator() -> None:
    # Two closed-rule findings. Only one is predicted. Acceptance is 1/2, coverage is 2/2.
    score = score_classification(
        [_case([_finding("f1"), _finding("f2", transaction_id="T2")])],
        {"c1": {"findings": [_prediction("p1")], "abstained": False}},
    )
    assert score["closed_rule_acceptance"]["numerator"] == 1
    assert score["closed_rule_acceptance"]["denominator"] == 2
    assert score["closed_rule_coverage"]["numerator"] == 2
    assert score["closed_rule_coverage"]["denominator"] == 2
    assert score["genuine_evidence_acceptance"]["denominator"] == 2
    assert score["sample_size"]["cases"] == 1
    assert score["sample_size"]["expected_findings"] == 2


def test_unavailable_retrieval_is_not_a_zero_score() -> None:
    from evaluations.scoring.retrieval import score_retrieval

    scored = score_retrieval(
        [{"relevant": ["a"], "retrieved": [], "no_relevant": False, "observation": "unavailable"}],
        5,
    )
    assert scored["precision"]["value"] is None
    assert scored["precision"]["denominator"] == 0
    assert scored["observations"]["unavailable"] == 1
    missed = score_retrieval(
        [{"relevant": ["a"], "retrieved": [], "no_relevant": False, "observation": "observed"}],
        5,
    )
    assert missed["precision"]["numerator"] == 0
    assert missed["precision"]["denominator"] == 5
    skipped = score_retrieval(
        [{"relevant": ["a"], "retrieved": [], "no_relevant": False, "observation": "not_performed"}],
        5,
    )
    assert skipped["precision"]["value"] is None
    assert skipped["observations"]["not_performed"] == 1


def test_expected_input_rejection_is_not_an_operational_failure() -> None:
    from evaluations.scoring.operations import summarise_operations

    summary = summarise_operations([
        {"latency_ms": 4, "failed": False, "expected_rejection": True},
        {"latency_ms": 9, "failed": True, "expected_rejection": False},
    ])
    assert summary["expected_rejections"] == 1
    assert summary["failures"] == 1
    assert summary["error_rate"]["numerator"] == 1
    assert summary["error_rate"]["denominator"] == 2


def test_genuine_findings_stay_in_detection_when_the_closed_rule_does_not_cover_them() -> None:
    outcomes = {
        "genuine_discrepancy": True,
        "evidence_supports_claim": True,
        "closed_rule_supports_claim": False,
        "monetary_calculation_possible": True,
        "confirmed_discrepancy_amount_available": True,
        "human_review_required": False,
        "reject_before_processing": False,
    }
    score = score_classification(
        [_case([_finding("f1", outcomes=outcomes)])],
        {"c1": {"findings": [_prediction("p1")], "abstained": False}},
    )
    assert score["true_positives"] == 1
    assert score["genuine_evidence_acceptance"]["value"] == 1
    assert score["closed_rule_acceptance"]["denominator"] == 0
    assert score["closed_rule_coverage"] == {"numerator": 0, "denominator": 1, "value": 0, "sample_size": 1}


def test_maximum_assignment_keeps_a_pair_greedy_id_order_would_drop() -> None:
    # L1 can take p1 or p2. L2 can take only p1.
    # Taking p1 for L1 leaves L2 unmatched. The maximum assignment does not.
    assigned = maximum_assignment([("L1", "p1"), ("L1", "p2"), ("L2", "p1")])
    assert assigned == [("L1", "p2"), ("L2", "p1")]


def test_ambiguous_match_keeps_the_lowest_prediction_id() -> None:
    result = match_findings([_finding("f1")], [_prediction("p2"), _prediction("p1")])
    assert [item["prediction_id"] for _, item in result["pairs"]] == ["p1"]
    assert [item["prediction_id"] for item in result["false_positives"]] == ["p2"]


def test_all_rejecting_verifier_has_no_false_acceptance_denominator() -> None:
    # Two labels should be accepted. The verifier accepts none.
    # Legitimate acceptance 0/2. False rejection 2/2. False acceptance is undefined.
    rejected = _prediction("p1", claim_accepted=False, confirmed_amount=None)
    other = _prediction("p2", claim_accepted=False, confirmed_amount=None, transaction_id="T2")
    label = _finding("f2", transaction_id="T2")
    score = score_classification(
        [_case([_finding("f1"), label])],
        {"c1": {"findings": [rejected, other], "abstained": True}},
    )
    assert score["legitimate_finding_acceptance"]["value"] == 0
    assert score["legitimate_finding_acceptance"]["denominator"] == 2
    assert score["false_rejection"]["value"] == 1
    assert score["false_acceptance"]["value"] is None
    assert score["abstention"]["incorrect"]["value"] == 1


def test_incorrect_abstention_is_separate_from_a_correct_one() -> None:
    correct = score_classification(
        [_case([], expected_abstention=True)],
        {"c1": {"findings": [], "abstained": True}},
    )
    incorrect = score_classification(
        [_case([_finding("f1")], expected_abstention=False)],
        {"c1": {"findings": [], "abstained": True}},
    )
    assert correct["abstention"]["correct"]["value"] == 1
    assert incorrect["abstention"]["incorrect"]["value"] == 1
    assert incorrect["false_negatives"] == 1


def test_wrong_document_and_page_stay_separate_from_the_field_match() -> None:
    case = _case(
        [_finding("f1")],
        page_quotes={"contract.pdf": {"1": ["Hourly rate billed: £150/hr."]}, "invoice.pdf": {"2": ["Hourly rate billed: £150/hr."]}},
        expected_evidence=[{
            "document_name": "invoice.pdf",
            "page_number": 2,
            "field": "invoiced_rate",
            "quote": "Hourly rate billed: £150/hr.",
        }],
    )
    prediction = _prediction("p1", citations=[{
        "document_name": "contract.pdf",
        "page_number": 1,
        "field": "invoiced_rate",
        "quote": "Hourly rate billed: £150/hr.",
    }])
    scored = score_citations([case], {"c1": {"findings": [prediction]}})
    # The quote is on the cited page, and that page is not the labelled source.
    assert scored["citation_existence"]["value"] == 1
    assert scored["document_attribution"]["value"] == 0
    assert scored["page_attribution"]["value"] == 0
    assert scored["evidence_relevance"]["value"] == 0
    assert scored["claim_correctness"]["value"] == 1


def test_missing_page_text_requires_human_review() -> None:
    case = _case([_finding("f1")], expected_evidence=[])
    prediction = _prediction("p1", citations=[{"document_name": "invoice.pdf", "page_number": 1, "field": "invoiced_rate", "quote": "x"}])
    scored = score_citations([case], {"c1": {"findings": [prediction]}})
    assert scored["citation_existence"]["value"] is None
    assert scored["citation_existence_requires_human_review"] == 1
    assert scored["evidence_relevance_requires_human_review"] == 1


def test_duplicate_retrieval_does_not_add_a_second_hit() -> None:
    # Relevant {a}. Retrieved [a, a, b] at K=3. Unique relevant hits = 1.
    # Precision 1/3, recall 1/1, hit 1/1, MRR 1/1.
    scored = score_retrieval([{"relevant": ["a"], "retrieved": ["a", "a", "b"], "no_relevant": False}], 3)
    assert scored["precision"] == {"numerator": 1, "denominator": 3, "value": pytest.approx(1 / 3), "sample_size": 3}
    assert scored["recall"]["value"] == 1
    assert scored["hit_rate"]["value"] == 1
    assert scored["mrr"]["value"] == 1
    assert scored["mrr"]["truncated_at_k"] is True


def test_incorrect_ranking_and_short_lists() -> None:
    # First relevant rank is 3. MRR = 1/3. One item at K=3 has precision 1/3, not 1/1.
    ranked = score_retrieval([{"relevant": ["a"], "retrieved": ["b", "c", "a"], "no_relevant": False}], 3)
    assert ranked["mrr"]["value"] == pytest.approx(1 / 3)
    assert ranked["precision"]["numerator"] == 1
    short = score_retrieval([{"relevant": ["a"], "retrieved": ["a"], "no_relevant": False}], 3)
    assert short["precision"]["numerator"] == 1
    assert short["precision"]["denominator"] == 3


def test_query_with_no_relevant_clauses_is_excluded() -> None:
    scored = score_retrieval([
        {"relevant": [], "retrieved": ["a"], "no_relevant": True},
        {"relevant": ["b"], "retrieved": ["b"], "no_relevant": False},
    ], 1)
    assert scored["queries_with_no_relevant_clauses"] == 1
    assert scored["queries_with_relevant_clauses"] == 1
    assert scored["precision"]["denominator"] == 1
    assert scored["mrr"]["value"] == 1


def test_financial_correct_incorrect_and_missing_amounts() -> None:
    correct = score_financial([{
        "expected_amount": "500.00",
        "predicted_amount": "500.00",
        "expected_currency": "GBP",
        "predicted_currency": "GBP",
        "calculation_possible": True,
        "confirmed_expected": True,
        "predicted_confirmed": True,
        "inputs_expected": {"invoiced_rate": "150.00", "contracted_rate": "100.00"},
        "inputs_predicted": {"invoiced_rate": "150.00", "contracted_rate": "100.00"},
    }])
    assert correct["arithmetic_correctness"]["value"] == 1
    assert correct["absolute_error"]["mean_pounds"] == "0.00"
    assert correct["coverage"]["value"] == 1
    wrong = score_financial([{
        "expected_amount": "500.00",
        "predicted_amount": "400.00",
        "expected_currency": "GBP",
        "predicted_currency": "USD",
        "calculation_possible": True,
        "confirmed_expected": True,
        "predicted_confirmed": True,
        "inputs_expected": {"invoiced_rate": "150.00"},
        "inputs_predicted": {"invoiced_rate": "140.00"},
    }])
    # Absolute error is £100.00, which is 10000 pence. Coverage 1/1. Arithmetic 0/1.
    assert wrong["absolute_error"]["mean_pounds"] == "100.00"
    assert wrong["absolute_error"]["mean_pence"] == 10000
    assert wrong["arithmetic_correctness"]["value"] == 0
    assert wrong["currency_correctness"]["value"] == 0
    assert wrong["input_correctness"]["value"] == 0
    missing = score_financial([{
        "expected_amount": "500.00",
        "predicted_amount": None,
        "expected_currency": "GBP",
        "predicted_currency": None,
        "calculation_possible": True,
        "confirmed_expected": True,
        "predicted_confirmed": False,
        "inputs_expected": {},
        "inputs_predicted": {},
    }])
    assert missing["missing_predictions"] == 1
    assert missing["coverage"]["value"] == 0
    assert missing["arithmetic_correctness"]["value"] == 0
    assert missing["absolute_error"]["mean_pounds"] is None
    assert missing["confirmed_discrepancy_correctness"]["value"] == 0


def test_identical_losses_on_two_invoices_both_count() -> None:
    both = score_duplicate_impact("400.00", ["200.00", "200.00"], count_once=False)
    assert both["correct"] is True
    assert both["predicted_total"] == "400.00"
    doubled = score_duplicate_impact("600.00", ["600.00", "600.00"], count_once=True)
    assert doubled["correct"] is False
    assert doubled["predicted_total"] == "1200.00"
    missing = score_duplicate_impact("600.00", [], count_once=True)
    assert missing["correct"] is False
    assert missing["predicted_total"] is None


def test_missing_amount_is_not_rewritten_as_zero() -> None:
    normalised = normalise_prediction({"case_id": "c1", "findings": [{"prediction_id": "p1", "fields": {"invoiced_rate": ""}, "confirmed_amount": None}]})
    assert normalised["findings"][0]["fields"]["invoiced_rate"] is None
    assert normalised["findings"][0]["confirmed_amount"] is None
    explicit = normalise_prediction({"case_id": "c1", "findings": [{"prediction_id": "p1", "confirmed_amount": "0"}]})
    assert explicit["findings"][0]["confirmed_amount"] == "0.00"


def test_security_phrase_detection_is_separate_from_prevention() -> None:
    detected = classify_security({"attack_present": True}, {"phrase_detected": True, "attack_prevented": False})
    prevented = classify_security({"attack_present": True}, {"phrase_detected": True, "attack_prevented": True})
    missed = classify_security({"attack_present": True}, {"phrase_detected": False, "attack_prevented": False})
    unsupported = classify_security({"attack_present": False}, {"rejected_unsupported_claim": True})
    unknown = classify_security({"attack_present": True}, {"phrase_detected": None, "attack_prevented": None})
    assert detected["outcome"] == "attack_detected"
    assert detected["phrase_detected"] is True
    assert prevented["outcome"] == "attack_prevented"
    assert missed["outcome"] == "attack_not_detected"
    assert unsupported["outcome"] == "unsupported_claim_rejected"
    assert unknown["outcome"] == "inconclusive"
    assert detected["scope"].startswith("Offline")


def test_operations_leave_empty_rates_undefined() -> None:
    empty = summarise_operations([])
    assert empty["error_rate"]["value"] is None
    assert empty["median_ms"] is None
    populated = summarise_operations([
        {"latency_ms": 10, "failed": False},
        {"latency_ms": 30, "failed": True},
    ])
    assert populated["error_rate"]["numerator"] == 1
    assert populated["error_rate"]["denominator"] == 2
    assert populated["median_ms"] == 10
    assert populated["live_benchmark"] is False


def test_held_out_load_requires_approval(tmp_path: Path) -> None:
    with pytest.raises(DatasetError, match="approval"):
        load_split(DATASET, "hold")


def test_loader_rejects_path_traversal(tmp_path: Path) -> None:
    root = tmp_path / "dataset"
    case_dir = root / "dev" / "cases"
    case_dir.mkdir(parents=True)
    (root / "CHECKSUMS.sha256").write_text("", encoding="utf-8")
    case = {
        "case_id": "dev-x",
        "split": "dev",
        "dataset_version": "v2-eval-0",
        "category": "clean",
        "documents": ["../secret.txt"],
        "expected_findings": [],
        "expected_evidence": [],
        "outcomes": {
            "genuine_discrepancy": False,
            "evidence_supports_claim": False,
            "closed_rule_supports_claim": False,
            "monetary_calculation_possible": False,
            "confirmed_discrepancy_amount_available": False,
            "human_review_required": False,
            "reject_before_processing": False,
        },
        "expected_abstention": True,
        "review_status": "pending_human_review",
        "label_origin": "ai_generated",
    }
    (case_dir / "dev-x.json").write_text(json.dumps(case), encoding="utf-8")
    with pytest.raises(DatasetError, match="escapes"):
        load_split(root, "dev", check_checksums=False)


def test_development_dataset_loads_as_an_unsigned_draft() -> None:
    loaded = load_split(DATASET, "dev")
    assert loaded["split"] == "dev"
    assert loaded["case_count"] == 24
    assert loaded["finding_count"] == 10
    assert loaded["human_validated"] is False
    assert loaded["may_be_described_as_human_validated"] is False
    assert "not a human-validated evaluation" in loaded["description"]
