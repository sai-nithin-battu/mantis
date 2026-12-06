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

from fastapi import FastAPI, File, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.database import get_metrics, init_db, list_audits, save_audit
from app.graph import load_project_env, quote_found_on_page, run_audit_pipeline
from app.money import summarise_financial_total
from app.logging_config import configure_logging
from app.parser import extract_pages_from_pdf
from app.policy_index import (
    ensure_single_process,
    reap_abandoned_indexes,
    register_inflight,
    release_audit_index,
)
from app.schemas import AuditResponse, Discrepancy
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
MAX_PAGES = 40
_AUDIT_SLOTS = asyncio.Semaphore(2)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Prepare the audit store and drop indexes left by a crashed process."""
    init_db()
    ensure_single_process()
    reap_abandoned_indexes()
    yield


app = FastAPI(
    title="Mantis",
    summary="Enterprise multi-agent financial auditing.",
    version="0.3.0",
    lifespan=lifespan,
)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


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


def _verification_rate(pages: list[dict[str, Any]], discrepancies: list[Discrepancy]) -> float:
    """Share of citations whose quotes were found on the named page."""
    total = 0
    matched = 0
    for discrepancy in discrepancies:
        for citation in discrepancy.citations:
            total += 1
            if quote_found_on_page(citation, pages):
                matched += 1
    if total == 0:
        return 1.0
    return matched / total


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
    for index, upload in enumerate(files, start=1):
        name = _safe_filename(upload.filename, index)
        if not name.lower().endswith(".pdf"):
            raise HTTPException(status_code=400, detail=f"'{name}' is not a PDF.")
        payload = await upload.read(MAX_BYTES + 1)
        if len(payload) > MAX_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"'{name}' exceeds the 8 MB limit.",
            )
        if not payload.startswith(b"%PDF"):
            raise HTTPException(status_code=400, detail=f"'{name}' is not a readable PDF.")
        documents.append((name, payload))
    return documents


def _extract_documents(documents: list[tuple[str, bytes]]) -> list[dict[str, Any]]:
    """Parse every PDF. A corrupt file becomes a 400, not a server error."""
    pages: list[dict[str, Any]] = []
    for name, payload in documents:
        try:
            pages.extend(extract_pages_from_pdf(payload, name))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    if len(pages) > MAX_PAGES:
        raise HTTPException(
            status_code=400,
            detail=f"An audit can include at most {MAX_PAGES} pages.",
        )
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


async def _audit_documents(documents: list[tuple[str, bytes]]) -> AuditResponse:
    """Parse, review, and persist one audit under a concurrency cap.

    The audit id is created here, before any indexing. Cleanup runs after
    success and after failure. This is audit isolation, not user or tenant
    isolation.
    """
    try:
        await asyncio.wait_for(_AUDIT_SLOTS.acquire(), timeout=0.05)
    except TimeoutError as exc:
        raise HTTPException(
            status_code=429,
            detail="Two audits are already running. Try again in a moment.",
        ) from exc
    scope = AuditScope(
        new_audit_id(),
        owner_principal="local",
        document_names=tuple(name for name, _payload in documents),
    )
    register_inflight(scope)
    try:
        pages = _extract_documents(documents)
        try:
            state, latency_ms = await _execute(pages, scope)
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except HTTPException:
            raise
        except Exception as exc:
            logger.exception("Audit pipeline failed")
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
        audit = AuditResponse(
            audit_id=scope.audit_id,
            status="completed",
            risk_score=int(state.get("risk_score", 0)),
            confirmed_risk_score=int(state.get("risk_score", 0)),
            unconfirmed_count=sum(
                1
                for item in discrepancies
                if getattr(item, "finding_state", None) == "unverified"
            ),
            scoring_label="confirmed",
            confirmed_financial_total=(
                money_total := summarise_financial_total(
                    [
                        item.calculation
                        for item in discrepancies
                        if getattr(item, "calculation", None) is not None
                    ]
                )
            )[0],
            financial_total_status=money_total[1],  # type: ignore[index]
            financial_total_reason=money_total[2],
            discrepancies=discrepancies,
            latency_ms=max(0, latency_ms),
            citation_verification_rate=_verification_rate(pages, discrepancies),
            documents_analysed=[name for name, _payload in documents],
            security_alerts=[str(alert) for alert in state.get("security_alerts", [])],
            created_at=created_at,
        )
        save_audit(audit)
        return audit
    finally:
        try:
            release_audit_index(scope)
        except Exception:
            logger.exception("Policy index cleanup failed after the audit finished.")
        _AUDIT_SLOTS.release()


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness probe."""
    return {"status": "ok", "service": "mantis"}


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
async def create_audit(
    response: Response,
    files: list[UploadFile] = File(...),
) -> AuditResponse:
    """Audit one or more uploaded PDFs and store the result."""
    response.headers["X-Mantis-Analysis"] = _analysis_mode()
    documents = await _read_uploads(files)
    return await _audit_documents(documents)


@app.post("/api/audit/sample", status_code=201)
async def create_sample_audit(response: Response) -> AuditResponse:
    """Audit the bundled contract, invoice, and procurement policy."""
    response.headers["X-Mantis-Analysis"] = _analysis_mode()
    return await _audit_documents(_read_samples())


@app.get("/api/audits")
def recent_audits(limit: int = 20) -> list[AuditResponse]:
    """Return stored audits, newest first."""
    if limit < 1 or limit > 100:
        raise HTTPException(status_code=400, detail="limit must be between 1 and 100.")
    return list_audits(limit=limit)


@app.get("/api/metrics")
def metrics() -> dict[str, int | float]:
    """Return volume, latency, risk, and citation-verification averages."""
    return dict(get_metrics())
