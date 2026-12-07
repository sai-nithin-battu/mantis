"""Local stdio MCP server for one authorised audit.

The authorised audit id comes from ``MANTIS_MCP_AUDIT_ID``. A client that
sends another id is refused. The server does not listen on a network port.
It does not return PDF bytes, prompts, credentials, or raw database rows.

``MANTIS_MCP_SOURCE`` selects the record:

* ``fixture`` (the default) reads ``MANTIS_MCP_FIXTURE``.
* ``repository`` reads one synthetic stored audit from the job database.
  There is no tool that lists other audits.

Run it with ``python -m app.mcp_server``.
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


def _source() -> str:
    value = (os.getenv("MANTIS_MCP_SOURCE") or "fixture").strip().lower()
    if value not in {"fixture", "repository"}:
        return "fixture"
    return value


def _fixture() -> dict[str, Any]:
    path = (os.getenv("MANTIS_MCP_FIXTURE") or "").strip()
    if not path:
        return {}
    with open(path, encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict):
        return {}
    return payload


def _repository_record(audit_id: str) -> dict[str, Any] | None:
    from app.persistence.repository import published_audit

    published = published_audit(audit_id)
    if published is None:
        return None
    verified = [
        item for item in published["findings"] if item.get("finding_state") == "verified"
    ]
    evidence = []
    for finding in published["findings"]:
        for item in finding.get("evidence") or []:
            evidence.append(
                {
                    "document_name": item.get("document_name"),
                    "page_number": item.get("page_number"),
                    "quote": None,
                    "quote_stored": False,
                }
            )
    return {
        "summary": {
            "status": published["status"],
            "documents": published["documents"],
        },
        "findings": verified,
        "evidence": evidence,
        "job": published["job"] or {},
    }


def _record(audit_id: str) -> dict[str, Any]:
    if _source() == "repository":
        found = _repository_record(audit_id)
        return found or {}
    record = _fixture().get(audit_id)
    return record if isinstance(record, dict) else {}


def _guard(audit_id: str) -> dict[str, Any] | None:
    if audit_id != _authorised():
        return {"ok": False, "error": "unauthorised_audit", "source": _source()}
    if not _record(audit_id):
        return {"ok": False, "error": "audit_not_available", "source": _source()}
    return None


@mcp.tool()
def get_audit_summary(audit_id: str) -> dict[str, Any]:
    """Return the document list and status for the authorised audit."""
    AuditRequest(audit_id=audit_id)
    refused = _guard(audit_id)
    if refused:
        return refused
    summary = _record(audit_id).get("summary") or {}
    return {"ok": True, "audit_id": audit_id, "summary": summary, "source": _source()}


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
    return {"ok": True, "findings": findings, "source": _source()}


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
                "quote_stored": item.get("quote_stored", item.get("quote") is not None),
                "untrusted": True,
                "source": _source(),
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
    return {"ok": True, "state": job.get("state"), "job_id": job.get("id"), "source": _source()}


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
