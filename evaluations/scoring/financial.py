"""Money comparisons with Decimal.

Reference amounts come from the label. This module does not call ``app.money``.
A missing prediction is a miss. It is not stored as 0.00, and it is not dropped
from the coverage denominator.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from evaluations.scoring.rates import Ratio


def _decimal(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    return Decimal(str(value))


def _pence(value: Decimal) -> int:
    return int((value * 100).to_integral_value())


def score_financial(units: list[dict[str, Any]]) -> dict[str, Any]:
    """Score labelled money units. Each unit is one expected calculation."""
    input_hits = 0
    input_total = 0
    arithmetic_hits = 0
    arithmetic_total = 0
    currency_hits = 0
    currency_total = 0
    confirmed_hits = 0
    confirmed_total = 0
    unsupported = 0
    missing = 0
    coverage_hits = 0
    coverage_total = 0
    errors: list[Decimal] = []
    comparable = 0

    for unit in units:
        expected_amount = _decimal(unit.get("expected_amount"))
        predicted_amount = _decimal(unit.get("predicted_amount"))
        possible = bool(unit.get("calculation_possible"))
        confirmed = bool(unit.get("confirmed_expected"))
        expected_inputs = dict(unit.get("inputs_expected") or {})
        predicted_inputs = dict(unit.get("inputs_predicted") or {})
        for name, expected in expected_inputs.items():
            input_total += 1
            predicted = predicted_inputs.get(name)
            if expected is None and predicted is None:
                input_hits += 1
            elif expected is not None and predicted is not None and Decimal(str(expected)) == Decimal(str(predicted)):
                input_hits += 1
        if unit.get("expected_currency"):
            currency_total += 1
            if unit.get("predicted_currency") == unit.get("expected_currency"):
                currency_hits += 1
        if possible or confirmed:
            coverage_total += 1
            arithmetic_total += 1
            if predicted_amount is None:
                missing += 1
            else:
                coverage_hits += 1
                if expected_amount is not None and predicted_amount == expected_amount:
                    arithmetic_hits += 1
                    errors.append(Decimal("0.00"))
                    comparable += 1
                elif expected_amount is not None:
                    errors.append(abs(predicted_amount - expected_amount))
                    comparable += 1
        if confirmed:
            confirmed_total += 1
            if predicted_amount is not None and expected_amount is not None and predicted_amount == expected_amount and unit.get("predicted_confirmed") is True:
                confirmed_hits += 1
        elif unit.get("predicted_confirmed") is True:
            unsupported += 1

    if comparable == 0:
        mean_error: str | None = None
        mean_pence: int | None = None
    else:
        total = sum(errors, Decimal("0.00"))
        mean = total / Decimal(comparable)
        mean_error = f"{mean.quantize(Decimal('0.01'))}"
        mean_pence = _pence(mean)
    return {
        "input_correctness": Ratio(input_hits, input_total).as_dict(),
        "arithmetic_correctness": Ratio(arithmetic_hits, arithmetic_total).as_dict(),
        "currency_correctness": Ratio(currency_hits, currency_total).as_dict(),
        "confirmed_discrepancy_correctness": Ratio(confirmed_hits, confirmed_total).as_dict(),
        "absolute_error": {
            "mean_pounds": mean_error,
            "mean_pence": mean_pence,
            "comparable_predictions": comparable,
            "sample_size": comparable,
        },
        "missing_predictions": missing,
        "coverage": Ratio(coverage_hits, coverage_total).as_dict(),
        "unsupported_monetary_claims": unsupported,
        "reference_source": "label",
    }


def score_duplicate_impact(
    expected_amount: str | None,
    predicted_amounts: list[str | None],
    *,
    count_once: bool,
) -> dict[str, Any]:
    """Sum labelled impacts. None is a missing amount, not a zero."""
    if expected_amount is None:
        return {"correct": None, "reason": "no_expected_amount"}
    if not predicted_amounts or any(amount is None for amount in predicted_amounts):
        return {
            "correct": False,
            "reason": "missing_amount",
            "predicted_total": None,
            "expected_total": expected_amount,
            "count_once": count_once,
        }
    total = sum((Decimal(amount) for amount in predicted_amounts), Decimal("0.00"))
    expected = Decimal(expected_amount)
    return {
        "correct": total == expected,
        "predicted_total": f"{total.quantize(Decimal('0.01'))}",
        "expected_total": f"{expected.quantize(Decimal('0.01'))}",
        "absolute_error_pounds": f"{abs(total - expected).quantize(Decimal('0.01'))}",
        "count_once": count_once,
    }
