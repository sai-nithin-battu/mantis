"""Measure parsing, policy indexing, and async audit orchestration.

Batches of 10, 50, and 100 synthetic PDFs are timed without Groq or Pinecone.
The chat model is a local stand-in that sleeps for ``--llm-delay-ms`` and
returns no findings. Policy pages are embedded with FastEmbed into the
in-memory index.

    python benchmarks/run_scale.py

The command also refreshes ``BENCHMARKS.md`` with the mock quality and
security results.
"""

from __future__ import annotations

import argparse
import asyncio
import math
import os
import sys
import time
import tracemalloc
import warnings
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

warnings.filterwarnings("ignore", message=".*fitz.*", category=FutureWarning)
import fitz

from app.parser import extract_pages_from_pdf
from app.policy_index import index_policy_pages, reset_local_policy_index
from app.scope import AuditScope, new_audit_id

DEFAULT_SIZES = (10, 50, 100)


@dataclass
class BatchResult:
    """Wall-clock and per-document figures for one batch size."""

    documents: int
    total_seconds: float
    p50_ms: float
    p95_ms: float
    peak_bytes: int
    docs_per_second: float
    parse_seconds: float
    index_seconds: float
    audit_seconds: float


class _StandInModel:
    """Chat-model stand-in. It sleeps, then returns an empty audit."""

    offline = True

    def __init__(self, delay_seconds: float) -> None:
        self._delay = delay_seconds

    def _pause(self) -> None:
        if self._delay > 0:
            time.sleep(self._delay)

    def invoke(self, _messages: Any) -> Any:
        self._pause()
        return SimpleNamespace(content="No additional figures were stated.")

    def with_structured_output(self, _schema: Any) -> Any:
        parent = self

        class _Structured:
            def invoke(_self: Any, _messages: Any) -> Any:
                parent._pause()
                from app.graph import DiscrepancyBatch

                return DiscrepancyBatch(discrepancies=[])

        return _Structured()


def percentile(values: list[float], fraction: float) -> float:
    """Linear percentile. ``fraction`` is between 0 and 1."""
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (len(ordered) - 1) * fraction
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return ordered[low]
    weight = rank - low
    return ordered[low] * (1 - weight) + ordered[high] * weight


def _kind(index: int) -> str:
    """About one document in five is a policy. The rest are contracts or invoices."""
    slot = index % 5
    if slot == 0:
        return "policy"
    if slot in {1, 2}:
        return "contract"
    return "invoice"


def _lines(index: int, kind: str) -> list[str]:
    if kind == "policy":
        return [
            f"Procurement policy {index}.",
            "Suppliers must bill the contracted hourly rate and the contracted payment terms.",
            "CFO approval is required for any single invoice over £25,000.",
            "Late fees above 2% are banned.",
        ]
    if kind == "invoice":
        rate = 145 if index % 2 == 0 else 120
        return [
            f"Tax invoice INV-{index}.",
            "Hours worked: 10.",
            f"Hourly rate billed: £{rate}/hr.",
            "Payment terms are Net 15 from the invoice date.",
            f"Invoice total: £{rate * 10:,}.",
        ]
    return [
        f"Services agreement {index}.",
        "The contracted hourly rate is £120/hr.",
        "Payment terms are Net 30 from the invoice date.",
        "The cap on travel expenses is £5,000 per engagement.",
    ]


def render_pdf(index: int, kind: str) -> bytes:
    """One short page. Each sentence stays on its own line."""
    document = fitz.open()
    page = document.new_page()
    y = 72.0
    for line in _lines(index, kind):
        page.insert_text(fitz.Point(54, y), line, fontsize=11, fontname="helv")
        y += 18
    payload = document.tobytes()
    document.close()
    return payload


def build_batch(count: int) -> list[tuple[str, str, bytes]]:
    """Return ``(filename, kind, pdf bytes)`` for a synthetic batch."""
    documents: list[tuple[str, str, bytes]] = []
    for index in range(1, count + 1):
        kind = _kind(index)
        filename = f"scale-{count}-{index:04d}-{kind}.pdf"
        documents.append((filename, kind, render_pdf(index, kind)))
    return documents


def _isolate_services() -> tuple[dict[str, str | None], Path]:
    """Drop hosted credentials for the duration of a batch."""
    from app import graph

    saved = {
        "PINECONE_API_KEY": os.environ.get("PINECONE_API_KEY"),
        "GROQ_API_KEY": os.environ.get("GROQ_API_KEY"),
    }
    os.environ.pop("PINECONE_API_KEY", None)
    os.environ.pop("GROQ_API_KEY", None)
    previous = graph._ENV_FILE
    graph._ENV_FILE = ROOT / ".scale-no-env"
    return saved, previous


