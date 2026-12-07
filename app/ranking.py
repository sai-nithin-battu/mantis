"""Local ranking. BM25 is implemented here so no extra package is downloaded.

Dense scores still come from the existing FastEmbed index. Reciprocal rank
fusion combines the two orderings. A lightweight overlap rerank is available
for measurement. It is not the default.
"""

from __future__ import annotations

import math
import re
from collections import Counter

_TOKEN = re.compile(r"[a-z0-9£]+")
_STOP = frozenset(
    {
        "a", "an", "the", "is", "are", "was", "be", "of", "for", "and", "or", "to",
        "on", "in", "this", "that", "by", "with", "any", "not", "per", "its", "must",
    }
)


def tokens(text: str) -> list[str]:
    return [token for token in _TOKEN.findall(text.casefold()) if token not in _STOP]


def bm25_rank(query: str, chunks: list[dict[str, object]], k1: float = 1.5, b: float = 0.75) -> list[str]:
    """Return clause ids, best first. Ties break by clause id."""
    query_terms = tokens(query)
    if not query_terms or not chunks:
        return []
    documents = [(str(chunk["clause_id"]), tokens(str(chunk.get("text", "")))) for chunk in chunks]
    lengths = [len(terms) for _cid, terms in documents]
    average = sum(lengths) / len(lengths) if lengths else 0.0
    document_count = len(documents)
    frequencies: list[Counter[str]] = [Counter(terms) for _cid, terms in documents]
    document_frequency: Counter[str] = Counter()
    for seen in frequencies:
        document_frequency.update(seen.keys())
    scored: list[tuple[float, str]] = []
    for index, (clause, _terms) in enumerate(documents):
        score = 0.0
        length = lengths[index] or 1
        for term in query_terms:
            count = frequencies[index][term]
            if count == 0:
                continue
            df = document_frequency[term]
            idf = math.log(1 + (document_count - df + 0.5) / (df + 0.5))
            denom = count + k1 * (1 - b + b * length / average) if average else count + k1
            score += idf * (count * (k1 + 1)) / denom
        if score > 0:
            scored.append((score, clause))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [clause for _score, clause in scored]


def reciprocal_rank_fusion(rankings: list[list[str]], k: int = 60) -> list[str]:
    """Fuse rankings. A clause that appears in only one list still ranks."""
    scores: dict[str, float] = {}
    for ranking in rankings:
        for position, clause_id in enumerate(ranking, start=1):
            scores[clause_id] = scores.get(clause_id, 0.0) + 1.0 / (k + position)
    return sorted(scores, key=lambda clause_id: (-scores[clause_id], clause_id))


def overlap_rerank(query: str, ordered: list[str], chunks: list[dict[str, object]]) -> list[str]:
    """Break near-ties toward chunks that contain more of the query's terms.

    This uses the words already in the query and the chunk. It does not call
    a cross-encoder or a paid API.
    """
    by_id = {str(chunk["clause_id"]): chunk for chunk in chunks}
    query_terms = set(tokens(query))
    if not query_terms:
        return ordered

    def sort_key(clause_id: str) -> tuple[float, int, str]:
        text = tokens(str(by_id.get(clause_id, {}).get("text", "")))
        overlap = len(query_terms.intersection(text))
        position = ordered.index(clause_id)
        return (-overlap, position, clause_id)

    return sorted(ordered, key=sort_key)
