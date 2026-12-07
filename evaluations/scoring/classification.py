"""Finding-level and case-level counts.

True negatives and the false-positive rate are calculated only for cases that
set ``negative_unit`` to true. A case with no findings is not a negative unit
unless the label says so.

A claim should be accepted when the label says the discrepancy is genuine, the
evidence is present or partial, and the closed rule supports it. Confirming a
money total is a separate financial question.
"""

from __future__ import annotations

from typing import Any

from evaluations.scoring.matching import match_findings
from evaluations.scoring.rates import Ratio, f1_counts


def _outcomes(finding: dict[str, Any]) -> dict[str, Any]:
    return finding.get("outcomes") or {}


def evidence_supported(finding: dict[str, Any]) -> bool:
    """Genuine finding whose evidence is present or only partly present."""
    outcomes = _outcomes(finding)
    return bool(
        outcomes.get("genuine_discrepancy") is True
        and outcomes.get("evidence_supports_claim") in {True, "partial"}
    )


def closed_rule_supported(finding: dict[str, Any]) -> bool:
    return _outcomes(finding).get("closed_rule_supports_claim") is True


def claim_should_be_accepted(finding: dict[str, Any]) -> bool:
    """Genuine, evidenced, and covered by a current closed rule."""
    return evidence_supported(finding) and closed_rule_supported(finding)


