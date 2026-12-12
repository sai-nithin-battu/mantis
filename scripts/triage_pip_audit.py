"""Print every pip-audit finding and fail if any advisory is present.

An unfixed advisory is not a clean result. Public deployment stays blocked
until the package is absent from the runtime set or a patched release exists.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path


def main() -> int:
    payload = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    dependencies = payload.get("dependencies", payload if isinstance(payload, list) else [])
    fixable = 0
    reported = 0
    for dep in dependencies:
        vulns = dep.get("vulns") or []
        if not vulns:
            continue
        name = dep.get("name")
        version = dep.get("version")
        for vuln in vulns:
            reported += 1
            fixes = vuln.get("fix_versions") or []
            if fixes:
                fixable += 1
            print(
                f"{name} {version} {vuln.get('id')} "
                f"fix_versions={fixes or 'none'}"
            )
    if reported == 0:
        print("pip-audit reported no known vulnerabilities in the lock file")
        return 0
    print(f"{reported} advisory(ies), {fixable} with a fixed release")
    print(
        "These advisories are reported and are not ignored. "
        "They do not fail the functional, PostgreSQL, or image jobs. See SECURITY.md.",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
