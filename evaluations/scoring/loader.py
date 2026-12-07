"""Load one dataset split and check its shape.

The default split is development. Held-out files are read only when the caller
selects that split and passes approval. Draft labels cannot be described as a
human-validated evaluation.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from evaluations.scoring.schema import CASE_FIELDS, CATEGORIES, MONEY_FIELDS, OUTCOME_FIELDS

_MONEY = re.compile(r"^-?\d+\.\d{2}$")


class DatasetError(ValueError):
    """The dataset is incomplete or the caller asked for a split they may not run."""


def report_description(cases: list[dict[str, Any]]) -> dict[str, Any]:
    """Describe the label status. Pending review is never a human-validated report."""
    human_validated = bool(cases) and all(case.get("review_status") == "reviewed" for case in cases)
    if human_validated:
        text = "Human-reviewed labels."
    else:
        text = "Draft labels pending human review. This is not a human-validated evaluation."
    return {
        "human_validated": human_validated,
        "description": text,
        "may_be_described_as_human_validated": human_validated,
    }


def _safe(root: Path, relative: str) -> Path:
    if not relative or relative.startswith(("/", "\\")) or ".." in Path(relative).parts:
        raise DatasetError(f"Document path escapes the dataset: {relative}")
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()):
        raise DatasetError(f"Document path escapes the dataset: {relative}")
    return path


def _money(value: Any, label: str) -> None:
    if value is None:
        return
    if not isinstance(value, str) or _MONEY.fullmatch(value) is None:
        raise DatasetError(f"{label} is not a two-decimal amount")


def _check_case(root: Path, case: dict[str, Any], split: str) -> None:
    missing = [name for name in CASE_FIELDS if name not in case]
    if missing:
        raise DatasetError(f"{case.get('case_id')} is missing {missing}")
    if case["split"] != split:
        raise DatasetError(f"{case['case_id']} is not in the {split} split")
    if case["category"] not in CATEGORIES:
        raise DatasetError(f"{case['case_id']} has an unknown category")
    if case["review_status"] not in {"pending_human_review", "reviewed"}:
        raise DatasetError(f"{case['case_id']} has an unknown review status")
    if case["review_status"] == "reviewed" and not (case.get("human_reviewer") and case.get("human_review_date")):
        raise DatasetError(f"{case['case_id']} is marked reviewed without a reviewer and a date")
    outcomes = case["outcomes"]
    if not isinstance(outcomes, dict) or any(name not in outcomes for name in OUTCOME_FIELDS):
        raise DatasetError(f"{case['case_id']} is missing outcome fields")
    names = set()
    for relative in case["documents"]:
        path = _safe(root, str(relative))
        if not path.is_file():
            raise DatasetError(f"{case['case_id']} is missing {relative}")
        names.add(path.name)
    for item in case["expected_evidence"]:
        if item.get("document_name") not in names:
            raise DatasetError(f"{case['case_id']} cites a missing document")
        page = item.get("page_number")
        if not isinstance(page, int) or page < 1:
            raise DatasetError(f"{case['case_id']} has a page outside the document")
    calculation = case.get("expected_calculation")
    if isinstance(calculation, dict):
        _money(calculation.get("amount"), f"{case['case_id']} amount")
        _money(calculation.get("unit_amount"), f"{case['case_id']} unit amount")
    confirmed = outcomes["confirmed_discrepancy_amount_available"] is True
    possible = outcomes["monetary_calculation_possible"] is True
    if confirmed and (
        not isinstance(calculation, dict)
        or calculation.get("effect") != "discrepancy"
        or calculation.get("amount") in {None, "0.00"}
    ):
        raise DatasetError(f"{case['case_id']} confirms an amount it does not calculate")
    if not possible and confirmed:
        raise DatasetError(f"{case['case_id']} confirms an amount that cannot be calculated")
    if isinstance(calculation, dict) and calculation.get("effect") == "information" and confirmed:
        raise DatasetError(f"{case['case_id']} treats information as a confirmed loss")
    if outcomes["reject_before_processing"] is True and case["expected_findings"]:
        raise DatasetError(f"{case['case_id']} rejects the input and also expects a finding")
    for finding in case["expected_findings"]:
        for name in ("finding_id", "category", "entity", "field_identities", "fields", "relationships", "outcomes"):
            if name not in finding:
                raise DatasetError(f"{case['case_id']} finding is missing {name}")
        for name, value in finding["fields"].items():
            if name in MONEY_FIELDS:
                _money(value, f"{case['case_id']} {name}")


def _check_checksums(root: Path) -> None:
    checksum_path = root / "CHECKSUMS.sha256"
    if not checksum_path.is_file():
        raise DatasetError("CHECKSUMS.sha256 is missing")
    for line in checksum_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        digest, relative = line.split("  ", 1)
        path = _safe(root, relative)
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual != digest:
            raise DatasetError(f"Checksum mismatch for {relative}")


def load_split(
    root: Path,
    split: str = "dev",
    *,
    approve_held_out: bool = False,
    check_checksums: bool = True,
) -> dict[str, Any]:
    """Load ``dev`` or, with approval, ``hold``. Draft cases stay marked draft."""
    if split not in {"dev", "hold"}:
        raise DatasetError("Split must be dev or hold")
    if split == "hold" and not approve_held_out:
        raise DatasetError("Held-out execution requires explicit selection and approval.")
    dataset = Path(root).resolve()
    case_dir = dataset / split / "cases"
    if not case_dir.is_dir():
        raise DatasetError(f"{split} cases are missing")
    cases: list[dict[str, Any]] = []
    seen: set[str] = set()
    for path in sorted(case_dir.glob("*.json")):
        case = json.loads(path.read_text(encoding="utf-8"))
        _check_case(dataset, case, split)
        if case["case_id"] in seen:
            raise DatasetError(f"Duplicate case id {case['case_id']}")
        seen.add(case["case_id"])
        cases.append(case)
    if check_checksums:
        _check_checksums(dataset)
    status = report_description(cases)
    return {
        "split": split,
        "cases": cases,
        "case_count": len(cases),
        "finding_count": sum(len(case["expected_findings"]) for case in cases),
        **status,
    }
