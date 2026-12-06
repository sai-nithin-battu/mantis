"""Development-split runners.

Offline mode uses the application pipeline with API keys unset. Mocked mode
sends one scripted model reply that is not copied from a label. Live mode
raises before any network call.
"""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

from evaluations.runtime.adapt import prediction_from_discrepancies
from evaluations.runtime.components import financial_from_label, parse_case_documents, quote_checks
from evaluations.runtime.guard import require_development_split, require_live_disabled
from evaluations.scoring.aggregate import aggregate
from evaluations.scoring.loader import load_split

DATASET = Path(__file__).resolve().parents[1] / "datasets" / "v2-eval-0"


def _align_retrieval(case: dict[str, Any], body: dict[str, Any]) -> tuple[list[str], str]:
    """Map observed hits onto labelled clause ids by document and page.

    A missing observation stays unavailable. An empty observed list stays empty.
    The clause text is not copied into the score.
    """
    status = str(body.get("retrieval_status") or "unavailable")
    if status != "observed":
        return [], status
    observations = list(body.get("retrieval_observations") or [])
    relevant = list((case.get("retrieval") or {}).get("relevant_clauses") or [])
    aligned: list[str] = []
    for observation in observations:
        label_id = None
        for label in relevant:
            if (
                observation.get("document_name") == label.get("document_name")
                and observation.get("page_number") == label.get("page_number")
            ):
                label_id = str(label.get("clause_id"))
                break
        aligned.append(label_id or str(observation.get("clause_id")))
    return aligned, "observed"


def _prepare_environment(work_dir: Path) -> None:
    os.environ["MANTIS_DB_PATH"] = str(work_dir / "evaluation.db")
    os.environ["MANTIS_INDEX_REGISTRY"] = str(work_dir / "inflight.json")
    os.environ["MANTIS_EXPOSURE"] = "local"
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["FASTEMBED_CACHE_PATH"] = os.environ.get("FASTEMBED_CACHE_PATH", "/tmp/fastembed_cache")
    os.environ.pop("GROQ_API_KEY", None)
    os.environ.pop("PINECONE_API_KEY", None)
    os.environ.pop("MANTIS_API_TOKEN", None)


