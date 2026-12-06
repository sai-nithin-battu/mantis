"""Ratios that stay undefined when the denominator is zero."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Ratio:
    """A count over a count. ``value`` is None when nothing was eligible."""

    numerator: int
    denominator: int

    @property
    def value(self) -> float | None:
        if self.denominator == 0:
            return None
        return self.numerator / self.denominator

    def as_dict(self) -> dict[str, int | float | None]:
        return {
            "numerator": self.numerator,
            "denominator": self.denominator,
            "value": self.value,
            "sample_size": self.denominator,
        }


def f1_counts(true_positives: int, false_positives: int, false_negatives: int) -> dict[str, int | float | None | str]:
    """F1 = 2TP / (2TP + FP + FN).

    Zero when that denominator is positive and TP is zero. Unavailable only
    when the denominator is zero. Precision and recall stay independent.
    """
    denominator = (2 * true_positives) + false_positives + false_negatives
    if denominator == 0:
        return {
            "value": None,
            "numerator": 0,
            "denominator": 0,
            "sample_size": 0,
            "status": "unavailable",
        }
    return {
        "value": (2 * true_positives) / denominator,
        "numerator": 2 * true_positives,
        "denominator": denominator,
        "sample_size": true_positives + false_positives + false_negatives,
        "status": "ok",
    }
