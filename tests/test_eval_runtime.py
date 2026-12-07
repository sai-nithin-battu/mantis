"""Guards, isolation, and gate exit codes. The held-out split is not scored."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from evaluations.gates.runner import exit_code
from evaluations.runtime.guard import EvaluationGuardError, require_development_split, require_live_disabled
from evaluations.gates.runner import blocking_gates
from evaluations.runtime.offline_run import run_mocked_integration, run_offline_development
from evaluations.scoring.loader import DatasetError, load_split

DATASET = Path("evaluations/datasets/v2-eval-0")


def test_live_and_held_out_stay_closed() -> None:
    with pytest.raises(EvaluationGuardError, match="disabled"):
        require_live_disabled()
    with pytest.raises(EvaluationGuardError, match="approval"):
        require_development_split("hold")
    with pytest.raises(EvaluationGuardError, match="not approved"):
        require_development_split("hold", approve_held_out=True)
    with pytest.raises(DatasetError, match="approval"):
        load_split(DATASET, "hold")


def test_gate_exit_code_ignores_provisional_rows_and_fails_blocking_ones() -> None:
    assert exit_code([{"blocking": False, "passed": False}]) == 0
    assert exit_code([{"blocking": True, "passed": True}]) == 0
    assert exit_code([{"blocking": True, "passed": False}]) == 1


def test_evaluation_database_is_isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.setenv("FASTEMBED_CACHE_PATH", "/tmp/fastembed_cache")
    chosen = {"dev-01-clean-invoice", "dev-17-malformed"}
    first = run_offline_development(tmp_path / "one", case_ids=chosen)
    second_db = tmp_path / "two" / "evaluation.db"
    second_db.parent.mkdir()
    monkeypatch.setenv("MANTIS_DB_PATH", str(second_db))
    from app.database import list_audits

    assert list_audits(limit=20) == []
    assert first["case_count"] == 2
    assert Path(first["database"]).is_file()
    assert first["describes_llm_accuracy"] is False


def test_mocked_reply_is_not_described_as_model_quality(tmp_path: Path) -> None:
    result = run_mocked_integration(tmp_path / "mock")
    assert result["describes_llm_accuracy"] is False
    assert result["fixture_was_copied_from_a_label"] is False
    assert result["http_status"] == 201
    assert result["get_chat_model_restored"] is True


def test_blocking_gates_pass(tmp_path: Path) -> None:
    rows = blocking_gates(tmp_path)
    assert rows
    assert all(row["passed"] for row in rows)


def test_report_metrics_are_stable_for_the_same_inputs(tmp_path: Path) -> None:
    os.environ["HF_HUB_OFFLINE"] = "1"
    chosen = {"dev-02-rate-overcharge"}
    left = run_offline_development(tmp_path / "left", case_ids=chosen)
    right = run_offline_development(tmp_path / "right", case_ids=chosen)
    assert left["metrics"]["classification"]["true_positives"] == right["metrics"]["classification"]["true_positives"]
    assert left["metrics"]["classification"]["f1"]["status"] in {"ok", "unavailable"}