def run_offline_development(
    work_dir: Path,
    *,
    dataset_root: Path = DATASET,
    case_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Parse, review, persist, and score the development split. Held-out is refused."""
    require_development_split("dev")
    work_dir.mkdir(parents=True, exist_ok=True)
    _prepare_environment(work_dir)
    from fastapi.testclient import TestClient

    from app.main import app

    loaded = load_split(dataset_root, "dev")
    if case_ids is not None:
        loaded["cases"] = [case for case in loaded["cases"] if case["case_id"] in case_ids]
        loaded["case_count"] = len(loaded["cases"])
        loaded["finding_count"] = sum(len(case["expected_findings"]) for case in loaded["cases"])
    predictions: list[dict[str, Any]] = []
    traces: list[dict[str, Any]] = []
    component_rows: list[dict[str, Any]] = []
    started = time.perf_counter()
    with TestClient(app) as client:
        for case in loaded["cases"]:
            case_started = time.perf_counter()
            pages = parse_case_documents(dataset_root, case)
            component = financial_from_label(case)
            if component is not None:
                component_rows.append(component)
            upload: list[tuple[str, tuple[str, bytes, str]]] = []
            for relative in case["documents"]:
                path = dataset_root / relative
                upload.append(("files", (path.name, path.read_bytes(), "application/pdf")))
            response = client.post("/api/audit", files=upload)
            elapsed = int(round((time.perf_counter() - case_started) * 1000))
            expected_rejection = case.get("outcomes", {}).get("reject_before_processing") is True
            if response.status_code >= 400:
                predictions.append(prediction_from_discrepancies(
                    case["case_id"],
                    [],
                    pages,
                    rejected=True,
                    latency_ms=elapsed,
                    failed=response.status_code >= 500 or not expected_rejection,
                    expected_rejection=expected_rejection and response.status_code < 500,
                    retrieval_status="not_performed",
                ))
                traces.append({
                    "case_id": case["case_id"],
                    "http_status": response.status_code,
                    "detail": response.json().get("detail"),
                    "latency_ms": elapsed,
                })
                continue
            body = response.json()
            retrieval_ids, retrieval_status = _align_retrieval(case, body)
            predictions.append(prediction_from_discrepancies(
                case["case_id"],
                body.get("discrepancies") or [],
                pages,
                security_alerts=body.get("security_alerts") or [],
                latency_ms=body.get("latency_ms", elapsed),
                retrieval_status=retrieval_status,
                retrieval=retrieval_ids,
            ))
            traces.append({
                "case_id": case["case_id"],
                "http_status": response.status_code,
                "audit_id": body.get("audit_id"),
                "finding_count": len(body.get("discrepancies") or []),
                "confirmed_financial_total": body.get("confirmed_financial_total"),
                "security_alerts": body.get("security_alerts") or [],
                "latency_ms": body.get("latency_ms"),
                "quote_check": quote_checks(case, pages),
            })
    scored = aggregate(loaded["cases"], predictions)
    return {
        "mode": "offline_end_to_end",
        "model_role": "rules_based_reviewer_because_GROQ_API_KEY_is_unset",
        "describes_llm_accuracy": False,
        "label_status": loaded["description"],
        "human_validated": False,
        "case_count": loaded["case_count"],
        "finding_count": loaded["finding_count"],
        "elapsed_ms": int(round((time.perf_counter() - started) * 1000)),
        "retrieval_configuration": "fastembed_memory_per_audit_for_procurement_policy_role",
        "embedding_cache": os.environ.get("FASTEMBED_CACHE_PATH"),
        "external_calls": "none",
        "database": str(work_dir / "evaluation.db"),
        "metrics": scored,
        "deterministic_calculator_rows": component_rows,
        "traces": traces,
    }


def run_mocked_integration(work_dir: Path) -> dict[str, Any]:
    """Send one scripted reply through the pipeline. The reply is not a label."""
    require_development_split("dev")
    work_dir.mkdir(parents=True, exist_ok=True)
    _prepare_environment(work_dir)
    from langchain_core.messages import AIMessage

    from app.graph import DiscrepancyBatch
    from app.main import app
    from app.schemas import Citation, Discrepancy
    from fastapi.testclient import TestClient
    import app.graph as graph_module

    fixture = Discrepancy(
        category="pricing",
        severity="low",
        summary="An hourly rate of £1 is billed against a stated rate of £2.",
        citations=[Citation(document_name="invoice.pdf", page_number=1, quote="This sentence is not on the page.")],
    )

    class _Bound:
        def invoke(self, _messages: Any, **_kwargs: Any) -> DiscrepancyBatch:
            return DiscrepancyBatch(discrepancies=[fixture])

    class _Scripted:
        offline = False
        used_fallback = False
        active_model = "scripted-fixture"

        def invoke(self, _messages: Any, **_kwargs: Any) -> AIMessage:
            return AIMessage(content="Scripted extractor text. It is not a labelled finding.")

        def with_structured_output(self, _schema: Any) -> _Bound:
            return _Bound()

    original_graph = graph_module.get_chat_model
    graph_module.get_chat_model = lambda: _Scripted()  # type: ignore[method-assign]
    try:
        payload = b"%PDF-1.4\n"
        # A one-page PDF is produced by the dataset writer when a real file is passed.
        sample = next((DATASET / "dev" / "documents").glob("dev-01-clean-invoice_invoice.pdf"))
        with TestClient(app) as client:
            response = client.post(
                "/api/audit",
                files=[("files", (sample.name, sample.read_bytes(), "application/pdf"))],
            )
    finally:
        graph_module.get_chat_model = original_graph  # type: ignore[method-assign]
    body = response.json()
    states = [item.get("finding_state") for item in body.get("discrepancies") or []]
    return {
        "mode": "mocked_integration",
        "describes_llm_accuracy": False,
        "description": "A scripted model reply was inserted. The score is a pipeline check, not AI quality.",
        "http_status": response.status_code,
        "finding_states": states,
        "fixture_summary": fixture.summary,
        "fixture_was_copied_from_a_label": False,
        "get_chat_model_restored": graph_module.get_chat_model is original_graph,
    }
