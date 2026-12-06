"""Job submission and status. The worker is separate from the request."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, Header, HTTPException, UploadFile
from fastapi.responses import JSONResponse

from app.persistence import repository
from app.persistence.session import database_url

router = APIRouter()


def _job_root() -> Path:
    import os

    root = Path(os.getenv("MANTIS_JOB_DIR") or ".mantis_jobs")
    root.mkdir(parents=True, exist_ok=True)
    return root


@router.post("/api/jobs")
async def submit_job(
    files: list[UploadFile] = File(...),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> JSONResponse:
    """Queue an audit. The response is ready before the pipeline runs."""
    if not files:
        raise HTTPException(status_code=400, detail="Upload at least one PDF.")
    payloads: list[tuple[str, bytes]] = []
    for upload in files:
        name = Path(upload.filename or "upload.pdf").name
        payloads.append((name, await upload.read()))

    def _store() -> tuple[dict[str, Any], bool]:
        view, created = repository.enqueue(idempotency_key)
        if created:
            folder = _job_root() / view["id"]
            folder.mkdir(parents=True, exist_ok=True)
            for name, content in payloads:
                (folder / name).write_bytes(content)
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