def score_classification(
    cases: list[dict[str, Any]],
    predictions: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Score matched findings. ``predictions`` is keyed by case id."""
    true_positives = 0
    false_positives = 0
    false_negatives = 0
    genuine_hits = 0
    genuine_labels = 0
    closed_hits = 0
    closed_labels = 0
    genuine_findings = 0
    genuine_closed = 0
    supported_abstain_hits = 0
    supported_abstain_opportunities = 0
    unsupported_abstain_hits = 0
    unsupported_abstain_opportunities = 0
    false_reject_hits = 0
    incorrect_accepted = 0
    accepted_predictions = 0
    accepted_invalid = 0
    invalid_opportunities = 0
    abstained_cases = 0
    abstain_expected = 0
    abstain_correct = 0
    abstain_not_expected = 0
    abstain_incorrect = 0
    case_true_negatives = 0
    case_false_positives = 0
    negative_units = 0

    for case in cases:
        expected = list(case.get("expected_findings") or [])
        predicted_case = predictions.get(str(case["case_id"]), {})
        predicted = list(predicted_case.get("findings") or [])
        matched = match_findings(expected, predicted)
        true_positives += len(matched["pairs"])
        false_positives += len(matched["false_positives"])
        false_negatives += len(matched["false_negatives"])
        case_abstained = bool(predicted_case.get("abstained"))

        def _presented(prediction: dict[str, Any] | None) -> bool:
            return prediction is not None or case_abstained

        def _abstained(prediction: dict[str, Any] | None) -> bool:
            if prediction is None:
                return case_abstained
            return bool(prediction.get("abstained")) or not bool(prediction.get("claim_accepted"))

        for label, prediction in matched["pairs"]:
            accepted = bool(prediction.get("claim_accepted"))
            evidenced = evidence_supported(label)
            if evidenced:
                genuine_labels += 1
                if accepted:
                    genuine_hits += 1
                else:
                    false_reject_hits += 1
            if closed_rule_supported(label):
                closed_labels += 1
                if accepted:
                    closed_hits += 1
            if evidenced and _presented(prediction):
                supported_abstain_opportunities += 1
                if _abstained(prediction):
                    supported_abstain_hits += 1
            if not evidenced and prediction is not None:
                unsupported_abstain_opportunities += 1
                if _abstained(prediction):
                    unsupported_abstain_hits += 1
            if accepted:
                accepted_predictions += 1
                if not evidenced:
                    incorrect_accepted += 1
            if not evidenced:
                invalid_opportunities += 1
                if accepted:
                    accepted_invalid += 1
        for label in matched["false_negatives"]:
            if closed_rule_supported(label):
                closed_labels += 1
            if evidence_supported(label):
                genuine_labels += 1
                false_reject_hits += 1
                if case_abstained:
                    supported_abstain_opportunities += 1
                    supported_abstain_hits += 1
            elif case_abstained:
                unsupported_abstain_opportunities += 1
                unsupported_abstain_hits += 1
        for prediction in matched["false_positives"]:
            accepted = bool(prediction.get("claim_accepted"))
            invalid_opportunities += 1
            if accepted:
                accepted_predictions += 1
                incorrect_accepted += 1
                accepted_invalid += 1
            else:
                unsupported_abstain_opportunities += 1
                unsupported_abstain_hits += 1
        for label in expected:
            if _outcomes(label).get("genuine_discrepancy") is True:
                genuine_findings += 1
                if closed_rule_supported(label):
                    genuine_closed += 1
        if case.get("negative_unit") is True:
            negative_units += 1
            if predicted:
                case_false_positives += 1
            else:
                case_true_negatives += 1

        expects_abstention = bool(case.get("expected_abstention"))
        abstained = bool(predicted_case.get("abstained"))
        if abstained:
            abstained_cases += 1
        if expects_abstention:
            abstain_expected += 1
            if abstained:
                abstain_correct += 1
        else:
            abstain_not_expected += 1
            if abstained:
                abstain_incorrect += 1

    precision = Ratio(true_positives, true_positives + false_positives)
    recall = Ratio(true_positives, true_positives + false_negatives)
    negatives_defined = negative_units > 0
    return {
        "level": "finding",
        "true_positives": true_positives,
        "false_positives": false_positives,
        "false_negatives": false_negatives,
        "precision": precision.as_dict(),
        "recall": recall.as_dict(),
        "f1": f1_counts(true_positives, false_positives, false_negatives),
        "genuine_evidence_acceptance": Ratio(genuine_hits, genuine_labels).as_dict(),
        "closed_rule_acceptance": Ratio(closed_hits, closed_labels).as_dict(),
        "closed_rule_coverage": Ratio(genuine_closed, genuine_findings).as_dict(),
        "legitimate_finding_acceptance": Ratio(genuine_hits, genuine_labels).as_dict(),
        "false_acceptance_among_accepted_predictions": Ratio(incorrect_accepted, accepted_predictions).as_dict(),
        "false_acceptance_among_invalid_opportunities": Ratio(accepted_invalid, invalid_opportunities).as_dict(),
        "false_acceptance": Ratio(incorrect_accepted, accepted_predictions).as_dict(),
        "false_rejection": Ratio(false_reject_hits, genuine_labels).as_dict(),
        "abstention_on_supported_findings": Ratio(supported_abstain_hits, supported_abstain_opportunities).as_dict(),
        "abstention_on_unsupported_findings": Ratio(unsupported_abstain_hits, unsupported_abstain_opportunities).as_dict(),
        "abstention": {
            "cases_abstained": abstained_cases,
            "case_count": len(cases),
            "correct": Ratio(abstain_correct, abstain_expected).as_dict(),
            "incorrect": Ratio(abstain_incorrect, abstain_not_expected).as_dict(),
        },
        "case_level": {
            "negative_units": negative_units,
            "true_negatives": case_true_negatives if negatives_defined else None,
            "false_positives": case_false_positives if negatives_defined else None,
            "false_positive_rate": (
                Ratio(case_false_positives, negative_units).as_dict() if negatives_defined else None
            ),
        },
        "sample_size": {
            "cases": len(cases),
            "expected_findings": true_positives + false_negatives,
            "predicted_findings": true_positives + false_positives,
        },
        "denominator_notes": {
            "finding_level": "True positives, false positives, and false negatives count findings.",
            "case_level": "True negatives and the case false-positive rate count only cases with negative_unit.",
            "genuine_evidence_acceptance": "Numerator is accepted evidence-supported findings. Denominator is every evidence-supported finding, matched or missed.",
            "closed_rule_acceptance": "Numerator is accepted findings the closed rule supports. Denominator is every such finding, including ones the system missed.",
            "closed_rule_coverage": "Numerator is genuine findings the closed rule supports. Denominator is every genuine finding.",
            "abstention_on_supported_findings": "A missed finding counts as abstention only when the case abstained. A miss beside other predictions is a false negative.",
        },
    }
