"""Exercise a running V2 demo process. The base URL is the only argument.

The process must already be listening with MANTIS_EXPOSURE=demo, lexical
retrieval, and hosted inference off. This script does not start Docker.
"""

from __future__ import annotations

import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

_DECIMAL = re.compile(r"^\d+\.\d{2}$")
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
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers), exc.read()


def _multipart(files: list[tuple[str, bytes]]) -> tuple[bytes, str]:
    boundary = "mantis-smoke-boundary"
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


def _amounts(body: dict[str, object]) -> list[str]:
    found: list[str] = []
    items = body.get("discrepancies")
    if not isinstance(items, list):
        return found
    for item in items:
        if not isinstance(item, dict):
            continue
        calculation = item.get("calculation")
        if not isinstance(calculation, dict):
            continue
        amount = calculation.get("amount")
        if isinstance(amount, str):
            found.append(amount)
    return found


def _assert_sample(body: dict[str, object]) -> None:
    if body.get("status") != "completed":
        raise SystemExit(f"sample status {body.get('status')}")
    if body.get("execution_mode") != "offline":
        raise SystemExit(f"sample mode {body.get('execution_mode')}")
    if body.get("citation_verification_rate") != 1.0:
        raise SystemExit(f"sample citation rate {body.get('citation_verification_rate')}")
    if body.get("financial_total_status") != "review" or body.get("confirmed_financial_total") is not None:
        raise SystemExit(
            "sample total "
            f"{body.get('financial_total_status')} {body.get('confirmed_financial_total')}"
        )
    reason = str(body.get("financial_total_reason") or "")
    if "overlap" not in reason.casefold():
        raise SystemExit(f"sample total reason {reason}")
    amounts = _amounts(body)
    if any(not _DECIMAL.fullmatch(amount) for amount in amounts):
        raise SystemExit(f"non-decimal amounts {amounts}")
    for expected in ("4500.00", "1800.00", "7900.00"):
        if expected not in amounts:
            raise SystemExit(f"missing confirmed amount {expected} in {amounts}")


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: python scripts/v2_demo_smoke.py http://127.0.0.1:PORT")
    base = sys.argv[1].rstrip("/")
    status, _headers, raw = _request(f"{base}/health")
    health = json.loads(raw)
    if status != 200 or health.get("status") != "ok" or health.get("exposure") != "demo":
        raise SystemExit(f"health {status} {raw!r}")

    status, _headers, raw = _request(f"{base}/api/audit/sample", data=b"", method="POST")
    if status != 201:
        raise SystemExit(f"sample {status} {raw[:300]!r}")
    _assert_sample(json.loads(raw))

    files = [(name, (_ROOT / "sample_docs" / name).read_bytes()) for name in _SAMPLES]
    payload, content_type = _multipart(files)
    status, _headers, raw = _request(
        f"{base}/api/audit",
        data=payload,
        headers={"Content-Type": content_type},
        method="POST",
    )
    if status != 201:
        raise SystemExit(f"upload {status} {raw[:300]!r}")
    uploaded = json.loads(raw)
    if uploaded.get("status") != "completed" or uploaded.get("citation_verification_rate") != 1.0:
        raise SystemExit(
            f"upload result {uploaded.get('status')} {uploaded.get('citation_verification_rate')}"
        )
    _assert_sample(uploaded)

    status, _headers, raw = _request(
        f"{base}/api/audit",
        data=_multipart([("notes.pdf", b"not a pdf")])[0],
        headers={"Content-Type": _multipart([("notes.pdf", b"not a pdf")])[1]},
        method="POST",
    )
    if status != 400:
        raise SystemExit(f"invalid pdf {status} {raw[:200]!r}")

    oversized = b"%PDF-" + (b"0" * (8 * 1024 * 1024))
    body, content_type = _multipart([("big.pdf", oversized)])
    status, _headers, raw = _request(
        f"{base}/api/audit",
        data=body,
        headers={"Content-Type": content_type},
        method="POST",
    )
    if status != 413:
        raise SystemExit(f"oversized pdf {status} {raw[:200]!r}")

    status, _headers, _raw = _request(f"{base}/api/audits")
    if status != 401:
        raise SystemExit(f"audits {status}")
    status, _headers, _raw = _request(f"{base}/docs")
    if status != 404:
        raise SystemExit(f"docs {status}")
    status, _headers, _raw = _request(f"{base}/api/jobs", data=b"", method="POST")
    if status != 401:
        raise SystemExit(f"jobs {status}")

    limited = 0
    for _ in range(40):
        status, _headers, _raw = _request(f"{base}/api/metrics")
        if status == 429:
            limited += 1
            break
        if status != 200:
            raise SystemExit(f"metrics {status}")
    if limited != 1:
        raise SystemExit("rate limit did not return HTTP 429")
    print("v2 demo smoke passed")


if __name__ == "__main__":
    main()