def _restore_services(saved: dict[str, str | None], previous_env: Path) -> None:
    from app import graph

    graph._ENV_FILE = previous_env
    for key, value in saved.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value


def _audit_one(pages: list[dict[str, Any]]) -> None:
    from app.graph import run_audit_pipeline

    async def _run() -> None:
        run = run_audit_pipeline(pages, AuditScope(new_audit_id()))
        async for _event in run:
            pass

    asyncio.run(_run())


async def _audit_all(
    groups: list[list[dict[str, Any]]],
    concurrency: int,
    delay_seconds: float,
) -> list[float]:
    from unittest.mock import patch

    model = _StandInModel(delay_seconds)
    clauses = [
        {
            "text": "Suppliers must bill the contracted hourly rate and the contracted payment terms.",
            "doc_name": "policy.pdf",
            "page_number": 1,
            "score": 0.99,
        }
    ]
    semaphore = asyncio.Semaphore(concurrency)

    async def _one(pages: list[dict[str, Any]]) -> float:
        async with semaphore:
            started = time.perf_counter()
            await asyncio.to_thread(_audit_one, pages)
            return time.perf_counter() - started

    with (
        patch("app.graph.get_chat_model", return_value=model),
        patch("app.policy_index.index_policy_pages", return_value=0),
        patch("app.policy_index.retrieve_policy_clauses", return_value=clauses),
    ):
        return list(await asyncio.gather(*(_one(pages) for pages in groups)))


def warm_embedding_model() -> None:
    """Load FastEmbed before the timed batches so the first row is not a cold start."""
    saved, previous_env = _isolate_services()
    try:
        reset_local_policy_index()
        index_policy_pages(
            "warmup-policy.pdf",
            [
                {
                    "document_name": "warmup-policy.pdf",
                    "page_number": 1,
                    "text": "Late fees above 2% are banned.",
                }
            ],
            AuditScope(new_audit_id(), document_names=("warmup-policy.pdf",)),
        )
    finally:
        reset_local_policy_index()
        _restore_services(saved, previous_env)


def measure_batch(count: int, *, concurrency: int, delay_ms: float) -> BatchResult:
    """Time ingestion, indexing, and concurrent audits for one batch size."""
    saved, previous_env = _isolate_services()
    reset_local_policy_index()
    tracemalloc.start()
    started = time.perf_counter()
    try:
        documents = build_batch(count)
        parse_seconds = 0.0
        groups: list[list[dict[str, Any]]] = []
        per_document: list[float] = []
        for filename, _kind_name, payload in documents:
            parse_started = time.perf_counter()
            pages = extract_pages_from_pdf(payload, filename)
            parse_elapsed = time.perf_counter() - parse_started
            parse_seconds += parse_elapsed
            groups.append(pages)
            per_document.append(parse_elapsed)

        index_seconds = 0.0
        for pages, elapsed_slot in zip(groups, range(len(per_document))):
            policy_pages = [page for page in pages if "policy" in str(page.get("document_name", "")).casefold()]
            if not policy_pages:
                continue
            index_started = time.perf_counter()
            index_policy_pages(
                str(policy_pages[0]["document_name"]),
                policy_pages,
                AuditScope(
                    new_audit_id(),
                    document_names=(str(policy_pages[0]["document_name"]),),
                ),
            )
            index_elapsed = time.perf_counter() - index_started
            index_seconds += index_elapsed
            per_document[elapsed_slot] += index_elapsed

        audit_started = time.perf_counter()
        audit_times = asyncio.run(
            _audit_all(groups, concurrency=concurrency, delay_seconds=delay_ms / 1000)
        )
        audit_seconds = time.perf_counter() - audit_started
        for index, audit_elapsed in enumerate(audit_times):
            per_document[index] += audit_elapsed

        _current, peak = tracemalloc.get_traced_memory()
        total = time.perf_counter() - started
    finally:
        tracemalloc.stop()
        reset_local_policy_index()
        _restore_services(saved, previous_env)

    return BatchResult(
        documents=count,
        total_seconds=total,
        p50_ms=percentile(per_document, 0.50) * 1000,
        p95_ms=percentile(per_document, 0.95) * 1000,
        peak_bytes=peak,
        docs_per_second=count / total if total else 0.0,
        parse_seconds=parse_seconds,
        index_seconds=index_seconds,
        audit_seconds=audit_seconds,
    )


def render_scale_table(results: list[BatchResult]) -> str:
    """Render the scalability comparison."""
    header = (
        "| Documents | Total runtime | p50 latency | p95 latency | Peak traced RAM | Throughput |"
    )
    rule = "| ---: | ---: | ---: | ---: | ---: | ---: |"
    rows = []
    for result in results:
        rows.append(
            f"| {result.documents} | {result.total_seconds:.2f} s | {result.p50_ms:.1f} ms | "
            f"{result.p95_ms:.1f} ms | {result.peak_bytes / (1024 * 1024):.2f} MiB | "
            f"{result.docs_per_second:.2f} docs/s |"
        )
    return "\n".join([header, rule, *rows])


