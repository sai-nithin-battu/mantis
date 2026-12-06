"""Pydantic v2 contracts for an audit result and its evidence."""

from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class Citation(BaseModel):
    """A verbatim excerpt that supports a discrepancy.

    ``page_number`` is 1-indexed, matching the PDF parser.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    document_name: str
    page_number: int = Field(ge=1)
    quote: str
    quote_on_page: Optional[bool] = None


class Discrepancy(BaseModel):
    """One finding raised by the audit, with at least one citation."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    category: Literal["pricing", "terms", "policy_violation", "missing_clause", "other"]
    severity: Literal["high", "medium", "low"]
    summary: str
    financial_impact: Optional[str] = None
    citations: List[Citation] = Field(min_length=1)
    verified: bool = False
    finding_state: Optional[Literal["proposed", "verified", "unverified", "review_confirmed"]] = None
    impact_confirmed: bool = False
    review_reason: Optional[str] = None


class AuditResponse(BaseModel):
    """The persisted outcome of a single audit run."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    audit_id: str
    status: Literal["completed", "failed"]
    risk_score: int = Field(ge=0, le=100)
    discrepancies: List[Discrepancy]
    latency_ms: int = Field(ge=0)
    citation_verification_rate: float = Field(ge=0.0, le=1.0)
    documents_analysed: List[str]
    security_alerts: List[str] = Field(default_factory=list)
    created_at: str
    scoring_label: Optional[Literal["v1", "confirmed"]] = None
    confirmed_risk_score: Optional[int] = Field(default=None, ge=0, le=100)
    unconfirmed_count: int = Field(default=0, ge=0)
