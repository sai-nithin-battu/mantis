"""Exercise a local demo process with Azure Container Apps proxy headers.

This is the local proxy simulation. It sends the container hostname and the
probe host headers that the ingress supplies. It is not the public HTTPS
deployment check. Use scripts/v2_azure_public_smoke.py against the public URL.

The base URL is the only argument. CONTAINER_APP_HOSTNAME must already be set
in the isolated process under test. This script does not start Docker and does
not set that variable on the machine that runs the check, except when the
caller has already isolated it.
"""

from __future__ import annotations

import json
import os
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
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers), exc.read()


def _multipart(files: list[tuple[str, bytes]]) -> tuple[bytes, str]:
    boundary = "mantis-azure-boundary"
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
    if len(sys.argv) not in {2, 3}:
        raise SystemExit("usage: python scripts/v2_azure_smoke.py http://127.0.0.1:PORT [hostname]")
    base = sys.argv[1].rstrip("/")
    parsed = urlparse(base)
    if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise SystemExit(
            "local Azure proxy simulation accepts only an HTTP loopback URL; "
            "use scripts/v2_azure_public_smoke.py for the public HTTPS deployment"
        )
    host = sys.argv[2] if len(sys.argv) == 3 else (os.getenv("CONTAINER_APP_HOSTNAME") or "")
    if not host:
        raise SystemExit("Azure smoke test requires the simulated container app hostname")

    status, _headers, raw = _request(f"{base}/health", headers={"Host": host})
    health = json.loads(raw)
    if status != 200 or health.get("status") != "ok" or health.get("exposure") != "demo":
        raise SystemExit(f"health {status} {raw!r}")

    status, _headers, raw = _request(f"{base}/health", headers={"Host": "10.0.0.12"})
    _expect(status, 200, "probe ip host", raw)
    status, _headers, raw = _request(f"{base}/health", headers={"Host": "127.0.0.1"})
    _expect(status, 200, "probe loopback host", raw)
    status, _headers, raw = _request(f"{base}/health/operations", headers={"Host": "10.0.0.12"})
    _expect(status, 200, "operations probe host", raw)
    operations = json.loads(raw)
    if operations.get("live_inference") not in {False, None} and operations.get("live_inference") is not False:
        if operations.get("live_inference") is True:
            raise SystemExit(f"live inference is on: {operations!r}")

    status, _headers, raw = _request(f"{base}/health", headers={"Host": "evil.example"})
    _expect(status, 400, "invalid hostname", raw)
    status, _headers, raw = _request(f"{base}/api/metrics", headers={"Host": "10.0.0.12"})
    _expect(status, 400, "ip host on api", raw)

    status, _headers, raw = _request(
        f"{base}/api/metrics",
        headers={
            "Host": host,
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
        headers={"Host": host, "Origin": f"https://{host}"},
        method="POST",
    )
    _expect(status, 201, "sample", raw)
    sample = json.loads(raw)
    if sample.get("execution_mode") != "offline":
        raise SystemExit(f"sample mode {sample.get('execution_mode')}")
    if sample.get("citation_verification_rate") != 1.0:
        raise SystemExit(f"citation rate {sample.get('citation_verification_rate')}")
    amounts = []
    for item in sample.get("discrepancies") or []:
        calculation = item.get("calculation") if isinstance(item, dict) else None
        if isinstance(calculation, dict) and isinstance(calculation.get("amount"), str):
            amounts.append(calculation["amount"])
    for expected in ("4500.00", "1800.00", "7900.00"):
        if expected not in amounts:
            raise SystemExit(f"missing amount {expected} in {amounts}")
    first_id = sample.get("audit_id")

    files = [(name, (_ROOT / "sample_docs" / name).read_bytes()) for name in _SAMPLES]
    payload, content_type = _multipart(files)
    status, _headers, raw = _request(
        f"{base}/api/audit",
        data=payload,
        headers={"Host": host, "Origin": f"https://{host}", "Content-Type": content_type},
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
            "Host": host,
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
        headers={"Host": host, "Origin": f"https://{host}", "Content-Type": content_type},
        method="POST",
    )
    _expect(status, 413, "oversized pdf", raw)

    status, _headers, raw = _request(f"{base}/api/audits", headers={"Host": host})
    _expect(status, 401, "audits", raw)
    status, _headers, raw = _request(f"{base}/docs", headers={"Host": host})
    _expect(status, 404, "docs", raw)
    status, _headers, raw = _request(
        f"{base}/api/jobs",
        data=b"",
        headers={"Host": host},
        method="POST",
    )
    _expect(status, 401, "jobs", raw)

    limited = 0
    for _ in range(40):
        status, _headers, raw = _request(f"{base}/api/metrics", headers={"Host": host, "Origin": f"https://{host}"})
        if status == 429:
            limited = 1
            break
        if status != 200:
            raise SystemExit(f"metrics {status} {raw[:120]!r}")
    if limited != 1:
        raise SystemExit("rate limit did not return HTTP 429")
    print("v2 azure smoke passed")


if __name__ == "__main__":
    main()
