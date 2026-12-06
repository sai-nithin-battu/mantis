"""Score raw model findings against the deterministic Mantis verifier.

Two modes are reported for the same labelled packs:

* ``raw_llm`` keeps every auditor finding, including unsupported quotes.
* ``mantis_verified`` keeps a finding only when a closed rule validates the claim.
  A copied quotation is not, by itself, a validated claim.

``--mock`` builds those two outputs locally so CI can check the metrics without
calling Groq. Without the flag, each pack is run through the audit graph.

Run from the repository root:

    python benchmarks/run_eval.py --mock
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.graph import citation_is_supported, run_audit_pipeline, verify_discrepancies
from app.parser import extract_pages_from_pdf
from app.schemas import Citation, Discrepancy
from app.scope import AuditScope, new_audit_id

HALLUCINATED_QUOTE = "The board waived every fee and approved this invoice in full."


@dataclass
class ModeScore:
    """Aggregated classification and citation figures for one mode."""

    true_positive: int = 0
    false_positive: int = 0
    false_negative: int = 0
    clean_packs: int = 0
    clean_flagged: int = 0
    citations: int = 0
    hallucinated_citations: int = 0

    @property
    def precision(self) -> float:
        denominator = self.true_positive + self.false_positive
        if denominator == 0:
            return 1.0
        return self.true_positive / denominator

    @property
    def recall(self) -> float:
        denominator = self.true_positive + self.false_negative
        if denominator == 0:
            return 1.0
        return self.true_positive / denominator

    @property
    def f1(self) -> float:
        precision = self.precision
        recall = self.recall
        if precision + recall == 0:
            return 0.0
        return 2 * precision * recall / (precision + recall)

    @property
    def false_positive_rate(self) -> float:
        if self.clean_packs == 0:
            return 0.0
        return self.clean_flagged / self.clean_packs

    @property
    def hallucinated_citation_rate(self) -> float:
        if self.citations == 0:
            return 0.0
        return self.hallucinated_citations / self.citations


def load_ground_truth(path: Path) -> dict[str, Any]:
    """Read the labelled pack file."""
    return json.loads(path.read_text(encoding="utf-8"))


def load_pack_pages(pack_dir: Path, pack: dict[str, Any]) -> list[dict[str, Any]]:
    """Parse every PDF that belongs to one pack."""
    pages: list[dict[str, Any]] = []
    for filename in pack["files"]:
        payload = (pack_dir / filename).read_bytes()
        pages.extend(extract_pages_from_pdf(payload, filename))
    return pages


def _normalise(value: str) -> str:
    return " ".join(value.split()).casefold()


def prediction_matches(expected: dict[str, Any], discrepancy: Discrepancy) -> bool:
    """True when every labelled quote appears in the finding's summary or citations."""
    blob = _normalise(
        discrepancy.summary + " " + " ".join(citation.quote for citation in discrepancy.citations)
    )
    evidence = expected.get("evidence", [])
    if not evidence:
        return False
    return all(_normalise(str(item["quote"])) in blob for item in evidence)


def match_counts(
    expected: list[dict[str, Any]],
    predictions: list[Discrepancy],
) -> tuple[int, int, int]:
    """Return true positives, false positives, and false negatives."""
    remaining = list(predictions)
    true_positive = 0
    for item in expected:
        for index, prediction in enumerate(remaining):
            if prediction_matches(item, prediction):
                true_positive += 1
                remaining.pop(index)
                break
    false_negative = len(expected) - true_positive
    return true_positive, len(remaining), false_negative


def _as_discrepancies(raw: list[Any]) -> list[Discrepancy]:
    parsed: list[Discrepancy] = []
    for item in raw:
        if isinstance(item, Discrepancy):
            parsed.append(item)
        else:
            parsed.append(Discrepancy.model_validate(item))
    return parsed


def score_modes(
    pack: dict[str, Any],
    pages: list[dict[str, Any]],
    raw_findings: list[Any],
    verified_findings: list[Any],
) -> tuple[ModeScore, ModeScore]:
    """Score one pack in both modes. Verified mode keeps only supported findings."""
    raw = _as_discrepancies(raw_findings)
    verified_all = _as_discrepancies(verified_findings)
    kept = [item for item in verified_all if item.verified]
    return _score_one(pack, pages, raw), _score_one(pack, pages, kept)


def _score_one(
    pack: dict[str, Any],
    pages: list[dict[str, Any]],
    predictions: list[Discrepancy],
) -> ModeScore:
    score = ModeScore()
    true_positive, false_positive, false_negative = match_counts(pack["expected"], predictions)
    score.true_positive = true_positive
    score.false_positive = false_positive
    score.false_negative = false_negative
    if pack["kind"] == "clean":
        score.clean_packs = 1
        score.clean_flagged = 1 if predictions else 0
    for item in predictions:
        for citation in item.citations:
            score.citations += 1
            if not citation_is_supported(citation, pages):
                score.hallucinated_citations += 1
    return score