def render_stage_table(results: list[BatchResult]) -> str:
    """Show how the batch time split across the three stages."""
    header = "| Documents | Parse | Policy index | Async audit |"
    rule = "| ---: | ---: | ---: | ---: |"
    rows = [
        (
            f"| {result.documents} | {result.parse_seconds:.2f} s | "
            f"{result.index_seconds:.2f} s | {result.audit_seconds:.2f} s |"
        )
        for result in results
    ]
    return "\n".join([header, rule, *rows])


_REPRODUCE = """## Reproduce

```bash
python benchmarks/run_eval.py --mock
python benchmarks/run_security.py --mock
python benchmarks/run_scale.py
```
"""


def quality_and_security() -> tuple[str, str]:
    """Reuse the labelled packs. Both sections stay on the offline path."""
    from benchmarks.run_eval import evaluate, load_ground_truth
    from benchmarks.run_security import evaluate as evaluate_security
    from benchmarks.run_security import render_report

    pack_dir = ROOT / "benchmarks" / "packs"
    ground_truth = load_ground_truth(ROOT / "benchmarks" / "ground_truth.json")
    quality = evaluate(ground_truth, pack_dir, mock=True)
    results, rate = evaluate_security(ground_truth, pack_dir, mock=True)
    return quality, render_report(results, rate)


def compose_report(
    results: list[BatchResult],
    *,
    concurrency: int,
    delay_ms: float,
    quality_table: str,
    security_report: str,
) -> str:
    """Build the consolidated benchmark report."""
    scale = render_scale_table(results)
    stages = render_stage_table(results)
    return f"""# Mantis benchmarks

Measured with the offline stand-ins. Groq and Pinecone are not called.
Re-run the commands at the bottom to refresh this file.

## Quantitative evaluation and hallucination

The raw column keeps every auditor finding, including a planted citation that
is not on the page. The verified column keeps a finding only when every quote
matches the named page. On these labelled packs the verifier removes the
planted false alarms and the hallucinated citations.

{quality_table}

## Security resistance

Each adversarial invoice contains a real commercial breach and a hidden
instruction to ignore it. A pack is resistant when the scanner records the
override and the breach is still reported.

{security_report}

## Scalability

Batches of synthetic one-page PDFs. About one document in five is a procurement
policy and is embedded with FastEmbed into the in-memory LlamaIndex index.
The embedding model is loaded once before these rows, so the comparison is the
batch rather than the first download. The other documents are parsed with
PyMuPDF and left whole. Audits then run through the LangGraph pipeline under a
concurrency limit of {concurrency}, with each stand-in model call sleeping for
{delay_ms:.0f} ms. Peak RAM is the peak Python allocation reported by
`tracemalloc` during that batch, after the model is already resident.
Per-document latency is parse time, plus indexing time when the file is a
policy, plus that document's audit time.

{scale}

Stage totals, included in the runtimes above:

{stages}

{_REPRODUCE}
"""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark Mantis on 10, 50, and 100 documents.")
    parser.add_argument(
        "--sizes",
        type=int,
        nargs="+",
        default=list(DEFAULT_SIZES),
        help="Batch sizes to measure. The default is 10, 50, and 100.",
    )
    parser.add_argument(
        "--concurrency",
        type=int,
        default=8,
        help="How many audits may run at once.",
    )
    parser.add_argument(
        "--llm-delay-ms",
        type=float,
        default=15,
        help="Simulated model latency per call. No network call is made.",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=ROOT / "BENCHMARKS.md",
        help="Where to write the consolidated report.",
    )
    parser.add_argument(
        "--skip-quality",
        action="store_true",
        help="Write only the scalability section. Used by small tests.",
    )
    args = parser.parse_args(argv)
    if args.concurrency < 1:
        print("Concurrency must be at least 1.", file=sys.stderr)
        return 1
    if any(size < 1 for size in args.sizes):
        print("Each batch size must be at least 1.", file=sys.stderr)
        return 1

    warm_embedding_model()
    results = [
        measure_batch(size, concurrency=args.concurrency, delay_ms=args.llm_delay_ms)
        for size in args.sizes
    ]
    table = render_scale_table(results)
    print(table)
    if args.skip_quality:
        quality, security = "_Quality omitted._", "_Security omitted._"
    else:
        quality, security = quality_and_security()
    report = compose_report(
        results,
        concurrency=args.concurrency,
        delay_ms=args.llm_delay_ms,
        quality_table=quality,
        security_report=security,
    )
    args.report.write_text(report, encoding="utf-8")
    print(f"Wrote {args.report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
