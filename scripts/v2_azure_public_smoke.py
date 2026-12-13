"""Exercise the public HTTPS Azure deployment.

This check uses the public hostname supplied by the URL. It does not send the
probe Host headers used by the local proxy simulation. Hostname security is
still checked: an unknown host is refused, and forwarded headers do not
replace the public host.
"""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

_ROOT = Path(__file__).resolve().parents[1]
_SAMPLES = (
    "invoice_q3.pdf",
    "vendor_contract.pdf",
    "procurement_policy.pdf",
)


def _request(
    url: str,
    *,
    data: bytes | None = None,
    headers: dict[str, str] | None = None,
    method: str | None = None,
) -> tuple[int, dict[str, str], bytes]:
    request = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers), exc.read()


def _multipart(files: list[tuple[str, bytes]]) -> tuple[bytes, str]:
    boundary = "mantis-azure-public-boundary"
    chunks: list[bytes] = []
    for name, payload in files:
        chunks.append(
            (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="files"; filename="{name}"\r\n'
                "Content-Type: application/pdf\r\n\r\n"
            ).encode()
            + payload
            + b"\r\n"
        )
    chunks.append(f"--{boundary}--\r\n".encode())
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def _expect(status: int, expected: int, label: str, raw: bytes) -> None:
    if status != expected:
        raise SystemExit(f"{label} {status} {raw[:240]!r}")


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: python scripts/v2_azure_public_smoke.py https://PUBLIC_HOST")
    base = sys.argv[1].rstrip("/")
    parsed = urlparse(base)
    if parsed.scheme != "https" or not parsed.hostname or parsed.hostname in {"127.0.0.1", "localhost"}:
        raise SystemExit("public Azure smoke test requires an HTTPS deployment URL")
    host = parsed.hostname

    status, _headers, raw = _request(f"{base}/health")
    health = json.loads(raw)
    if status != 200 or health.get("status") != "ok" or health.get("exposure") != "demo":
        raise SystemExit(f"health {status} {raw!r}")

    status, _headers, raw = _request(f"{base}/health/operations")
    _expect(status, 200, "operations", raw)
    operations = json.loads(raw)
    if operations.get("live_inference") is not False or operations.get("execution_mode") != "offline":
        raise SystemExit(f"operations {operations!r}")

    status, _headers, raw = _request(f"{base}/health", headers={"Host": "evil.example"})
    if status not in {400, 404}:
        raise SystemExit(f"invalid hostname {status} {raw[:240]!r}")

    status, _headers, raw = _request(
        f"{base}/api/metrics",
        headers={
            "Origin": f"https://{host}",
            "X-Forwarded-Proto": "http",
            "X-Forwarded-Host": "evil.example",
            "Forwarded": "proto=http;host=evil.example",
        },
    )
    _expect(status, 200, "forwarded header spoof", raw)

    status, _headers, raw = _request(
        f"{base}/api/audit/sample",
        data=b"",
        headers={"Origin": f"https://{host}"},
        method="POST",
    )
    _expect(status, 201, "sample", raw)
    sample = json.loads(raw)
    if sample.get("execution_mode") != "offline":
        raise SystemExit(f"sample mode {sample.get('execution_mode')}")
    if sample.get("citation_verification_rate") != 1.0:
        raise SystemExit(f"citation rate {sample.get('citation_verification_rate')}")
    amounts = []
    threshold = None
    for item in sample.get("discrepancies") or []:
        calculation = item.get("calculation") if isinstance(item, dict) else None
        if isinstance(calculation, dict) and isinstance(calculation.get("amount"), str):
            amounts.append(calculation["amount"])
            if calculation.get("amount") == "7900.00":
                threshold = (item, calculation)
    for expected in ("4500.00", "1800.00", "7900.00"):
        if expected not in amounts:
            raise SystemExit(f"missing amount {expected} in {amounts}")
    if threshold is None:
        raise SystemExit("approval threshold amount missing")
    finding, calculation = threshold
    if calculation.get("calculation_type") != "spending_limit" or calculation.get("effect") != "information":
        raise SystemExit(f"approval threshold classification {calculation!r}")
    if finding.get("impact_confirmed") is not False:
        raise SystemExit("approval threshold was treated as a confirmed loss")
    if sample.get("financial_total_status") != "review" or sample.get("confirmed_financial_total") is not None:
        raise SystemExit("approval threshold total was not withheld")
    first_id = sample.get("audit_id")

    files = [(name, (_ROOT / "sample_docs" / name).read_bytes()) for name in _SAMPLES]
    payload, content_type = _multipart(files)
    status, _headers, raw = _request(
        f"{base}/api/audit",
        data=payload,
        headers={"Origin": f"https://{host}", "Content-Type": content_type},
        method="POST",
    )
    _expect(status, 201, "upload", raw)
    uploaded = json.loads(raw)
    if uploaded.get("audit_id") == first_id:
        raise SystemExit("audit ids were not isolated")
    if uploaded.get("citation_verification_rate") != 1.0:
        raise SystemExit("upload citation rate")

    status, _headers, raw = _request(
        f"{base}/api/audit",
        data=_multipart([("notes.pdf", b"not a pdf")])[0],
        headers={
            "Origin": f"https://{host}",
            "Content-Type": _multipart([("notes.pdf", b"not a pdf")])[1],
        },
        method="POST",
    )
    _expect(status, 400, "invalid pdf", raw)

    oversized = b"%PDF-" + (b"0" * (8 * 1024 * 1024))
    body, content_type = _multipart([("big.pdf", oversized)])
    status, _headers, raw = _request(
        f"{base}/api/audit",
        data=body,
        headers={"Origin": f"https://{host}", "Content-Type": content_type},
        method="POST",
    )
    _expect(status, 413, "oversized pdf", raw)

    status, _headers, raw = _request(f"{base}/api/audits", headers={"Origin": f"https://{host}"})
    _expect(status, 401, "audits", raw)
    status, _headers, raw = _request(f"{base}/docs")
    _expect(status, 404, "docs", raw)
    status, _headers, raw = _request(
        f"{base}/api/jobs",
        data=b"",
        headers={"Origin": f"https://{host}"},
        method="POST",
    )
    _expect(status, 401, "jobs", raw)

    status, _headers, raw = _request(f"{base}/")
    _expect(status, 200, "desk", raw)
    page = raw.decode("utf-8", "replace")
    if "Approval threshold exceedance:" not in page:
        raise SystemExit("desk does not label an approval threshold exceedance")
    if 'calc.calculation_type === "spending_limit"' not in page:
        raise SystemExit("desk label is not tied to the spending-limit classification")

    limited = 0
    for _ in range(40):
        status, _headers, raw = _request(
            f"{base}/api/metrics",
            headers={"Origin": f"https://{host}"},
        )
        if status == 429:
            limited = 1
            break
        if status != 200:
            raise SystemExit(f"metrics {status} {raw[:120]!r}")
    if limited != 1:
        raise SystemExit("rate limit did not return HTTP 429")
    print("v2 azure public smoke passed")


if __name__ == "__main__":
    main()
