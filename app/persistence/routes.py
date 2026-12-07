"""Job submission and status. The worker is separate from the request.

Uploaded PDFs live under ``MANTIS_JOB_DIR`` until the job completes or fails
for the last time. The worker then deletes that directory. The SQLite rows
remain. This store is not a long-term document archive.
"""

from __future__ import annotations

import asyncio
import hashlib
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, Header, HTTPException, UploadFile
from fastapi.responses import JSONResponse

from app.persistence import repository
from app.persistence.session import database_url
from app.persistence.worker import job_root

router = APIRouter()

# Same ceilings as the synchronous audit route in app.main.
_MAX_FILES = 8
_MAX_BYTES = 8 * 1024 * 1024
_MAX_TOTAL_BYTES = 16 * 1024 * 1024


def safe_pdf_name(raw: str | None) -> str:
    """Accept one PDF filename. Parent segments are rejected, not stripped into the root."""
    text = raw or ""
    if not text or "\x00" in text or "/" in text or "\\" in text or text in {".", ".."}:
        raise HTTPException(status_code=400, detail="The upload name must be a single PDF filename.")
    if Path(text).name != text or not text.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="The upload name must be a single PDF filename.")
    return text


def content_digest(files: list[tuple[str, bytes]]) -> str:
    hasher = hashlib.sha256()
    for name, content in sorted(files):
        hasher.update(name.encode("utf-8"))
        hasher.update(b"\0")
        hasher.update(content)
        hasher.update(b"\0")
    return hasher.hexdigest()


@router.post("/api/jobs")
async def submit_job(
    files: list[UploadFile] = File(...),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> JSONResponse:
    """Queue an audit. The response is ready before the pipeline runs."""
    if not files:
        raise HTTPException(status_code=400, detail="Upload at least one PDF.")
    if len(files) > _MAX_FILES:
        raise HTTPException(status_code=400, detail=f"Upload at most {_MAX_FILES} PDFs in one audit.")
    payloads: list[tuple[str, bytes]] = []
    total = 0
    for upload in files:
        name = safe_pdf_name(upload.filename)
        content = await upload.read()
        if len(content) > _MAX_BYTES or total + len(content) > _MAX_TOTAL_BYTES:
            raise HTTPException(status_code=413, detail="The upload exceeds the size limit.")
        if not content.startswith(b"%PDF"):
            raise HTTPException(status_code=400, detail=f"{name} is not a PDF.")
        total += len(content)
        payloads.append((name, content))
    digest = content_digest(payloads)

    def _store() -> tuple[dict[str, Any], bool]:
        try:
            view, created = repository.enqueue(idempotency_key, digest)
        except repository.IdempotencyConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if created:
            root = job_root().resolve()
            folder = (root / view["id"]).resolve()
            if not folder.is_relative_to(root):
                raise HTTPException(status_code=400, detail="The job directory is not inside the job root.")
            folder.mkdir(parents=True, exist_ok=True)
            for name, content in payloads:
                target = (folder / name).resolve()
                if not target.is_relative_to(folder):
                    raise HTTPException(status_code=400, detail="The upload path leaves the job directory.")
                target.write_bytes(content)
        return view, created

    view, created = await asyncio.to_thread(_store)
    view["database"] = "configured" if database_url() else "local"
    return JSONResponse(status_code=202 if created else 200, content=view)


@router.get("/api/jobs/{job_id}")
async def job_status(job_id: str) -> dict[str, Any]:
    view = await asyncio.to_thread(repository.get_job, job_id)
    if view is None:
        raise HTTPException(status_code=404, detail="No job has that id.")
    return view


@router.get("/api/jobs/{job_id}/audit")
async def job_audit(job_id: str) -> dict[str, Any]:
    """Return the stored audit for one completed job.

    The body is the same published record the local workflow reads. It does
    not include PDF bytes, prompts, or credentials.
    """

    def _load() -> dict[str, Any] | None:
        view = repository.get_job(job_id)
        if view is None:
            return None
        if view.get("state") != "completed" or not view.get("audit_id"):
            raise HTTPException(status_code=409, detail="The job has no published audit yet.")
        return repository.published_audit(str(view["audit_id"]))

    published = await asyncio.to_thread(_load)
    if published is None:
        raise HTTPException(status_code=404, detail="No job has that id.")
    return published
