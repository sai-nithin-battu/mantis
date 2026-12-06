"""Offline checks for the labelled-pack evaluation script."""

from __future__ import annotations

from pathlib import Path

from benchmarks.generate_dataset import generate_dataset
from benchmarks.run_eval import evaluate, main


def test_mock_eval_prints_the_comparison_table(tmp_path: Path) -> None:
    pack_dir = tmp_path / "packs"
    ground_truth = tmp_path / "ground_truth.json"
    payload = generate_dataset(pack_dir, ground_truth)
    assert payload["counts"] == {"positive": 5, "clean": 3, "adversarial": 3}

    table = evaluate(payload, pack_dir, mock=True)
    assert "| Mode | Precision | Recall | F1 Score | False Positive Rate (FPR) | Hallucinated Citation Rate |" in table
    assert "raw_llm" in table
    assert "mantis_verified" in table

    raw_line = next(line for line in table.splitlines() if line.startswith("| raw_llm"))
    verified_line = next(line for line in table.splitlines() if line.startswith("| mantis_verified"))
    raw_cells = [cell.strip() for cell in raw_line.strip("|").split("|")]
    verified_cells = [cell.strip() for cell in verified_line.strip("|").split("|")]
    # Copied source quotes are not a validated claim, so verified mode keeps
    # none of them. The planted waiver is not kept either.
    assert raw_cells[4] == "100.0%"
    assert verified_cells[4] == "0.0%"
    assert raw_cells[5] != "0.0%"
    assert verified_cells[5] == "0.0%"
    assert verified_cells[3] == "0.0%"

    exit_code = main(["--mock", "--ground-truth", str(ground_truth), "--packs", str(pack_dir)])
    assert exit_code == 0
