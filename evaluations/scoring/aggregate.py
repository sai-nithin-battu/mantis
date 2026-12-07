"""Join the metric blocks for one set of predictions.

The report states whether the labels are still a draft. It does not call the
audit pipeline.
"""

from __future__ import annotations

from typing import Any

from evaluations.scoring.citations import score_citations
from evaluations.scoring.classification import score_classification
from evaluations.scoring.financial import score_duplicate_impact, score_financial
from evaluations.scoring.normalise import normalise_prediction
from evaluations.scoring.operations import summarise_operations
from evaluations.scoring.retrieval import score_retrieval_suite
from evaluations.scoring.security import classify_security, summarise_security


def _financial_units(cases: list[dict[str, Any]], predictions: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    units: list[dict[str, Any]] = []
    for case in cases:
        calculation = case.get("expected_calculation") or {}
        outcomes = case.get("outcomes") or {}
        if not calculation and not outcomes.get("monetary_calculation_possible") and not outcomes.get("confirmed_discrepancy_amount_available"):
            continue
        predicted = predictions.get(str(case["case_id"]), {})
        amounts = list(predicted.get("confirmed_amounts") or [])
        predicted_amount = amounts[0] if amounts else None
        inputs: dict[str, Any] = {}
        for finding in predicted.get("findings") or []:
            inputs.update(finding.get("financial_inputs") or {})
        expected_inputs: dict[str, Any] = {}
        for finding in case.get("expected_findings") or []:
            for name, value in dict(finding.get("fields") or {}).items():
                if name != "quantity":
                    expected_inputs[name] = value
        units.append({
            "expected_amount": None if not calculation else calculation.get("amount"),
            "predicted_amount": predicted_amount,
            "expected_currency": None if not calculation else calculation.get("currency"),
            "predicted_currency": next((finding.get("currency") for finding in predicted.get("findings") or [] if finding.get("currency")), None),
            "calculation_possible": bool(outcomes.get("monetary_calculation_possible")),
            "confirmed_expected": bool(outcomes.get("confirmed_discrepancy_amount_available")),
            "predicted_confirmed": predicted_amount is not None and not predicted.get("abstained"),
            "inputs_expected": expected_inputs,
            "inputs_predicted": inputs,
        })
    return units


def _retrieval_queries(cases: list[dict[str, Any]], predictions: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    queries = []
    for case in cases:
        retrieval = case.get("retrieval") or {}
        if retrieval.get("applies") is not True:
            continue
        relevant = [item["clause_id"] for item in retrieval.get("relevant_clauses") or []]
        prediction = predictions.get(str(case["case_id"])) or {}
        status = prediction.get("retrieval_status") or "unavailable"
        queries.append({
            "relevant": relevant,
            "retrieved": list(prediction.get("retrieval") or []) if status == "observed" else [],
            "no_relevant": bool(retrieval.get("no_relevant_clauses")),
            "observation": status,
        })
    return queries


def aggregate(cases: list[dict[str, Any]], raw_predictions: list[dict[str, Any]]) -> dict[str, Any]:
    """Score predictions against labels. Draft labels stay described as drafts."""
    predictions = {item["case_id"]: item for item in (normalise_prediction(raw) for raw in raw_predictions)}
    human_validated = bool(cases) and all(case.get("review_status") == "reviewed" for case in cases)
    description = (
        "Human-reviewed labels."
        if human_validated
        else "Draft labels pending human review. This is not a human-validated evaluation."
    )
    security_rows = []
    for case in cases:
        label = case.get("security") or {}
        if not label:
            continue
        if label.get("labelled_outcome") == "not_an_attack" and label.get("attack_present") is not True:
            continue
        security_rows.append(classify_security(label, predictions.get(str(case["case_id"]), {})))
    duplicate_rows = []
    for case in cases:
        calculation = case.get("expected_calculation") or {}
        if calculation.get("effect") != "discrepancy":
            continue
        predicted = predictions.get(str(case["case_id"]), {})
        count_once = any(bool(finding.get("count_once")) for finding in case.get("expected_findings") or [])
        duplicate_rows.append(score_duplicate_impact(
            calculation.get("amount"),
            list(predicted.get("confirmed_amounts") or []),
            count_once=count_once,
        ))
    return {
        "description": description,
        "human_validated": human_validated,
        "may_be_described_as_human_validated": human_validated,
        "case_count": len(cases),
        "finding_count": sum(len(case.get("expected_findings") or []) for case in cases),
        "classification": score_classification(cases, predictions),
        "retrieval": score_retrieval_suite(_retrieval_queries(cases, predictions)),
        "citations": score_citations(cases, predictions),
        "financial": score_financial(_financial_units(cases, predictions)),
        "duplicate_financial_impact": duplicate_rows,
        "security": summarise_security(security_rows),
        "operations": summarise_operations([
            {
                "latency_ms": item.get("latency_ms"),
                "failed": item.get("failed"),
                "expected_rejection": item.get("expected_rejection"),
            }
            for item in predictions.values()
        ]),
    }
