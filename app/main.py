"""HTTP API for Mantis.

Upload PDFs, or run the bundled sample pack, and the LangGraph pipeline
returns a saved audit. ``GROQ_API_KEY`` is read from the environment when it
is present. It is never hard-coded.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.access import (
    assert_configuration,
    audit_budget_allows,
    caller_is_authorised,
    content_length_allows,
    docs_are_hidden,
    effective_transport,
    exposure,
    host_is_allowed,
    https_is_required,
    origin_is_allowed,
    rate_limit_allows,
    request_needs_token,
)

from app import __version__
from app.database import DeskStorageLimit, get_metrics, init_db, list_audits, save_audit
from app.graph import load_project_env, quote_found_on_page, run_audit_pipeline
from app.telemetry import traced
from app.money import publish_financial_total
from app.logging_config import configure_logging
from app.observe import (
    bind_audit_id,
    bind_client_correlation_id,
    bind_request_id,
    client_correlation_id,
    current_client_correlation_id,
    current_request_id,
    elapsed_ms,
    log_event,
    mint_request_id,
    note_process,
    process_snapshot,
    reset_audit_id,
    reset_client_correlation_id,
    reset_request_id,
)
from app.parser import MAX_PAGES, MAX_TOTAL_CHARS, extract_pages_from_pdf
from app.persistence.routes import router as jobs_router
from app.policy_index import WorkloadLimit
from app.policy_index import (
    ensure_single_process,
    reap_abandoned_indexes,
    register_inflight,
    release_audit_index,
)
from app.schemas import (
    AuditResponse,
    Discrepancy,
    EvidenceReference,
    ProviderFailureRecord,
    RetrievalObservation,
)
from app.scope import AuditScope, new_audit_id

configure_logging()
logger = logging.getLogger("mantis")

ROOT = Path(__file__).resolve().parent.parent
SAMPLE_DIR = ROOT / "sample_docs"
STATIC_DIR = Path(__file__).resolve().parent / "static"
INDEX_PATH = STATIC_DIR / "index.html"
ICON_PATH = STATIC_DIR / "mantis-icon.svg"
SAMPLE_FILES: tuple[str, ...] = (
    "vendor_contract.pdf",
    "invoice_q3.pdf",
    "procurement_policy.pdf",
)

MAX_FILES = 8
MAX_BYTES = 8 * 1024 * 1024
MAX_TOTAL_BYTES = 16 * 1024 * 1024
_AUDIT_SLOTS = asyncio.Semaphore(2)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Prepare the audit store and refuse an unsafe network configuration."""
    assert_configuration()
    mode = exposure()
    if mode == "local":
        logger.info(
            "Mantis exposure is local. Callers are not authenticated. "
            "Bind to 127.0.0.1. Localhost is not an authentication boundary."
        )
    elif mode == "demo":
        logger.info(
            "Mantis exposure is demo. Sample and upload audits are public. "
            "Stored audits and jobs still require the shared secret. "
            "Serve this process only behind HTTPS."
        )
    else:
        logger.info(
            "Mantis exposure is network. A bearer token is required. "
            "Serve this process only behind HTTPS."
        )
    init_db()
    ensure_single_process()
    reap_abandoned_indexes()
    yield


app = FastAPI(
    title="Mantis",
    summary="Enterprise multi-agent financial auditing.",
    version=__version__,
    lifespan=lifespan,
)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.include_router(jobs_router)


@app.middleware("http")
async def guard_requests(request: Request, call_next):  # type: ignore[no-untyped-def]
    """Apply exposure rules before a route can parse a document or call a model."""
    request_token = bind_request_id(mint_request_id())
    correlation = client_correlation_id(request.headers.get("x-request-id"))
    correlation_token = bind_client_correlation_id(correlation)
    path = request.url.path
    try:
        response = await _guard_requests(request, call_next, path)
        response.headers["X-Request-ID"] = current_request_id()
        if current_client_correlation_id():
            response.headers["X-Correlation-ID"] = current_client_correlation_id()
        return response
    finally:
        reset_client_correlation_id(correlation_token)
        reset_request_id(request_token)


