"""Enforce the image security policy against a Trivy JSON report.

Every HIGH and CRITICAL finding is printed, including unfixed findings.
Publication stays blocked while any CRITICAL finding remains, while any
secret finding remains, or while a HIGH finding has no unexpired human
approval for that CVE and package. This script does not suppress CVEs.
"""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path


def _findings(report: dict[str, object]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for result in report.get("Results") or []:
        if not isinstance(result, dict):
            continue
        target = str(result.get("Target") or "")
        klass = str(result.get("Class") or "")
        for vuln in result.get("Vulnerabilities") or []:
            if not isinstance(vuln, dict):
                continue
            severity = str(vuln.get("Severity") or "").upper()
            if severity not in {"HIGH", "CRITICAL"}:
                continue
            rows.append(
                {
                    "target": target,
                    "class": klass,
                    "id": str(vuln.get("VulnerabilityID") or ""),
                    "pkg": str(vuln.get("PkgName") or ""),
                    "installed": str(vuln.get("InstalledVersion") or ""),
                    "fixed": str(vuln.get("FixedVersion") or ""),
                    "status": str(vuln.get("Status") or ""),
                    "severity": severity,
                }
            )
        for secret in result.get("Secrets") or []:
            if isinstance(secret, dict):
                rows.append(
                    {
                        "target": target,
                        "class": "secret",
                        "id": str(secret.get("RuleID") or "secret"),
                        "pkg": str(secret.get("Title") or "secret"),
                        "installed": "",
                        "fixed": "",
                        "status": "secret",
                        "severity": str(secret.get("Severity") or "HIGH").upper(),
                    }
                )
    return rows


def _approvals(path: Path) -> dict[tuple[str, str], date]:
    if not path.is_file():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    approved: dict[tuple[str, str], date] = {}
    for item in payload.get("approvals") or []:
        if not isinstance(item, dict):
            continue
        if item.get("decision") != "approved":
            continue
        expiry = date.fromisoformat(str(item.get("expires")))
        approved[(str(item.get("id")), str(item.get("package")))] = expiry
    return approved


def main() -> int:
    if len(sys.argv) not in {2, 3}:
        print("usage: python scripts/enforce_image_policy.py trivy.json [approval.json]", file=sys.stderr)
        return 2
    report = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    approval_path = Path(sys.argv[2]) if len(sys.argv) == 3 else Path("security/residual-risk-approval.json")
    approvals = _approvals(approval_path)
    today = date.today()
    rows = _findings(report)
    unique = {(row["id"], row["pkg"], row["severity"], row["status"], row["fixed"]) for row in rows}
    print(f"HIGH and CRITICAL findings: {len(rows)} raw, {len(unique)} unique CVE/package/severity rows")
    blocked = 0
    secrets = 0
    for row in rows:
        fixed = row["fixed"] or "none"
        print(
            f"{row['severity']} {row['id']} package={row['pkg']} "
            f"installed={row['installed'] or '-'} fixed={fixed} status={row['status']} class={row['class']}"
        )
        if row["class"] == "secret":
            secrets += 1
            blocked += 1
            continue
        if row["severity"] == "CRITICAL":
            blocked += 1
            continue
        if row["fixed"]:
            blocked += 1
            continue
        expiry = approvals.get((row["id"], row["pkg"]))
        if expiry is None or expiry < today:
            blocked += 1
    if not rows:
        print("No HIGH or CRITICAL findings were present in the report.")
        return 0
    if blocked:
        print(
            f"Security policy blocked publication: {blocked} finding(s) violate the policy "
            "or still need unexpired human approval. Residual risk was not accepted automatically.",
            file=sys.stderr,
        )
        if secrets:
            print(f"Secret findings: {secrets}", file=sys.stderr)
        return 1
    print("Every remaining HIGH finding has an unexpired human approval.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
