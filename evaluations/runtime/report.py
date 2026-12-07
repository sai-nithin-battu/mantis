"""Write the development report. Every figure is provisional."""

from __future__ import annotations

import hashlib
import json
import platform
import subprocess
import sys
from pathlib import Path
from typing import Any

from evaluations.runtime.offline_run import run_mocked_integration, run_offline_development
from evaluations.scoring.loader import load_split

DEFINITIONS = {
    "precision": "TP / (TP + FP). Unavailable when the denominator is 0.",
    "recall": "TP / (TP + FN). Unavailable when the denominator is 0.",
    "f1": "2TP / (2TP + FP + FN). Zero when the denominator is positive and TP is 0. Unavailable when the denominator is 0.",
    "genuine_evidence_acceptance": "Accepted matches of genuine, evidence-supported findings / those findings.",
    "closed_rule_acceptance": "Accepted findings the current closed rule supports / every such finding, including misses.",
    "closed_rule_coverage": "Genuine findings the current closed rule supports / genuine findings.",
    "false_acceptance_among_accepted_predictions": "Accepted predictions that are not genuine evidence-supported matches / accepted predictions.",
    "false_acceptance_among_invalid_opportunities": "Accepted invalid predictions / invalid predictions presented to the verifier. A missing prediction is not an opportunity.",
    "false_rejection": "Genuine evidence-supported findings that were not accepted / those findings.",
    "abstention_on_supported_findings": "Supported findings the system declined / supported findings it made a decision on.",
    "abstention_on_unsupported_findings": "Unsupported findings or extra predictions the system declined / those presented items.",
}


def _git(repo: Path) -> dict[str, str]:
    def run(*args: str) -> str:
        completed = subprocess.run(["git", *args], cwd=repo, check=False, capture_output=True, text=True)
        return completed.stdout.strip()

    return {
        "commit": run("rev-parse", "HEAD"),
        "status": run("status", "--short"),
        "branch": run("rev-parse", "--abbrev-ref", "HEAD"),
    }