async def _guard_requests(request: Request, call_next, path: str):  # type: ignore[no-untyped-def]
    """Return the guarded response. The request id is already bound."""
    if docs_are_hidden(path):
        return JSONResponse(status_code=404, content={"detail": "Not found."})
    scheme, host, origin_netloc = effective_transport(
        scheme=request.url.scheme,
        hostname=request.url.hostname,
        netloc=request.url.netloc,
        peer=request.client.host if request.client is not None else None,
        headers=request.headers,
    )
    if not host_is_allowed(host, path=path):
        log_event("request_rejected", outcome="denied", error_category="configuration", stage="api")
        return JSONResponse(status_code=400, content={"detail": "This host is not allowed."})
    if https_is_required(scheme=scheme, hostname=host):
        log_event("request_rejected", outcome="denied", error_category="configuration", stage="api")
        return JSONResponse(status_code=403, content={"detail": "Network mode requires HTTPS."})
    if not content_length_allows(request.headers.get("content-length")):
        note_process("limit_rejections")
        log_event(
            "resource_limit_exceeded",
            outcome="denied",
            error_category="limit",
            stage="api",
        )
        return JSONResponse(
            status_code=413,
            content={"detail": "The request body exceeds the 16 MB limit."},
        )
    if path.startswith("/api/"):
        if not origin_is_allowed(
            request.headers.get("origin"),
            scheme=scheme,
            netloc=origin_netloc,
            host=host,
        ):
            log_event("request_rejected", outcome="denied", error_category="configuration", stage="api")
            return JSONResponse(status_code=403, content={"detail": "Cross-origin request refused."})
        if not rate_limit_allows():
            note_process("rate_limit_rejections")
            log_event(
                "resource_limit_exceeded",
                outcome="denied",
                error_category="limit",
                stage="api",
            )
            return JSONResponse(
                status_code=429,
                content={
                    "detail": (
                        "Too many requests for this process. "
                        "The limit is in memory and applies to one process only."
                    )
                },
            )
        if request_needs_token(path) and not caller_is_authorised(request.headers):
            note_process("auth_failures")
            log_event(
                "authentication_rejected",
                outcome="denied",
                error_category="authentication",
                stage="api",
            )
            return JSONResponse(status_code=401, content={"detail": "Unauthorised."})
    return await call_next(request)


def _analysis_mode() -> str:
    """Report whether this process will call Groq or the rules-based review."""
    load_project_env()
    api_key = os.getenv("GROQ_API_KEY")
    if api_key and api_key.strip():
        return "groq"
    return "offline"


def _safe_filename(raw: str | None, index: int) -> str:
    """Use only the base name of an upload, never a client-supplied path."""
    name = Path(raw or "").name.strip()
    if not name or name in {".", ".."}:
        return f"document-{index}.pdf"
    return name[:180]


def _verification_rate(pages: list[dict[str, Any]], discrepancies: list[Discrepancy]) -> float | None:
    """Share of citations whose quotes were found on the named page.

    Zero evaluated citations are not a perfect score. The rate stays absent.
    """
    total = 0
    matched = 0
    for discrepancy in discrepancies:
        for citation in discrepancy.citations:
            total += 1
            if quote_found_on_page(citation, pages):
                matched += 1
    if total == 0:
        return None
    return matched / total


_OUTCOMES = frozenset({"completed", "incomplete", "failed", "degraded"})
_EXECUTION_MODES = frozenset({"groq", "offline", "mock", "rejected"})
_INCOMPLETE_MONEY = "The audit did not finish a review, so no financial total was confirmed."


def _outcome(state: dict[str, Any]) -> str:
    """Read the pipeline outcome. An unknown value is incomplete, not a clean audit."""
    value = str(state.get("audit_outcome") or "")
    if value in _OUTCOMES:
        return value
    if state.get("workflow_status") == "model_failed":
        return "incomplete"
    if state.get("workflow_status") == "failed":
        return "failed"
    if state.get("degraded"):
        return "degraded"
    return "completed"


def _provider_failures(state: dict[str, Any]) -> list[ProviderFailureRecord]:
    records: list[ProviderFailureRecord] = []
    for item in state.get("provider_failures") or []:
        if not isinstance(item, dict):
            continue
        try:
            records.append(ProviderFailureRecord.model_validate(item))
        except Exception:
            continue
    return records


