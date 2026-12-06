"""One-to-one finding matches.

A match needs the category, entity, transaction, field set, field values, and
relationship. Shared words are ignored because the normaliser drops summary text.

When several predictions match one expected finding, the lowest ``prediction_id``
wins. The others stay unmatched. This is deterministic and can hide a second,
equally exact prediction. It does not decide which wording was better.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any


def _values_equal(expected: Any, predicted: Any) -> bool:
    if expected is None or predicted is None:
        return expected is None and predicted is None
    if isinstance(expected, str) and isinstance(predicted, str):
        try:
            return Decimal(expected) == Decimal(predicted)
        except Exception:
            return expected == predicted
    return expected == predicted


def _relationship_holds(fields: dict[str, Any], relationship: dict[str, Any]) -> bool:
    left = fields.get(str(relationship["left"]))
    right = fields.get(str(relationship["right"]))
    if left is None or right is None:
        return False
    try:
        gap = Decimal(str(left)) - Decimal(str(right))
    except Exception:
        return False
    op = relationship.get("op")
    if op == "greater_than":
        return gap > 0
    if op == "equal":
        return gap == 0
    return False


def compatible(expected: dict[str, Any], predicted: dict[str, Any]) -> bool:
    """Return whether this pair agrees on identity, values, and relationships."""
    if expected.get("category") != predicted.get("category"):
        return False
    if expected.get("entity") != predicted.get("entity"):
        return False
    if expected.get("transaction_id") != predicted.get("transaction_id"):
        return False
    if set(expected.get("field_identities") or []) != set(predicted.get("field_identities") or []):
        return False
    expected_fields = dict(expected.get("fields") or {})
    predicted_fields = dict(predicted.get("fields") or {})
    if set(expected_fields) != set(predicted_fields):
        return False
    if any(not _values_equal(expected_fields[name], predicted_fields[name]) for name in expected_fields):
        return False
    expected_relations = expected.get("relationships") or []
    predicted_relations = predicted.get("relationships") or []
    if expected_relations != predicted_relations:
        return False
    return all(_relationship_holds(predicted_fields, item) for item in expected_relations)


def maximum_assignment(edges: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Maximum-cardinality one-to-one assignment.

    Among assignments with the most pairs, the lexicographically smallest
    sorted pair list wins. Exact identity keys form disjoint cliques, so a
    greedy pass would have the same cardinality. Overlapping candidates that
    are not a clique need this search. The search is for the small finding
    lists in one case.
    """
    by_left: dict[str, list[str]] = {}
    for left, right in edges:
        by_left.setdefault(left, [])
    for left, right in edges:
        if right not in by_left[left]:
            by_left[left].append(right)
    lefts = sorted(by_left)
    for left in lefts:
        by_left[left].sort()
    best: list[tuple[str, str]] = []

    def consider(chosen: list[tuple[str, str]]) -> None:
        nonlocal best
        ordered = sorted(chosen)
        if len(ordered) > len(best) or (len(ordered) == len(best) and ordered < best):
            best = ordered

    def search(index: int, used: set[str], chosen: list[tuple[str, str]]) -> None:
        if len(chosen) + (len(lefts) - index) < len(best):
            return
        if index == len(lefts):
            consider(chosen)
            return
        left = lefts[index]
        search(index + 1, used, chosen)
        for right in by_left[left]:
            if right in used:
                continue
            used.add(right)
            chosen.append((left, right))
            search(index + 1, used, chosen)
            chosen.pop()
            used.remove(right)

    search(0, set(), [])
    return best


def match_findings(
    expected: list[dict[str, Any]],
    predicted: list[dict[str, Any]],
) -> dict[str, Any]:
    """One-to-one match with maximum cardinality and a stable tie-break."""
    expected_by_id = {str(item.get("finding_id")): item for item in expected}
    predicted_by_id = {str(item.get("prediction_id")): item for item in predicted}
    edges = [
        (left, right)
        for left, label in expected_by_id.items()
        for right, prediction in predicted_by_id.items()
        if compatible(label, prediction)
    ]
    assigned = maximum_assignment(edges)
    used_predictions = {right for _, right in assigned}
    used_labels = {left for left, _ in assigned}
    pairs = [(expected_by_id[left], predicted_by_id[right]) for left, right in assigned]
    missed = [expected_by_id[left] for left in sorted(expected_by_id) if left not in used_labels]
    extras = [predicted_by_id[right] for right in sorted(predicted_by_id) if right not in used_predictions]
    return {
        "pairs": pairs,
        "false_negatives": missed,
        "false_positives": extras,
    }