def write_reports(repo: Path, output_dir: Path, work_dir: Path) -> dict[str, Any]:
    """Run the development evaluation and write JSON and Markdown."""
    dataset = repo / "evaluations" / "datasets" / "v2-eval-0"
    loaded = load_split(dataset, "dev")
    offline = run_offline_development(work_dir / "offline", dataset_root=dataset)
    mocked = run_mocked_integration(work_dir / "mocked")
    checksum_file = dataset / "CHECKSUMS.sha256"
    report = {
        "provisional": True,
        "reason": "Labels are AI-generated and pending human review. This is not a human-validated evaluation and it is not an LLM accuracy score.",
        "git": _git(repo),
        "dataset_version": "v2-eval-0",
        "dataset_checksum_sha256": hashlib.sha256(checksum_file.read_bytes()).hexdigest(),
        "label_review_status": "pending_human_review",
        "human_validated": False,
        "evaluation_mode": "offline_end_to_end_plus_deterministic_components_plus_mocked_integration",
        "retrieval_configuration": offline["retrieval_configuration"],
        "python": sys.version.split()[0],
        "hardware": {
            "platform": platform.platform(),
            "machine": platform.machine(),
            "processor": platform.processor(),
            "cpu_count": os_cpu(),
        },
        "case_count": loaded["case_count"],
        "finding_count": loaded["finding_count"],
        "metric_definitions": DEFINITIONS,
        "offline": _public_offline(offline),
        "mocked_integration": mocked,
        "historical_comparison": "Not made. BENCHMARKS.md uses a different dataset and different metric definitions.",
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "v2-eval-0-dev.json"
    md_path = output_dir / "v2-eval-0-dev.md"
    json_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    md_path.write_text(_markdown(report), encoding="utf-8")
    return report


def os_cpu() -> int | None:
    import os
    return os.cpu_count()


def _public_offline(offline: dict[str, Any]) -> dict[str, Any]:
    metrics = offline["metrics"]
    failures = []
    for trace in offline["traces"]:
        if trace.get("http_status", 500) >= 400 and trace["case_id"].endswith(("malformed", "oversized")):
            continue
        if trace.get("http_status", 500) >= 400:
            failures.append(trace)
    calculator_misses = [row for row in offline["deterministic_calculator_rows"] if not row["amount_matches_label"]]
    return {
        "mode": offline["mode"],
        "model_role": offline["model_role"],
        "describes_llm_accuracy": False,
        "elapsed_ms": offline["elapsed_ms"],
        "external_calls": offline["external_calls"],
        "database": offline["database"],
        "classification": metrics["classification"],
        "retrieval": metrics["retrieval"],
        "citations": metrics["citations"],
        "financial": metrics["financial"],
        "duplicate_financial_impact": metrics["duplicate_financial_impact"],
        "security": metrics["security"],
        "operations": metrics["operations"],
        "deterministic_calculator_misses": calculator_misses,
        "deterministic_calculator_count": len(offline["deterministic_calculator_rows"]),
        "unexpected_http_failures": failures,
        "traces": offline["traces"],
    }


def _line(metric: dict[str, Any] | None) -> str:
    if not isinstance(metric, dict) or "numerator" not in metric:
        return "unavailable"
    value = "unavailable" if metric.get("value") is None else f"{metric['value']:.4f}"
    return f"{metric['numerator']} / {metric['denominator']} = {value}"


def _markdown(report: dict[str, Any]) -> str:
    offline = report["offline"]
    classification = offline["classification"]
    lines = [
        "# Development evaluation v2-eval-0",
        "",
        "Provisional. The labels are unsigned. This report is not a human-validated evaluation and it is not an LLM accuracy score. The reviewer was the rules-based stand-in used when `GROQ_API_KEY` is unset.",
        "",
        f"Git commit `{report['git']['commit']}` on `{report['git']['branch']}`.",
        "",
        "Working tree at report time:",
        "",
        "```",
        report["git"]["status"] or "(clean)",
        "```",
        "",
        f"Dataset `{report['dataset_version']}`, checksum file SHA-256 `{report['dataset_checksum_sha256']}`.",
        f"Label review status: `{report['label_review_status']}`.",
        f"Python {report['python']} on {report['hardware']['platform']} ({report['hardware']['cpu_count']} CPUs).",
        f"Retrieval configuration: {report['retrieval_configuration']}.",
        f"Cases {report['case_count']}. Findings {report['finding_count']}. These counts are different.",
        f"Measured offline elapsed time: {offline['elapsed_ms']} ms. Stored pipeline latency is in the operations block.",
        "",
        "## Metric definitions",
        "",
    ]
    for name, text in report["metric_definitions"].items():
        lines.append(f"- {name}: {text}")
    lines.extend([
        "",
        "## Classification",
        "",
        f"- Precision: {_line(classification['precision'])}",
        f"- Recall: {_line(classification['recall'])}",
        f"- F1: {classification['f1'].get('numerator')} / {classification['f1'].get('denominator')} = {classification['f1'].get('value') if classification['f1'].get('value') is not None else 'unavailable'}",
        f"- Genuine evidence acceptance: {_line(classification['genuine_evidence_acceptance'])}",
        f"- Closed-rule acceptance: {_line(classification['closed_rule_acceptance'])}",
        f"- Closed-rule coverage: {_line(classification['closed_rule_coverage'])}",
        f"- False acceptance among accepted predictions: {_line(classification['false_acceptance_among_accepted_predictions'])}",
        f"- False acceptance among invalid opportunities: {_line(classification['false_acceptance_among_invalid_opportunities'])}",
        f"- False rejection: {_line(classification['false_rejection'])}",
        f"- Abstention on supported findings: {_line(classification['abstention_on_supported_findings'])}",
        f"- Abstention on unsupported findings: {_line(classification['abstention_on_unsupported_findings'])}",
        "",
        "## Retrieval, money, and security",
        "",
        "Retrieval metrics below are computed from predictions' retrieval lists. The offline reviewer does not return retrieved clause ids on the audit response, so those lists are empty unless a later probe fills them. Empty eligible queries leave the rates unavailable.",
        "",
        f"- Financial arithmetic: {_line(offline['financial']['arithmetic_correctness'])}",
        f"- Financial coverage: {_line(offline['financial']['coverage'])}",
        f"- Mean absolute error: {offline['financial']['absolute_error']}",
        f"- Calculator rows compared with labels: {offline['deterministic_calculator_count']}. Misses: {len(offline['deterministic_calculator_misses'])}.",
        f"- Security outcome counts: {offline['security']['counts']}. This is not a live model result.",
        f"- Operations: {offline['operations']}",
        "",
        "## Mocked integration",
        "",
        offline_mock(report["mocked_integration"]),
        "",
        "## Limitations",
        "",
        "- Labels are unsigned, so none of these rates is a release threshold.",
        "- The held-out split was not executed.",
        "- No Groq or Pinecone call was made.",
        "- Historical figures in BENCHMARKS.md are not compared with these figures.",
        "- Policy indexing uses the document role. A filename can still mark a procurement policy. The cross-audit sample names are not policy names, and their text is not classified as policy, so that case does not retrieve.",
        "- dev-21-two-invoices states an amount of 400.00 and components of 200.00 + 200.00, while its fields and formula note imply (140.00 - 100.00) * 5 + (190.00 - 100.00) * 5 = 650.00. The calculator follows the fields. This is an unsigned label inconsistency, not a release failure.",
        "",
    ])
    return "\n".join(lines)


def offline_mock(mocked: dict[str, Any]) -> str:
    return (
        f"{mocked['description']} HTTP {mocked['http_status']}. "
        f"Finding states: {mocked['finding_states']}. "
        f"Fixture summary: {mocked['fixture_summary']}"
    )
