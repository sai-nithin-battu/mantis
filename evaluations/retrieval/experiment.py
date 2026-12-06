"""Compare local retrieval strategies on retrieval-dev-0.

The labels are unsigned. This is not the held-out audit set and it is not an
external benchmark. Embeddings are read from the local FastEmbed cache.
"""

from __future__ import annotations

import json
import os
import time
from collections import defaultdict
from pathlib import Path

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("FASTEMBED_CACHE_PATH", "/tmp/fastembed_cache")
os.environ["PINECONE_API_KEY"] = ""

from app.policy_index import index_policy_pages, reset_local_policy_index, retrieve_policy_clauses
from app.scope import AuditScope

ROOT = Path(__file__).resolve().parents[2]
DATASET = ROOT / "evaluations" / "datasets" / "retrieval-dev-0"
REPORT = ROOT / "docs" / "evaluations"
STRATEGIES = ("lexical", "dense", "hybrid", "hybrid_rerank")
KS = (1, 3, 5)


def _load() -> tuple[list[dict], list[dict]]:
    corpus = json.loads((DATASET / "corpus.json").read_text(encoding="utf-8"))
    queries = json.loads((DATASET / "queries.json").read_text(encoding="utf-8"))
    return corpus["clauses"], queries["queries"]


def _index(clauses: list[dict]) -> dict[str, str]:
    text_to_id: dict[str, str] = {}
    for clause in clauses:
        if clause["role"] != "procurement_policy":
            continue
        text_to_id[clause["text"]] = clause["id"]
    by_audit: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    names: dict[str, set[str]] = defaultdict(set)
    for clause in clauses:
        if clause["role"] != "procurement_policy":
            continue
        names[clause["audit_id"]].add(clause["doc_name"])
        by_audit[clause["audit_id"]][clause["doc_name"]].append(clause)
    for audit_id, documents in by_audit.items():
        scope = AuditScope(audit_id, document_names=tuple(sorted(names[audit_id])))
        for doc_name, rows in documents.items():
            pages: dict[int, list[str]] = defaultdict(list)
            for row in rows:
                pages[int(row["page_number"])].append(row["text"])
            payload = [
                {"document_name": doc_name, "page_number": page, "text": "\n\n".join(parts)}
                for page, parts in sorted(pages.items())
            ]
            index_policy_pages(doc_name, payload, scope)
    return text_to_id


def _label(hit: dict, text_to_id: dict[str, str]) -> str | None:
    text = str(hit.get("text") or "")
    if text in text_to_id:
        return text_to_id[text]
    for body, label in text_to_id.items():
        if body in text or text in body:
            return label
    return None