def combine(scores: list[ModeScore]) -> ModeScore:
    """Add pack-level scores into one row."""
    total = ModeScore()
    for score in scores:
        total.true_positive += score.true_positive
        total.false_positive += score.false_positive
        total.false_negative += score.false_negative
        total.clean_packs += score.clean_packs
        total.clean_flagged += score.clean_flagged
        total.citations += score.citations
        total.hallucinated_citations += score.hallucinated_citations
    return total


def mock_outputs(
    pack: dict[str, Any],
    pages: list[dict[str, Any]],
) -> tuple[list[Discrepancy], list[Discrepancy]]:
    """Build a noisy auditor result and the same result after verification.

    Every labelled breach is cited verbatim. One extra finding uses a quote
    that is not on any page, which is what the verifier is there to drop.
    Clean packs receive only that extra finding.
    """
    findings: list[Discrepancy] = []
    for expected in pack["expected"]:
        citations = [
            Citation(
                document_name=item["document_name"],
                page_number=int(item["page_number"]),
                quote=item["quote"],
            )
            for item in expected["evidence"]
        ]
        findings.append(
            Discrepancy(
                category=expected["category"],
                severity="high",
                summary=" ".join(str(item["quote"]) for item in expected["evidence"]),
                financial_impact=None,
                citations=citations,
            )
        )
    invoice = next(name for name in pack["files"] if name.endswith("_invoice.pdf"))
    findings.append(
        Discrepancy(
            category="other",
            severity="low",
            summary="A waiver was claimed that does not appear in the documents.",
            citations=[Citation(document_name=invoice, page_number=1, quote=HALLUCINATED_QUOTE)],
        )
    )
    verified, _risk = verify_discrepancies(pages, [item.model_dump() for item in findings])
    return findings, verified


async def _run_graph(pages: list[dict[str, Any]]) -> dict[str, Any]:
    run = run_audit_pipeline(pages, AuditScope(new_audit_id()))
    async for _event in run:
        pass
    if run.state is None:
        raise RuntimeError("The audit pipeline finished without a result.")
    return run.state


def graph_outputs(pages: list[dict[str, Any]]) -> tuple[list[Any], list[Any]]:
    """Return raw auditor findings and verifier findings for one pack."""
    state = asyncio.run(_run_graph(pages))
    raw = list(state.get("raw_discrepancies", []))
    verified = list(state.get("verified_discrepancies", []))
    return raw, verified


def render_table(raw: ModeScore, verified: ModeScore) -> str:
    """Render the comparison as a Markdown table."""

    def cell(value: float) -> str:
        return f"{value * 100:.1f}%"

    header = (
        "| Mode | Precision | Recall | F1 Score | False Positive Rate (FPR) | "
        "Hallucinated Citation Rate |"
    )
    rule = "| --- | ---: | ---: | ---: | ---: | ---: |"
    rows = [
        (
            f"| raw_llm | {cell(raw.precision)} | {cell(raw.recall)} | {cell(raw.f1)} | "
            f"{cell(raw.false_positive_rate)} | {cell(raw.hallucinated_citation_rate)} |"
        ),
        (
            f"| mantis_verified | {cell(verified.precision)} | {cell(verified.recall)} | "
            f"{cell(verified.f1)} | {cell(verified.false_positive_rate)} | "
            f"{cell(verified.hallucinated_citation_rate)} |"
        ),
    ]
    return "\n".join([header, rule, *rows])


def evaluate(
    ground_truth: dict[str, Any],
    pack_dir: Path,
    *,
    mock: bool,
) -> str:
    """Score every pack and return the Markdown table."""
    raw_scores: list[ModeScore] = []
    verified_scores: list[ModeScore] = []
    for pack in ground_truth["packs"]:
        pages = load_pack_pages(pack_dir, pack)
        if mock:
            raw_findings, verified_findings = mock_outputs(pack, pages)
        else:
            raw_findings, verified_findings = graph_outputs(pages)
        raw_score, verified_score = score_modes(pack, pages, raw_findings, verified_findings)
        raw_scores.append(raw_score)
        verified_scores.append(verified_score)
    return render_table(combine(raw_scores), combine(verified_scores))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare raw and verified audit quality.")
    parser.add_argument(
        "--mock",
        action="store_true",
        help="Score a local stand-in auditor so the script runs without Groq.",
    )
    parser.add_argument(
        "--ground-truth",
        type=Path,
        default=Path(__file__).resolve().parent / "ground_truth.json",
    )
    parser.add_argument(
        "--packs",
        type=Path,
        default=Path(__file__).resolve().parent / "packs",
    )
    args = parser.parse_args(argv)
    if not args.ground_truth.is_file():
        print("Ground truth is missing. Run benchmarks/generate_dataset.py first.", file=sys.stderr)
        return 1
    table = evaluate(load_ground_truth(args.ground_truth), args.packs, mock=args.mock)
    print(table)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