def _read_samples() -> list[tuple[str, bytes]]:
    """Load the three fixed sample PDFs. Names are not taken from the caller."""
    documents: list[tuple[str, bytes]] = []
    root = SAMPLE_DIR.resolve()
    for filename in SAMPLE_FILES:
        path = (root / filename).resolve()
        if path.parent != root:
            raise HTTPException(status_code=400, detail="The sample path is not available.")
        if not path.is_file():
            raise HTTPException(
                status_code=404,
                detail=f"Sample document '{filename}' is missing. Generate it with scripts/generate_samples.py.",
            )
        documents.append((filename, path.read_bytes()))
    return documents


async def _read_uploads(files: list[UploadFile]) -> list[tuple[str, bytes]]:
    """Validate a batch of uploads and return ``(filename, bytes)`` pairs."""
    if not files:
        raise HTTPException(status_code=400, detail="Upload at least one PDF.")
    if len(files) > MAX_FILES:
        raise HTTPException(
            status_code=400,
            detail=f"Upload at most {MAX_FILES} PDFs in one audit.",
        )
    documents: list[tuple[str, bytes]] = []
    total = 0
    for index, upload in enumerate(files, start=1):
        name = _safe_filename(upload.filename, index)
        if not name.lower().endswith(".pdf"):
            raise HTTPException(status_code=400, detail=f"'{name}' is not a PDF.")
        remaining = MAX_TOTAL_BYTES - total
        payload = await upload.read(min(MAX_BYTES, remaining) + 1)
        if len(payload) > MAX_BYTES or len(payload) > remaining:
            raise HTTPException(
                status_code=413,
                detail=f"'{name}' exceeds the upload limit of 8 MB per file and 16 MB in total.",
            )
        total += len(payload)
        if not payload.startswith(b"%PDF"):
            raise HTTPException(status_code=400, detail=f"'{name}' is not a readable PDF.")
        documents.append((name, payload))
    return documents


