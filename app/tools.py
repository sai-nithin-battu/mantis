"""Narrow tools for one trusted audit scope.

The scope is created by the server. A model argument cannot replace the audit
id. These tools do not run SQL, read arbitrary files, start a shell, or move money.
A calculation result is not a confirmed finding.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.scope import AuditScope

_CALLS: dict[tuple[str, str], int] = {}
_MAX_CALLS = 8


class ToolDenied(PermissionError):
    """The tool refused the call. The message is a fixed label."""


class ClauseQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=2000)
    top_k: int = Field(default=3, ge=1, le=5)


class EvidenceQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_name: str = Field(min_length=1, max_length=300)
    page_number: int = Field(ge=1)
    quote: str = Field(min_length=1, max_length=500)


class CalculationQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    calculation_type: str
    inputs: list[dict[str, Any]] = Field(min_length=1, max_length=8)


class SummaryQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")


class JobQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")


_SCHEMAS: dict[str, type[BaseModel]] = {
    "retrieve_applicable_clauses": ClauseQuery,
    "get_audit_summary": SummaryQuery,
    "inspect_evidence": EvidenceQuery,
    "calculate_discrepancy": CalculationQuery,
    "get_audit_job_status": JobQuery,
}

_PERMISSIONS = {
    "retrieve_applicable_clauses": "audit:read",
    "get_audit_summary": "audit:read",
    "inspect_evidence": "audit:read",
    "calculate_discrepancy": "audit:calculate",
    "get_audit_job_status": "audit:read",
}


def reset_tool_counts() -> None:
    _CALLS.clear()


def invoke_tool(name: str, arguments: dict[str, Any], ctx: AuditScope, *, pages: list[dict[str, Any]] | None = None, job_id: str = "", findings: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Run one tool inside ``ctx``. Extra fields in ``arguments`` are rejected."""
    if name not in _SCHEMAS:
        return {"ok": False, "error": "unknown_tool", "permission": None}
    key = (ctx.audit_id, name)
    if _CALLS.get(key, 0) >= _MAX_CALLS:
        return {"ok": False, "error": "call_limit", "permission": _PERMISSIONS[name]}
    try:
        payload = _SCHEMAS[name].model_validate(arguments)
    except Exception:
        return {"ok": False, "error": "invalid_arguments", "permission": _PERMISSIONS[name]}
    _CALLS[key] = _CALLS.get(key, 0) + 1
    try:
        if name == "retrieve_applicable_clauses":
            result = _retrieve(ctx, payload)  # type: ignore[arg-type]
        elif name == "get_audit_summary":
            result = _summary(ctx, findings or [])
        elif name == "inspect_evidence":
            result = _inspect(ctx, payload, pages or [])  # type: ignore[arg-type]
        elif name == "calculate_discrepancy":
            result = _calculate(payload)  # type: ignore[arg-type]
        else:
            result = _job(ctx, job_id)
    except ToolDenied:
        return {"ok": False, "error": "denied", "permission": _PERMISSIONS[name]}
    except Exception:
        return {"ok": False, "error": "tool_failed", "permission": _PERMISSIONS[name]}
    result["ok"] = True
    result["permission"] = _PERMISSIONS[name]
    result["untrusted"] = True
    return result


def _retrieve(ctx: AuditScope, payload: ClauseQuery) -> dict[str, Any]:
    from app.policy_index import retrieve_policy_clauses

    clauses = retrieve_policy_clauses(payload.query, ctx, top_k=payload.top_k)
    return {
        "applicability": "candidate",
        "clauses": [
            {
                "clause_id": clause.get("clause_id"),
                "document_name": clause.get("doc_name"),
                "page_number": clause.get("page_number"),
                "text": str(clause.get("text") or "")[:500],
            }
            for clause in clauses
        ],
    }


def _summary(ctx: AuditScope, findings: list[dict[str, Any]]) -> dict[str, Any]:
    verified = [item for item in findings if item.get("finding_state") == "verified"]
    return {
        "audit_id": ctx.audit_id,
        "documents": list(ctx.document_names),
        "verified_count": len(verified),
    }


def _inspect(ctx: AuditScope, payload: EvidenceQuery, pages: list[dict[str, Any]]) -> dict[str, Any]:
    if ctx.document_names and payload.document_name not in ctx.document_names:
        raise ToolDenied
    from app.graph import quote_found_on_page
    from app.schemas import Citation

    found = quote_found_on_page(
        Citation(document_name=payload.document_name, page_number=payload.page_number, quote=payload.quote),
        pages,
    )
    return {"document_name": payload.document_name, "page_number": payload.page_number, "quote_on_page": bool(found)}


def _calculate(payload: CalculationQuery) -> dict[str, Any]:
    from app.money import calculate
    from app.schemas import MoneyInput

    inputs = [MoneyInput.model_validate(item) for item in payload.inputs]
    result = calculate(payload.calculation_type, inputs)
    return {
        "confirmed_finding": False,
        "status": result.status,
        "effect": result.effect,
        "amount": result.amount,
    }


def _job(ctx: AuditScope, job_id: str) -> dict[str, Any]:
    if not job_id:
        return {"job_id": None, "state": "unknown"}
    from app.persistence import repository

    view = repository.get_job(job_id)
    if view is None:
        return {"job_id": job_id, "state": "missing"}
    if view.get("audit_id") not in {None, ctx.audit_id}:
        raise ToolDenied
    return {"job_id": view["id"], "state": view["state"], "audit_id": ctx.audit_id}
