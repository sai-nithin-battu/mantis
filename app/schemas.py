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


class MoneyInput(BaseModel):
    """One value used by the calculator, with the line it came from."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: Literal[
        "invoiced_rate",
        "contracted_rate",
        "quantity",
        "expenditure",
        "limit",
        "net",
        "vat_rate",
        "gross",
    ]
    amount: str
    currency: Optional[Literal["GBP", "USD", "EUR"]] = None
    document_name: str
    page_number: int = Field(ge=1)
    quote: str


class FinancialCalculation(BaseModel):
    """A deterministic result. The model does not supply ``amount``."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    calculation_type: Literal["unit_rate_overcharge", "spending_limit", "vat"]
    inputs: List[MoneyInput] = Field(min_length=1)
    formula: str
    amount: Optional[str] = None
    unit_amount: Optional[str] = None
    currency: Optional[Literal["GBP"]] = None
    status: Literal["confirmed", "review"]
    effect: Literal["discrepancy", "no_difference", "information", "review"] = "review"
    review_reason: Optional[str] = None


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
    calculation: Optional[FinancialCalculation] = None


class RetrievalObservation(BaseModel):
    """One retrieved clause, without the clause text."""

    model_config = ConfigDict(extra="forbid")

    clause_id: str
    document_name: str
    page_number: int = Field(ge=1)
    rank: int = Field(ge=1)
    method: Literal["memory", "pinecone"]
    latency_ms: int = Field(ge=0)
    applicability: Literal["candidate"] = "candidate"


class ProviderFailureRecord(BaseModel):
    """One hosted failure with the provider message removed."""

    model_config = ConfigDict(extra="forbid")

    category: Literal[
        "authentication",
        "quota",
        "rate_limit",
        "timeout",
        "unavailable",
        "invalid_response",
        "limit",
        "provider",
    ]
    http_status: Optional[int] = Field(default=None, ge=100, le=599)
    provider_code: Optional[str] = None
    stage: Literal["extractor", "auditor", "pipeline"]
    model: str
    attempt: int = Field(ge=1, le=8)
    retry_eligible: bool
    provider_request_id: Optional[str] = None


class EvidenceReference(BaseModel):
    """A page that was not sent to the model. The clause text is not included."""

    model_config = ConfigDict(extra="forbid")

    clause_id: str
    document_name: str
    page_number: int = Field(ge=1)


class AuditResponse(BaseModel):
    """The persisted outcome of a single audit run."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    audit_id: str
    status: Literal["completed", "incomplete", "failed", "degraded"]
    risk_score: int = Field(ge=0, le=100)
    discrepancies: List[Discrepancy]
    latency_ms: int = Field(
        ge=0,
        description=(
            "Milliseconds from the start of parsing through persistence. "
            "Stage timings are log fields, not this number."
        ),
    )
    citation_verification_rate: Optional[float] = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="Share of evaluated citations found on the named page. Absent when none were evaluated.",
    )
    documents_analysed: List[str]
    security_alerts: List[str] = Field(default_factory=list)
    created_at: str
    scoring_label: Optional[Literal["v1", "confirmed"]] = None
    confirmed_risk_score: Optional[int] = Field(default=None, ge=0, le=100)
    unconfirmed_count: int = Field(default=0, ge=0)
    confirmed_financial_total: Optional[str] = None
    financial_total_status: Optional[Literal["confirmed", "review", "not_applicable"]] = None
    financial_total_reason: Optional[str] = None
    retrieval_status: Literal["observed", "not_performed", "unavailable"] = "unavailable"
    retrieval_observations: List[RetrievalObservation] = Field(default_factory=list)
    context_limited: bool = False
    context_incomplete: bool = False
    omitted_evidence: List[EvidenceReference] = Field(default_factory=list)
    context_token_estimate: Optional[int] = Field(default=None, ge=0)
    model_token_limit: Optional[int] = Field(default=None, ge=1)
    execution_mode: Optional[Literal["groq", "offline", "mock", "rejected"]] = None
    degraded: bool = False
    provider_failures: List[ProviderFailureRecord] = Field(default_factory=list)
