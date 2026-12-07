"""Pipeline tests that do not call Groq."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from app.graph import (
    AuditPipelineRun,
    GroqModelRouter,
    auditor_node,
    calculate_risk_score,
    citation_is_supported,
    extractor_node,
    normalise_text,
    parse_discrepancy_payload,
    resolve_groq_models,
    run_audit_pipeline,
    verifier_node,
)
from app.schemas import AuditResponse, Citation, Discrepancy
from app.scope import AuditScope, new_audit_id


PAGES: list[dict[str, Any]] = [
    {
        "document_name": "schedule.pdf",
        "page_number": 1,
        "text": "The agreed day rate is GBP 750.\nPayment terms are 30 days.",
    },
    {
        "document_name": "invoice.pdf",
        "page_number": 2,
        "text": "Day rate charged: GBP 900. Customer acceptance is outstanding.",
    },
]


def _finding(
    *,
    quote: str,
    document_name: str = "invoice.pdf",
    page_number: int = 2,
    severity: str = "high",
    category: str = "pricing",
    summary: str = "Day rate charged: GBP 900.",
    finding_state: str | None = None,
) -> Discrepancy:
    return Discrepancy(
        category=category,  # type: ignore[arg-type]
        severity=severity,  # type: ignore[arg-type]
        summary=summary,
        financial_impact="GBP 150 per day",
        citations=[
            Citation(document_name=document_name, page_number=page_number, quote=quote)
        ],
        finding_state=finding_state,  # type: ignore[arg-type]
    )


def test_resolve_groq_models_honours_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GROQ_MODEL", raising=False)
    assert resolve_groq_models() == ("openai/gpt-oss-120b", "openai/gpt-oss-20b")
    monkeypatch.setenv("GROQ_MODEL", "openai/gpt-oss-20b")
    assert resolve_groq_models() == ("openai/gpt-oss-20b", None)
    monkeypatch.setenv("GROQ_MODEL", "custom-model")
    assert resolve_groq_models() == ("custom-model", "openai/gpt-oss-20b")


def test_router_falls_back_when_the_primary_model_is_missing() -> None:
    class _Missing(Exception):
        status_code = 404

    class _Model:
        def __init__(self, name: str, fail: bool) -> None:
            self.name = name
            self.fail = fail

        def invoke(self, _messages: Any) -> str:
            if self.fail:
                raise _Missing("model does not exist")
            return f"ok:{self.name}"

        def with_structured_output(self, _schema: Any) -> Any:
            return self

    router = GroqModelRouter(
        _Model("primary", fail=True),  # type: ignore[arg-type]
        _Model("fallback", fail=False),  # type: ignore[arg-type]
        "openai/gpt-oss-120b",
        "openai/gpt-oss-20b",
    )
    assert router.invoke([]) == "ok:fallback"
    assert router.used_fallback is True
    assert router.active_model == "openai/gpt-oss-20b"


def test_v1_audit_json_keeps_its_stored_score() -> None:
    legacy = AuditResponse.model_validate(
        {
            "audit_id": "aud_" + "ab" * 6,
            "status": "completed",
            "risk_score": 55,
            "discrepancies": [
                {
                    "category": "pricing",
                    "severity": "high",
                    "summary": "A v1 finding.",
                    "citations": [
                        {
                            "document_name": "invoice.pdf",
                            "page_number": 1,
                            "quote": "Day rate charged: GBP 900.",
                        }
                    ],
                    "verified": False,
                }
            ],
            "latency_ms": 12,
            "citation_verification_rate": 0.0,
            "documents_analysed": ["invoice.pdf"],
            "created_at": "2026-11-28T03:06:40Z",
        }
    )
    assert legacy.scoring_label is None
    assert legacy.confirmed_risk_score is None
    assert legacy.risk_score == 55
    assert legacy.discrepancies[0].finding_state is None
    assert legacy.discrepancies[0].verified is False
    assert normalise_text("  Day   RATE\ncharged ") == "day rate charged"
    assert normalise_text("supplier\u2019s rate") == "supplier's rate"


def test_citation_matches_only_the_named_page() -> None:
    quote = "Day rate charged: GBP 900."
    assert citation_is_supported(
        Citation(document_name="invoice.pdf", page_number=2, quote=quote),
        PAGES,
    )
    assert not citation_is_supported(
        Citation(document_name="invoice.pdf", page_number=1, quote=quote),
        PAGES,
    )
    assert not citation_is_supported(
        Citation(document_name="schedule.pdf", page_number=2, quote=quote),
        PAGES,
    )
    assert not citation_is_supported(
        Citation(document_name="invoice.pdf", page_number=2, quote="   "),
        PAGES,
    )


def test_risk_score_uses_severity_weights_and_caps_at_100() -> None:
    findings = [
        _finding(quote="Day rate charged: GBP 900.", severity="high", finding_state="verified"),
        _finding(quote="Day rate charged: GBP 900.", severity="medium", finding_state="verified"),
        _finding(quote="Day rate charged: GBP 900.", severity="low", finding_state="verified"),
    ]
    assert calculate_risk_score(findings[:1]) == 40
    assert calculate_risk_score(findings[1:2]) == 15
    assert calculate_risk_score(findings[2:]) == 5
    assert calculate_risk_score(findings) == 60
    assert calculate_risk_score(findings[:1] * 3) == 100
    assert calculate_risk_score(
        [_finding(quote="Day rate charged: GBP 900.", finding_state="unverified")]
    ) == 0
    assert calculate_risk_score(
        [_finding(quote="Day rate charged: GBP 900.", finding_state="review_confirmed")]
    ) == 0


def test_verifier_sets_flag_only_when_every_citation_matches() -> None:
    supported = _finding(quote="day   rate charged: GBP 900.")
    invented = _finding(quote="A fee of GBP 50,000 was waived.")
    mixed = Discrepancy(
        category="terms",
        severity="medium",
        summary="Acceptance is outstanding, but the second quote is invented.",
        citations=[
            Citation(
                document_name="invoice.pdf",
                page_number=2,
                quote="Customer acceptance is outstanding.",
            ),
            Citation(
                document_name="invoice.pdf",
                page_number=2,
                quote="This sentence is not on the page.",
            ),
        ],
    )
    verified, score = __import__("app.graph", fromlist=["verify_discrepancies"]).verify_discrepancies(
        PAGES,
        [supported.model_dump(), invented.model_dump(), mixed.model_dump(), {"category": "nope"}],
    )
    assert [item.verified for item in verified] == [False, False, False]
    assert [item.finding_state for item in verified] == ["unverified", "unverified", "unverified"]
    assert score == 0
    assert verified[0].citations[0].quote_on_page is True
    assert verified[1].citations[0].quote_on_page is False
    assert len(verified) == 3


def test_short_unrelated_and_wrong_citations_stay_unverified() -> None:
    from app.graph import verify_discrepancies

    short = _finding(quote="£900")
    unrelated = _finding(
        quote="Customer acceptance is outstanding.",
        summary="The hourly rate billed is £160.",
    )
    wrong_number = _finding(
        quote="Day rate charged: GBP 900.",
        summary="Day rate charged: GBP 50.",
    )
    wrong_document = _finding(
        quote="Day rate charged: GBP 900.",
        document_name="schedule.pdf",
        summary="Day rate charged: GBP 900.",
    )
    wrong_page = _finding(
        quote="Day rate charged: GBP 900.",
        page_number=1,
        summary="Day rate charged: GBP 900.",
    )
    checked, score = verify_discrepancies(
        PAGES,
        [
            item.model_dump()
            for item in (short, unrelated, wrong_number, wrong_document, wrong_page)
        ],
    )
    assert [item.finding_state for item in checked] == ["unverified"] * 5
    assert score == 0
    assert all(item.impact_confirmed is False for item in checked)


def test_json_fallback_parses_fenced_aliases_and_skips_invalid_items() -> None:
    payload = """
    Here is the review:
    ```json
    {"discrepancies":[
      {"category":"policy violation","severity":"critical","summary":"Rate exceeds the schedule.",
       "financial_impact":"","citations":[{"document":"invoice.pdf","page":2,"quote":"Day rate charged: GBP 900."}]},
      {"category":"made_up","severity":"high","summary":"Bad","citations":[]}
    ]}
    ```
    """
    parsed, skipped = parse_discrepancy_payload(payload)
    assert skipped == 1
    assert parsed[0].category == "policy_violation"
    assert parsed[0].severity == "high"
    assert parsed[0].financial_impact is None
    assert parsed[0].citations[0].document_name == "invoice.pdf"
    assert parsed[0].citations[0].page_number == 2
    assert parsed[0].verified is False


class _Message:
    def __init__(self, content: str) -> None:
        self.content = content


class _Structured:
    def __init__(self, outcome: Any) -> None:
        self.outcome = outcome

    def invoke(self, _messages: Any) -> Any:
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


class _FakeLLM:
    def __init__(self, structured: Any, plain: str = "") -> None:
        self.structured = structured
        self.plain = plain
        self.plain_calls = 0

    def invoke(self, _messages: Any) -> _Message:
        self.plain_calls += 1
        return _Message(self.plain)

    def with_structured_output(self, _schema: Any) -> _Structured:
        return _Structured(self.structured)


def test_auditor_uses_structured_output_when_it_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    finding = _finding(quote="Day rate charged: GBP 900.")
    monkeypatch.setattr(
        "app.graph.get_chat_model",
        lambda: _FakeLLM(finding),
    )
    state = auditor_node(
        {
            "pages": PAGES,
            "extracted_facts": "Invoice rate GBP 900 against a schedule rate of GBP 750.",
            "raw_discrepancies": [],
            "verified_discrepancies": [],
            "risk_score": 0,
            "status_log": ["Extractor: done."],
        }
    )
    assert state["raw_discrepancies"][0]["severity"] == "high"
    assert state["raw_discrepancies"][0]["verified"] is False
    assert state["status_log"][0] == "Extractor: done."
    assert "structured output" in state["status_log"][-1]


def test_auditor_falls_back_to_json_and_never_crashes(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = (
        '{"discrepancies":[{"category":"pricing","severity":"high",'
        '"summary":"Overcharge.","citations":[{"document_name":"invoice.pdf",'
        '"page_number":2,"quote":"Day rate charged: GBP 900."}]}]}'
    )
    fake = _FakeLLM(RuntimeError("schema rejected"), plain=raw)
    monkeypatch.setattr("app.graph.get_chat_model", lambda: fake)
    state = auditor_node(
        {
            "pages": PAGES,
            "extracted_facts": "Rates differ.",
            "raw_discrepancies": [],
            "verified_discrepancies": [],
            "risk_score": 0,
            "status_log": [],
        }
    )
    assert fake.plain_calls == 1
    assert state["raw_discrepancies"][0]["summary"] == "Overcharge."
    assert "Fell back to JSON parsing" in state["status_log"][0]

    broken = _FakeLLM(RuntimeError("schema rejected"), plain="this is not json")
    monkeypatch.setattr("app.graph.get_chat_model", lambda: broken)
    recovered = auditor_node(
        {
            "pages": PAGES,
            "extracted_facts": "Rates differ.",
            "raw_discrepancies": [],
            "verified_discrepancies": [],
            "risk_score": 0,
            "status_log": [],
        }
    )
    assert recovered["raw_discrepancies"] == []
    assert "No discrepancies were recorded" in recovered["status_log"][-1]


def test_extractor_skips_the_model_when_pages_are_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    def _forbid() -> None:
        raise AssertionError("The model should not be called for empty pages.")

    monkeypatch.setattr("app.graph.get_chat_model", _forbid)
    state = extractor_node(
        {
            "pages": [],
            "extracted_facts": "",
            "raw_discrepancies": [],
            "verified_discrepancies": [],
            "risk_score": 0,
            "status_log": [],
        }
    )
    assert state["extracted_facts"] == ""
    assert "nothing was sent to the model" in state["status_log"][-1]


def test_compiled_graph_order_and_pipeline_events(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.graph import audit_graph

    edges = {(edge.source, edge.target) for edge in audit_graph.get_graph().edges}
    assert ("__start__", "extractor") in edges
    assert ("extractor", "auditor") in edges
    assert ("auditor", "verifier") in edges
    assert ("verifier", "complete") in edges
    assert ("verifier", "review") in edges
    assert ("complete", "__end__") in edges
    assert ("review", "__end__") in edges

    finding = _finding(quote="Day rate charged: GBP 900.")

    class _PipelineLLM(_FakeLLM):
        def invoke(self, messages: Any) -> _Message:
            self.plain_calls += 1
            # The extractor is the only plain invoke on the success path.
            return _Message("Invoice day rate is GBP 900. Schedule day rate is GBP 750.")

    monkeypatch.setattr(
        "app.graph.get_chat_model",
        lambda: _PipelineLLM(finding),
    )

    async def _collect() -> tuple[list[dict[str, str]], AuditPipelineRun]:
        run = run_audit_pipeline(PAGES, AuditScope(new_audit_id()))
        events = [event async for event in run]
        return events, run

    events, run = asyncio.run(_collect())
    assert [event["step"] for event in events][:3] == ["extractor", "auditor", "verifier"]
    assert events[-1]["step"] in {"review", "complete"}
    assert all(set(event) == {"step", "message"} for event in events)
    assert run.state is not None
    assert "GBP 900" in run.state["extracted_facts"]
    assert run.state["verified_discrepancies"][0].verified is False
    assert run.state["risk_score"] == 0
    assert run.state["status_log"][0].startswith("Extractor:")
    assert run.state["status_log"][-1].startswith("Workflow:")

    verifier = verifier_node(
        {
            "pages": PAGES,
            "extracted_facts": "",
            "raw_discrepancies": [finding.model_dump()],
            "verified_discrepancies": [],
            "risk_score": 0,
            "status_log": [],
        }
    )
    assert verifier["risk_score"] == 0
    assert verifier["verified_discrepancies"][0].verified is False