def _extract_documents(documents: list[tuple[str, bytes]]) -> list[dict[str, Any]]:
    """Parse every PDF. A corrupt file becomes a 400, not a server error.

    Page count is checked before page text is extracted. Character budgets
    stop the read once the batch is already over the limit.
    """
    pages: list[dict[str, Any]] = []
    remaining_pages = MAX_PAGES
    remaining_chars = MAX_TOTAL_CHARS
    for name, payload in documents:
        try:
            extracted = extract_pages_from_pdf(
                payload,
                name,
                page_budget=remaining_pages,
                char_budget=remaining_chars,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        pages.extend(extracted)
        remaining_pages -= len(extracted)
        remaining_chars -= sum(len(str(page.get("text", ""))) for page in extracted)
    return pages


async def _execute(
    pages: list[dict[str, Any]],
    scope: AuditScope,
) -> tuple[dict[str, Any], int]:
    """Run the compiled graph and return its state with the elapsed milliseconds."""
    started = time.perf_counter()
    run = run_audit_pipeline(pages, scope)
    async for _event in run:
        pass
    latency_ms = int(round((time.perf_counter() - started) * 1000))
    if run.state is None:
        raise RuntimeError("The audit pipeline finished without a result.")
    return run.state, latency_ms


def _persist_audit(audit: AuditResponse, started: float) -> None:
    """Save one audit. A full desk file is a limit, not a hidden failure."""
    try:
        save_audit(audit)
    except DeskStorageLimit as exc:
        note_process("audits_failed")
        note_process("limit_rejections")
        log_event(
            "resource_limit_exceeded",
            stage="persistence",
            outcome="denied",
            error_category="limit",
            duration_ms=elapsed_ms(started),
        )
        raise HTTPException(
            status_code=429,
            detail="The desk database is at its byte cap. This audit was not stored.",
        ) from exc
    except Exception as exc:
        note_process("audits_failed")
        log_event(
            "audit_failed",
            stage="persistence",
            outcome="error",
            error_category="persistence",
            duration_ms=elapsed_ms(started),
        )
        raise HTTPException(
            status_code=500,
            detail="The audit result could not be saved.",
        ) from exc


async def _audit_documents(documents: list[tuple[str, bytes]]) -> AuditResponse:
    """Parse, review, and persist one audit under a concurrency cap.

    The audit id is created here, before any indexing. Cleanup runs after
    success and after failure. This is audit isolation, not user or tenant
    isolation.
    """
    if not audit_budget_allows():
        note_process("limit_rejections")
        log_event("resource_limit_exceeded", outcome="denied", error_category="limit", stage="api")
        raise HTTPException(
            status_code=429,
            detail=(
                "The local audit budget is exhausted. "
                "This limit is not the provider's free-tier quota."
            ),
        )
    try:
        await asyncio.wait_for(_AUDIT_SLOTS.acquire(), timeout=0.05)
    except TimeoutError as exc:
        note_process("limit_rejections")
        log_event("resource_limit_exceeded", outcome="denied", error_category="limit", stage="api")
        raise HTTPException(
            status_code=429,
            detail="Two audits are already running. Try again in a moment.",
        ) from exc
    scope = AuditScope(
        new_audit_id(),
        owner_principal=(
            "shared-secret"
            if exposure() == "network"
            else "demo"
            if exposure() == "demo"
            else "local"
        ),
        document_names=tuple(name for name, _payload in documents),
    )
    audit_token = bind_audit_id(scope.audit_id)
    register_inflight(scope)
    started = time.perf_counter()
    note_process("audits_started")
    log_event("audit_started", stage="api", outcome="started")
    try:
        parse_started = time.perf_counter()
        try:
            pages = _extract_documents(documents)
        except HTTPException:
            note_process("audits_failed")
            note_process("limit_rejections")
            log_event(
                "audit_failed",
                stage="parse",
                outcome="error",
                error_category="parse",
                duration_ms=elapsed_ms(started),
            )
            raise
        log_event(
            "document_parsing_completed",
            stage="parse",
            outcome="ok",
            duration_ms=elapsed_ms(parse_started),
        )
        try:
            state, pipeline_ms = await _execute(pages, scope)
            log_event(
                "pipeline_completed",
                stage="pipeline",
                outcome="ok",
                duration_ms=pipeline_ms,
            )
        except WorkloadLimit as exc:
            note_process("audits_failed")
            note_process("limit_rejections")
            log_event(
                "resource_limit_exceeded",
                stage="index",
                outcome="denied",
                error_category="limit",
                duration_ms=elapsed_ms(started),
            )
            log_event("audit_failed", stage="index", outcome="error", error_category="limit")
            raise HTTPException(
                status_code=413,
                detail="The policy text is too large to embed in this process.",
            ) from exc
        except RuntimeError as exc:
            note_process("audits_failed")
            log_event(
                "audit_failed",
                stage="pipeline",
                outcome="error",
                error_category="internal",
                duration_ms=elapsed_ms(started),
            )
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except HTTPException:
            note_process("audits_failed")
            log_event("audit_failed", stage="pipeline", outcome="error", error_category="internal")
            raise
        except Exception as exc:
            note_process("audits_failed")
            log_event(
                "audit_failed",
                stage="pipeline",
                outcome="error",
                error_category="internal",
                duration_ms=elapsed_ms(started),
            )
            raise HTTPException(
                status_code=500,
                detail="The audit failed before a result could be saved.",
            ) from exc

        discrepancies = list(state.get("verified_discrepancies", []))
        created_at = (
            datetime.now(timezone.utc)
            .replace(microsecond=0)
            .isoformat()
            .replace("+00:00", "Z")
        )
        outcome = _outcome(state)
        finished = outcome in {"completed", "degraded"}
        if finished:
            money_total = publish_financial_total(discrepancies)
            scoring_label = "confirmed" if outcome == "completed" else None
            confirmed_risk = int(state.get("risk_score", 0))
            citation_rate = _verification_rate(pages, discrepancies)
        else:
            money_total = (None, "not_applicable", _INCOMPLETE_MONEY)
            scoring_label = None
            confirmed_risk = None
            citation_rate = None
            discrepancies = []
        mode = str(state.get("execution_mode") or "")
        audit = AuditResponse(
            audit_id=scope.audit_id,
            status=outcome,  # type: ignore[arg-type]
            risk_score=int(state.get("risk_score", 0)),
            confirmed_risk_score=confirmed_risk,
            unconfirmed_count=sum(
                1
                for item in discrepancies
                if getattr(item, "finding_state", None) == "unverified"
            ),
            scoring_label=scoring_label,  # type: ignore[arg-type]
            confirmed_financial_total=money_total[0],
            financial_total_status=money_total[1],  # type: ignore[index]
            financial_total_reason=money_total[2],
            discrepancies=discrepancies,
            latency_ms=0,
            citation_verification_rate=citation_rate,
            documents_analysed=[name for name, _payload in documents],
            security_alerts=[str(alert) for alert in state.get("security_alerts", [])],
            created_at=created_at,
            execution_mode=mode if mode in _EXECUTION_MODES else None,  # type: ignore[arg-type]
            degraded=bool(state.get("degraded", False)) or outcome == "degraded",
            provider_failures=_provider_failures(state),
            retrieval_status=state.get("retrieval_status", "unavailable"),  # type: ignore[arg-type]
            retrieval_observations=[
                RetrievalObservation.model_validate(item)
                for item in state.get("retrieval_observations", [])
                if isinstance(item, dict)
            ],
            context_limited=bool(state.get("context_limited", False)),
            context_incomplete=bool(state.get("context_incomplete", False)),
            omitted_evidence=[
                EvidenceReference.model_validate(item)
                for item in state.get("omitted_evidence", [])
                if isinstance(item, dict) and int(item.get("page_number") or 0) >= 1
            ],
            context_token_estimate=state.get("context_token_estimate"),
            model_token_limit=state.get("model_token_limit"),
        )
        log_event(
            "financial_calculation_completed",
            stage="money",
            outcome=str(money_total[1]),
        )
        _persist_audit(audit, started)
        log_event("audit_persistence_completed", stage="persistence", outcome="ok")
        audit.latency_ms = elapsed_ms(started)
        _persist_audit(audit, started)
        if finished:
            note_process("audits_succeeded")
            log_event(
                "audit_completed",
                stage="api",
                outcome="ok",
                duration_ms=audit.latency_ms,
            )
        else:
            note_process("audits_failed")
            log_event(
                "audit_failed",
                stage="api",
                outcome=outcome,
                error_category="provider",
                duration_ms=audit.latency_ms,
            )
        return audit
    finally:
        try:
            cleanup = release_audit_index(scope)
        except Exception:
            note_process("cleanup_failures")
            log_event(
                "cleanup_pending",
                stage="cleanup",
                outcome="error",
                error_category="cleanup",
            )
        else:
            if cleanup == "cleanup_pending":
                note_process("cleanup_failures")
                log_event("cleanup_pending", stage="cleanup", outcome="pending", error_category="cleanup")
            else:
                log_event("cleanup_completed", stage="cleanup", outcome="ok")
        reset_audit_id(audit_token)
        _AUDIT_SLOTS.release()


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness probe. It does not reveal configuration or audit data."""
    return {"status": "ok", "service": "mantis", "exposure": exposure()}


@app.get("/health/operations")
def operations_health() -> dict[str, object]:
    """Process health for the model path. It does not include secrets."""
    from app.gateway import health as model_health

    return model_health()


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> FileResponse:
    """Serve the mantis mark for browsers that request /favicon.ico."""
    return FileResponse(ICON_PATH, media_type="image/svg+xml")


@app.get("/")
def index() -> FileResponse:
    """Serve the audit desk."""
    if not INDEX_PATH.is_file():
        raise HTTPException(status_code=500, detail="The audit desk is not available.")
    return FileResponse(INDEX_PATH, media_type="text/html")


@app.post("/api/audit", status_code=201)
@traced("audit.request")
async def create_audit(
    response: Response,
    files: list[UploadFile] = File(...),
) -> AuditResponse:
    """Audit one or more uploaded PDFs and store the result."""
    response.headers["X-Mantis-Analysis"] = _analysis_mode()
    documents = await _read_uploads(files)
    audit = await _audit_documents(documents)
    if audit.status in {"incomplete", "failed"}:
        response.status_code = 200
    return audit


@app.post("/api/audit/sample", status_code=201)
async def create_sample_audit(response: Response) -> AuditResponse:
    """Audit the bundled contract, invoice, and procurement policy."""
    response.headers["X-Mantis-Analysis"] = _analysis_mode()
    audit = await _audit_documents(_read_samples())
    if audit.status in {"incomplete", "failed"}:
        response.status_code = 200
    return audit


@app.get("/api/audits")
def recent_audits(limit: int = 20) -> list[AuditResponse]:
    """Return stored audits, newest first."""
    if limit < 1 or limit > 100:
        raise HTTPException(status_code=400, detail="limit must be between 1 and 100.")
    return list_audits(limit=limit)


@app.get("/api/metrics")
def metrics() -> dict[str, object]:
    """Return stored v2 figures and counters for this process."""
    payload: dict[str, object] = dict(get_metrics())
    payload["process"] = process_snapshot()
    return payload
