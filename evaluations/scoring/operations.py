"""Operational counts for a scorer run.

Nearest-rank percentiles need at least one sample. They are descriptive.
They are not a live benchmark.
"""

from __future__ import annotations

import math
from typing import Any

from evaluations.scoring.rates import Ratio


def nearest_rank(values: list[float], percentile: float) -> float | None:
    """Return the nearest-rank percentile. Percentile is on a 0–100 scale."""
    if not values:
        return None
    ordered = sorted(values)
    rank = math.ceil(percentile / 100 * len(ordered))
    return ordered[max(0, rank - 1)]


def summarise_operations(events: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarise timings and failures. An empty run leaves rates undefined."""
    latencies = [float(event["latency_ms"]) for event in events if event.get("latency_ms") is not None]
    started = len(events)
    expected_rejections = sum(1 for event in events if event.get("expected_rejection"))
    failures = sum(1 for event in events if event.get("failed") and not event.get("expected_rejection"))
    return {
        "started": started,
        "failures": failures,
        "expected_rejections": expected_rejections,
        "error_rate": Ratio(failures, started).as_dict(),
        "expected_rejection_note": "A rejected malformed or oversized upload is not an operational failure.",
        "median_ms": nearest_rank(latencies, 50),
        "p95_ms": nearest_rank(latencies, 95),
        "latency_sample_size": len(latencies),
        "small_sample": len(latencies) < 20,
        "live_benchmark": False,
    }
