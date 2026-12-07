"""Retrieval metrics at K.

Precision uses K as the denominator even when fewer than K clauses come back.
The missing positions are not hits.

A repeated clause id counts once. Its later copy still occupies a rank, and it
does not create another relevant hit.

Queries with no relevant clauses are excluded from precision, recall, hit rate,
and MRR. They are counted on their own. MRR is truncated at K: a first hit
after K scores 0.
"""

from __future__ import annotations

from typing import Any

from evaluations.scoring.rates import Ratio


def _unique_in_order(ids: list[str], limit: int) -> list[str]:
    seen: list[str] = []
    for clause_id in ids[:limit]:
        if clause_id not in seen:
            seen.append(clause_id)
    return seen


def _first_relevant_rank(retrieved: list[str], relevant: set[str], k: int) -> int | None:
    for index, clause_id in enumerate(retrieved[:k], start=1):
        if clause_id in relevant:
            return index
    return None


def score_retrieval(queries: list[dict[str, Any]], k: int) -> dict[str, Any]:
    """Score one K. ``queries`` items have ``relevant``, ``retrieved``, and ``no_relevant``."""
    if k not in {1, 3, 5}:
        raise ValueError("K must be 1, 3, or 5")
    eligible: list[dict[str, Any]] = []
    no_relevant = 0
    unavailable = 0
    not_performed = 0
    observed = 0
    for query in queries:
        status = str(query.get("observation") or "observed")
        if status == "unavailable":
            unavailable += 1
            continue
        if status == "not_performed":
            not_performed += 1
            continue
        if status != "observed":
            unavailable += 1
            continue
        observed += 1
        if query.get("no_relevant") is True or not set(query.get("relevant") or []):
            no_relevant += 1
            continue
        eligible.append(query)
    precision_hits = 0
    recall_hits = 0
    recall_total = 0
    hits = 0
    reciprocal = 0.0
    for query in eligible:
        relevant = set(query.get("relevant") or [])
        retrieved = [str(item) for item in query.get("retrieved") or []]
        unique = [item for item in _unique_in_order(retrieved, k) if item in relevant]
        precision_hits += len(unique)
        recall_hits += len(unique)
        recall_total += len(relevant)
        rank = _first_relevant_rank(retrieved, relevant, k)
        if rank is not None:
            hits += 1
            reciprocal += 1 / rank
    precision = Ratio(precision_hits, k * len(eligible))
    recall = Ratio(recall_hits, recall_total)
    hit_rate = Ratio(hits, len(eligible))
    return {
        "k": k,
        "precision": precision.as_dict(),
        "recall": recall.as_dict(),
        "hit_rate": hit_rate.as_dict(),
        "mrr": {
            "value": (reciprocal / len(eligible)) if eligible else None,
            "numerator_sum": reciprocal,
            "denominator": len(eligible),
            "sample_size": len(eligible),
            "truncated_at_k": True,
        },
        "queries_with_relevant_clauses": len(eligible),
        "queries_with_no_relevant_clauses": no_relevant,
        "fewer_than_k_counts_as_missed_slots": True,
        "observations": {
            "observed": observed,
            "not_performed": not_performed,
            "unavailable": unavailable,
        },
    }


def score_retrieval_suite(queries: list[dict[str, Any]]) -> dict[str, Any]:
    """Return precision, recall, hit rate, and MRR at 1, 3, and 5."""
    return {f"k_{k}": score_retrieval(queries, k) for k in (1, 3, 5)}
