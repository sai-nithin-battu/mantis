"""The desk label for an approval-threshold amount is not a VAT label."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app

_PAGE = Path(__file__).resolve().parents[1] / "app" / "static" / "index.html"


def test_approval_threshold_label_is_not_calculated_vat() -> None:
    page = _PAGE.read_text(encoding="utf-8")
    assert 'calc.calculation_type === "spending_limit"' in page
    assert "Approval threshold exceedance:" in page
    assert "spending-limit exception, not a confirmed financial loss" in page
    assert 'calc.calculation_type === "vat"' in page
    assert "Calculated VAT:" in page
    information_block = page.split('calc.effect === "information"', 1)[1].split(
        'calc.effect === "no_difference"', 1
    )[0]
    assert "Approval threshold exceedance:" in information_block
    assert information_block.index('calculation_type === "vat"') < information_block.index(
        "Calculated VAT:"
    )
    assert information_block.index('calculation_type === "spending_limit"') < information_block.index(
        "Approval threshold exceedance:"
    )


def test_sample_audit_keeps_the_approval_threshold_as_information() -> None:
    with TestClient(app) as client:
        response = client.post("/api/audit/sample")
    assert response.status_code == 201, response.text
    body = response.json()
    matches = [
        item
        for item in body["discrepancies"]
        if isinstance(item.get("calculation"), dict) and item["calculation"].get("amount") == "7900.00"
    ]
    assert len(matches) == 1
    finding = matches[0]
    calculation = finding["calculation"]
    assert calculation["calculation_type"] == "spending_limit"
    assert calculation["effect"] == "information"
    assert calculation["status"] == "confirmed"
    assert finding["impact_confirmed"] is False
    assert body["financial_total_status"] == "review"
    assert body["confirmed_financial_total"] is None
    confirmed = [
        item["calculation"]["amount"]
        for item in body["discrepancies"]
        if isinstance(item.get("calculation"), dict)
        and item.get("impact_confirmed") is True
        and item["calculation"].get("amount")
    ]
    assert "4500.00" in confirmed
    assert "1800.00" in confirmed
    assert "7900.00" not in confirmed
