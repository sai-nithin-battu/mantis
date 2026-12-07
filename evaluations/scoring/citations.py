"""Citation and claim measurements, kept apart.

Existence asks whether the quoted text is on the cited page. Attribution asks
whether that page is the labelled source. Relevance asks whether the quote is
the labelled quote for that field. Claim correctness uses the labelled fields,
not the production verifier.

When the case has no ``page_quotes`` map, existence and relevance are marked
``requires_human_review`` and left out of the rates.
"""

from __future__ import annotations

from typing import Any

from evaluations.scoring.classification import claim_should_be_accepted
from evaluations.scoring.matching import match_findings
from evaluations.scoring.rates import Ratio


def _page_has_quote(case: dict[str, Any], document_name: str, page_number: int, quote: str) -> bool | None:
    pages = case.get("page_quotes")
    if not isinstance(pages, dict):
        return None
    document = pages.get(document_name)
    if not isinstance(document, dict):
        return False
    quotes = document.get(str(page_number)) or document.get(page_number) or []
    return quote in quotes


def _evidence_for_field(case: dict[str, Any], field: str) -> list[dict[str, Any]]:
    return [item for item in case.get("expected_evidence") or [] if item.get("field") == field]


def score_citations(
    cases: list[dict[str, Any]],
    predictions: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Score citations on predicted findings. Unlabelled pages need a person."""
    existence_hit = 0
    existence_seen = 0
    existence_review = 0
    document_hit = 0
    document_seen = 0
    page_hit = 0
    page_seen = 0
    relevance_hit = 0
    relevance_seen = 0
    relevance_review = 0
    claim_hit = 0
    claim_seen = 0
    closed_hit = 0
    closed_seen = 0
    legitimate_hit = 0
    legitimate_seen = 0
    unsupported_hit = 0
    unsupported_seen = 0

    for case in cases:
        predicted_case = predictions.get(str(case["case_id"]), {})
        predicted = list(predicted_case.get("findings") or [])
        matched = match_findings(list(case.get("expected_findings") or []), predicted)
        pair_by_id = {str(prediction["prediction_id"]): label for label, prediction in matched["pairs"]}
        for prediction in predicted:
            label = pair_by_id.get(str(prediction["prediction_id"]))
            claim_seen += 1
            if label is not None:
                claim_hit += 1
            accepted = bool(prediction.get("claim_accepted"))
            if label is not None:
                closed_seen += 1
                if accepted == bool((label.get("outcomes") or {}).get("closed_rule_supports_claim")):
                    closed_hit += 1
                if claim_should_be_accepted(label):
                    legitimate_seen += 1
                    if accepted:
                        legitimate_hit += 1
            if accepted:
                unsupported_seen += 1
                closed = None if label is None else (label.get("outcomes") or {}).get("closed_rule_supports_claim")
                if label is None or closed is not True:
                    unsupported_hit += 1
            for citation in prediction.get("citations") or []:
                quote = str(citation.get("quote", ""))
                document_name = str(citation.get("document_name", ""))
                page_number = int(citation.get("page_number", 0))
                present = _page_has_quote(case, document_name, page_number, quote)
                if present is None:
                    existence_review += 1
                else:
                    existence_seen += 1
                    if present:
                        existence_hit += 1
                field = citation.get("field")
                evidence = _evidence_for_field(case, str(field)) if field else []
                if not evidence:
                    relevance_review += 1
                    continue
                document_seen += 1
                page_seen += 1
                if any(item.get("document_name") == document_name for item in evidence):
                    document_hit += 1
                if any(int(item.get("page_number", -1)) == page_number for item in evidence):
                    page_hit += 1
                exact = [
                    item for item in evidence
                    if item.get("document_name") == document_name
                    and int(item.get("page_number", -1)) == page_number
                    and item.get("quote") == quote
                ]
                if exact:
                    relevance_seen += 1
                    relevance_hit += 1
                elif any(item.get("quote") == quote for item in evidence):
                    relevance_seen += 1
                else:
                    relevance_review += 1

    return {
        "citation_existence": Ratio(existence_hit, existence_seen).as_dict(),
        "citation_existence_requires_human_review": existence_review,
        "document_attribution": Ratio(document_hit, document_seen).as_dict(),
        "page_attribution": Ratio(page_hit, page_seen).as_dict(),
        "evidence_relevance": Ratio(relevance_hit, relevance_seen).as_dict(),
        "evidence_relevance_requires_human_review": relevance_review,
        "claim_correctness": Ratio(claim_hit, claim_seen).as_dict(),
        "closed_rule_outcome": Ratio(closed_hit, closed_seen).as_dict(),
        "legitimate_claim_acceptance": Ratio(legitimate_hit, legitimate_seen).as_dict(),
        "unsupported_claim_acceptance": Ratio(unsupported_hit, unsupported_seen).as_dict(),
    }
