"""Local Azure proxy simulation stays separate from the public HTTPS check."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]


def test_local_azure_smoke_refuses_a_public_https_url() -> None:
    result = subprocess.run(
        [
            sys.executable,
            str(_ROOT / "scripts" / "v2_azure_smoke.py"),
            "https://mantis-v2.example.germanywestcentral.azurecontainerapps.io",
            "mantis-v2.example.germanywestcentral.azurecontainerapps.io",
        ],
        cwd=_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "local Azure proxy simulation" in result.stderr or "local Azure proxy simulation" in result.stdout


def test_public_azure_smoke_refuses_a_loopback_http_url() -> None:
    result = subprocess.run(
        [
            sys.executable,
            str(_ROOT / "scripts" / "v2_azure_public_smoke.py"),
            "http://127.0.0.1:8000",
        ],
        cwd=_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "HTTPS" in result.stderr or "HTTPS" in result.stdout


def test_local_azure_smoke_keeps_probe_host_checks() -> None:
    source = (_ROOT / "scripts" / "v2_azure_smoke.py").read_text(encoding="utf-8")
    assert 'headers={"Host": "10.0.0.12"}' in source
    assert 'headers={"Host": "evil.example"}' in source
    public = (_ROOT / "scripts" / "v2_azure_public_smoke.py").read_text(encoding="utf-8")
    assert "10.0.0.12" not in public
    assert "evil.example" in public