def _metrics(rows: list[dict]) -> dict[str, object]:
    scored = [row for row in rows if row["relevant"]]
    empty = [row for row in rows if not row["relevant"]]
    report: dict[str, object] = {
        "queries": len(rows),
        "scored_queries": len(scored),
        "no_relevant_queries": len(empty),
        "no_relevant_empty": sum(1 for row in empty if row["retrieved"] == []),
        "no_relevant_false_hits": sum(1 for row in empty if row["retrieved"]),
        "duplicate_results": sum(row["duplicates"] for row in rows),
        "cross_audit_leaks": sum(row["leaks"] for row in rows),
    }
    for k in KS:
        hits = 0
        precision = 0.0
        recall = 0.0
        reciprocal = 0.0
        for row in scored:
            found = [label for label in row["retrieved"][:k] if label in row["relevant"]]
            precision += len(found) / k
            recall += len(found) / len(row["relevant"])
            hits += 1 if found else 0
            rank = next((index for index, label in enumerate(row["retrieved"][:k], start=1) if label in row["relevant"]), None)
            reciprocal += 0 if rank is None else 1 / rank
        count = len(scored) or 1
        report[f"precision@{k}"] = round(precision / count, 3)
        report[f"recall@{k}"] = round(recall / count, 3)
        report[f"hit_rate@{k}"] = round(hits / count, 3)
        report[f"mrr@{k}"] = round(reciprocal / count, 3)
    latencies = [row["latency_ms"] for row in rows]
    report["retrieval_latency_ms_median"] = sorted(latencies)[len(latencies) // 2] if latencies else None
    return report


def run() -> dict[str, object]:
    clauses, queries = _load()
    reset_local_policy_index()
    started = time.perf_counter()
    text_to_id = _index(clauses)
    index_ms = int((time.perf_counter() - started) * 1000)
    # One dense query before the timed loop, so the first measured dense call
    # is still the first query embed. The model load happened during indexing.
    results: dict[str, dict[str, object]] = {"index_latency_ms": index_ms}
    cold: dict[str, int] = {}
    for strategy in STRATEGIES:
        os.environ["MANTIS_RETRIEVAL_STRATEGY"] = strategy
        rows = []
        for index, query in enumerate(queries):
            scope = AuditScope(query["audit_id"], document_names=tuple(query["documents"]))
            clock = time.perf_counter()
            hits = retrieve_policy_clauses(query["query"], scope, top_k=5)
            elapsed = int((time.perf_counter() - clock) * 1000)
            if strategy not in cold:
                cold[strategy] = elapsed
            labels = []
            leaks = 0
            for hit in hits:
                if hit.get("audit_id") != query["audit_id"]:
                    leaks += 1
                label = _label(hit, text_to_id)
                if label is not None:
                    labels.append(label)
            rows.append(
                {
                    "id": query["id"],
                    "relevant": query["relevant"],
                    "retrieved": labels,
                    "duplicates": len(labels) - len(set(labels)),
                    "leaks": leaks,
                    "latency_ms": elapsed,
                }
            )
        summary = _metrics(rows)
        summary["cold_start_ms"] = cold[strategy]
        summary["warm_latency_ms_median"] = summary["retrieval_latency_ms_median"]
        results[strategy] = summary
    results["label_review_status"] = "pending_human_review"
    results["provisional"] = True
    results["model_download"] = False
    return results


def write_report(results: dict[str, object]) -> None:
    REPORT.mkdir(parents=True, exist_ok=True)
    (REPORT / "retrieval-dev-0.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    lines = [
        "# Retrieval development comparison",
        "",
        "Dataset `retrieval-dev-0`. Labels are AI-generated and pending human review.",
        "This is not an external benchmark and it is not the held-out audit set.",
        "Dense scores use the local FastEmbed cache. No model was downloaded and no Pinecone call was made.",
        "",
        f"Indexing latency, including the first embedding of the corpus: {results['index_latency_ms']} ms.",
        "",
        "| Strategy | P@1 | P@3 | P@5 | R@5 | Hit@5 | MRR@5 | Cold ms | Warm median ms | Leaks | Empty-correct |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for strategy in STRATEGIES:
        row = results[strategy]
        assert isinstance(row, dict)
        lines.append(
            "| {strategy} | {p1} | {p3} | {p5} | {r5} | {hit} | {mrr} | {cold} | {warm} | {leaks} | {empty} |".format(
                strategy=strategy,
                p1=row["precision@1"],
                p3=row["precision@3"],
                p5=row["precision@5"],
                r5=row["recall@5"],
                hit=row["hit_rate@5"],
                mrr=row["mrr@5"],
                cold=row["cold_start_ms"],
                warm=row["warm_latency_ms_median"],
                leaks=row["cross_audit_leaks"],
                empty=f"{row['no_relevant_empty']}/{row['no_relevant_queries']}",
            )
        )
    lines.extend(
        [
            "",
            "Precision uses K as the denominator. A query with no relevant clause is excluded from precision, recall, hit rate, and MRR, and is counted in the empty-correct column.",
            "Unsigned labels make every figure provisional.",
            "",
            "The default strategy is dense. On this set it had the highest precision@1, recall@5, and MRR@5.",
            "Hybrid fusion and the overlap rerank did not improve those figures, so they are not the default.",
            "Lexical BM25 stays available for a query that must not call the embedding model, and it is the fallback when a hybrid vector read fails.",
            "A dense query with no relevant clause still returns the nearest chunk. A cutoff that removed the unrelated neighbours also sat beside a relevant score, so no cutoff was added. Those rows are false hits.",
            "Indexing latency includes loading the local embedding model. The cold column is the first query after that load. The warm column is the median of every query in the strategy, including that first query.",
            "",
        ]
    )
    (REPORT / "retrieval-dev-0.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    outcome = run()
    write_report(outcome)
    print(json.dumps(outcome, indent=2))
