"""Local stdio MCP server for one authorised audit.

The authorised audit id comes from ``MANTIS_MCP_AUDIT_ID``. A client that
sends another id is refused. The server does not listen on a network port.
It does not return PDF bytes, prompts, credentials, or raw database rows.

Run it with ``python -m app.mcp_server``. The fixture file is
``MANTIS_MCP_FIXTURE``.
"""

from __future__ import annotations

import json
import os
from typing import Any

from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, ConfigDict, Field

mcp = FastMCP("mantis-audit")


class AuditRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    audit_id: str = Field(pattern=r"^aud_[0-9a-f]{12}$|^aud_[0-9a-f]{32}$")


def _authorised() -> str:
    return (os.getenv("MANTIS_MCP_AUDIT_ID") or "").strip()


def _fixture() -> dict[str, Any]:
    path = (os.getenv("MANTIS_MCP_FIXTURE") or "").strip()
    if not path:
        return {}
    with open(path, encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict):
        return {}
    return payload


def _guard(audit_id: str) -> dict[str, Any] | None:
    if audit_id != _authorised():
        return {"ok": False, "error": "unauthorised_audit"}
    record = _fixture().get(audit_id)
    if not isinstance(record, dict):
        return {"ok": False, "error": "audit_not_available"}
    return None


def _record(audit_id: str) -> dict[str, Any]:
    record = _fixture().get(audit_id)
    return record if isinstance(record, dict) else {}


@mcp.tool()
def get_audit_summary(audit_id: str) -> dict[str, Any]:
    """Return the document list and status for the authorised audit."""
    AuditRequest(audit_id=audit_id)
    refused = _guard(audit_id)
    if refused:
        return refused
    summary = _record(audit_id).get("summary") or {}
    return {"ok": True, "audit_id": audit_id, "summary": summary}


@mcp.tool()
def get_verified_findings(audit_id: str) -> dict[str, Any]:
    """Return findings the verifier already marked verified. Review notes are separate."""
    AuditRequest(audit_id=audit_id)
    refused = _guard(audit_id)
    if refused:
        return refused
    findings = [
        item
        for item in _record(audit_id).get("findings") or []
        if isinstance(item, dict) and item.get("finding_state") == "verified"
    ]
    return {"ok": True, "findings": findings}


@mcp.tool()
def get_evidence_reference(audit_id: str, document_name: str, page_number: int) -> dict[str, Any]:
    """Return one stored quote. The quote is untrusted document text."""
    AuditRequest(audit_id=audit_id)
    refused = _guard(audit_id)
    if refused:
        return refused
    for item in _record(audit_id).get("evidence") or []:
        if not isinstance(item, dict):
            continue
        if item.get("document_name") == document_name and int(item.get("page_number") or 0) == page_number:
            return {
                "ok": True,
                "document_name": document_name,
                "page_number": page_number,
                "quote": item.get("quote"),
                "untrusted": True,
            }
    return {"ok": False, "error": "evidence_not_found"}


@mcp.tool()
def get_audit_job_status(audit_id: str) -> dict[str, Any]:
    """Return the job state stored in the fixture for this audit."""
    AuditRequest(audit_id=audit_id)
    refused = _guard(audit_id)
    if refused:
        return refused
    job = _record(audit_id).get("job") or {}
    return {"ok": True, "state": job.get("state"), "job_id": job.get("id")}


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
