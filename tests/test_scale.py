"""Scalability helpers, structured logs, and the Terraform layout."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from app.logging_config import JsonFormatter
from benchmarks.run_scale import main, percentile


def test_percentile_interpolates_the_upper_tail() -> None:
    values = [10.0, 20.0, 30.0, 40.0]
    assert percentile(values, 0.50) == 25.0
    assert percentile(values, 0.95) > percentile(values, 0.50)


def test_json_formatter_emits_one_object() -> None:
    record = logging.LogRecord(
        name="mantis",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Audit stored",
        args=(),
        exc_info=None,
    )
    payload = json.loads(JsonFormatter().format(record))
    assert payload["level"] == "INFO"
    assert payload["service"] == "mantis"
    assert payload["event"] == "Audit stored"
    assert payload["version"]
    assert payload["timestamp"].endswith("Z")


def test_small_batch_scale_report_stays_offline(tmp_path: Path) -> None:
    report = tmp_path / "BENCHMARKS.md"
    exit_code = main(
        [
            "--sizes",
            "4",
            "--concurrency",
            "2",
            "--llm-delay-ms",
            "0",
            "--skip-quality",
            "--report",
            str(report),
        ]
    )
    assert exit_code == 0
    text = report.read_text(encoding="utf-8")
    assert "| Documents | Total runtime | p50 latency | p95 latency | Peak traced RAM | Throughput |" in text
    assert "| 4 |" in text


def test_terraform_defines_the_production_resources() -> None:
    root = Path(__file__).resolve().parents[1] / "infra" / "terraform"
    main_tf = (root / "main.tf").read_text(encoding="utf-8")
    assert 'name              = "/ecs/mantis"' in main_tf
    assert "retention_in_days = 14" in main_tf
    assert "days = 7" in main_tf
    assert "aws_ecs_cluster" in main_tf
    assert "aws_ecs_service" in main_tf
    assert "aws_s3_bucket_server_side_encryption_configuration" in main_tf
    assert "s3:PutObject" in main_tf
    assert "logs:PutLogEvents" in main_tf
    assert (root / "variables.tf").is_file()
    assert (root / "outputs.tf").is_file()
    assert (root / "README.md").is_file()
