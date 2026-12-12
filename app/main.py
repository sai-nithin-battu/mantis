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
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.database import get_metrics, init_db, list_audits, save_audit
from app.graph import (
    begin_rules_after_hosted_failure,
    citation_is_supported,
    end_rules_after_hosted_failure,
    load_project_env,
    run_audit_pipeline,
)
from app.logging_config import configure_logging
from app.parser import extract_pages_from_pdf
from app.schemas import AuditResponse, Discrepancy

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
    """Prepare the audit store before the API accepts traffic."""
    init_db()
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
            if citation_is_supported(citation, pages):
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


async def _run_graph(pages: list[dict[str, Any]]) -> tuple[dict[str, Any], int]:
    """Run the compiled graph once and return its state with the elapsed milliseconds."""
    started = time.perf_counter()
    run = run_audit_pipeline(pages)
    async for _event in run:
        pass
    latency_ms = int(round((time.perf_counter() - started) * 1000))
    if run.state is None:
        raise RuntimeError("The audit pipeline finished without a result.")
    return run.state, latency_ms


_PROVIDER_PREFIXES = ("groq", "openai", "httpx", "httpcore", "langchain", "langgraph")


def _is_hosted_provider_failure(exc: BaseException) -> bool:
    """True only for a provider or transport failure while a hosted key is set.

    A bug in the parser, verifier, or rules reviewer is not retried. Those
    errors stay visible. The check looks at the exception type and its cause,
    not at the message, because provider messages can echo document text.
    """
    if _analysis_mode() != "groq":
        return False
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, (TimeoutError, ConnectionError, OSError)):
            return True
        module = type(current).__module__ or ""
        if module.startswith(_PROVIDER_PREFIXES) or any(
            module.startswith(prefix + ".") for prefix in _PROVIDER_PREFIXES
        ):
            return True
        current = current.__cause__ or current.__context__
    return False


async def _execute(pages: list[dict[str, Any]]) -> tuple[dict[str, Any], int, str]:
    """Run the graph. A hosted provider failure is saved as a rules review.

    The analysis label is ``groq`` or ``offline`` on the first successful pass,
    and ``rules`` when the hosted call failed and the rules reviewer completed.
    Any other exception is returned as a failed audit and is not retried.
    """
    try:
        state, latency_ms = await _run_graph(pages)
        return state, latency_ms, _analysis_mode()
    except HTTPException:
        raise
    except Exception as first_error:
        if not _is_hosted_provider_failure(first_error):
            logger.warning("Audit failed (%s).", type(first_error).__name__)
            raise HTTPException(
                status_code=500,
                detail=(
                    "The audit failed before a result could be saved "
                    f"({type(first_error).__name__})."
                ),
            ) from first_error
        logger.warning(
            "Hosted review failed (%s). The rules reviewer will run.",
            type(first_error).__name__,
        )
        token = begin_rules_after_hosted_failure()
        try:
            state, latency_ms = await _run_graph(pages)
        except Exception as second_error:
            raise HTTPException(
                status_code=500,
                detail=(
                    "The audit failed before a result could be saved. "
                    f"The hosted review failed ({type(first_error).__name__}) "
                    f"and the rules reviewer also failed ({type(second_error).__name__})."
                ),
            ) from second_error
        finally:
            end_rules_after_hosted_failure(token)
        return state, latency_ms, "rules"


async def _audit_documents(documents: list[tuple[str, bytes]]) -> tuple[AuditResponse, str]:
    """Parse, review, and persist one audit under a concurrency cap."""
    try:
        await asyncio.wait_for(_AUDIT_SLOTS.acquire(), timeout=0.05)
    except TimeoutError as exc:
        raise HTTPException(
            status_code=429,
            detail="Two audits are already running. Try again in a moment.",
        ) from exc
    try:
        pages = _extract_documents(documents)
        try:
            state, latency_ms, analysis = await _execute(pages)
        except HTTPException:
            raise

        discrepancies = list(state.get("verified_discrepancies", []))
        created_at = (
            datetime.now(timezone.utc)
            .replace(microsecond=0)
            .isoformat()
            .replace("+00:00", "Z")
        )
        audit = AuditResponse(
            audit_id=f"aud_{uuid.uuid4().hex[:12]}",
            status="completed",
            risk_score=int(state.get("risk_score", 0)),
            discrepancies=discrepancies,
            latency_ms=max(0, latency_ms),
            citation_verification_rate=_verification_rate(pages, discrepancies),
            documents_analysed=[name for name, _payload in documents],
            security_alerts=[str(alert) for alert in state.get("security_alerts", [])],
            created_at=created_at,
        )
        save_audit(audit)
        return audit, analysis
    finally:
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
    documents = await _read_uploads(files)
    audit, analysis = await _audit_documents(documents)
    response.headers["X-Mantis-Analysis"] = analysis
    return audit


@app.post("/api/audit/sample", status_code=201)
async def create_sample_audit(response: Response) -> AuditResponse:
    """Audit the bundled contract, invoice, and procurement policy."""
    audit, analysis = await _audit_documents(_read_samples())
    response.headers["X-Mantis-Analysis"] = analysis
    return audit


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
