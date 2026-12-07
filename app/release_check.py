"""Static checks for deployment files. This does not build an image or apply Terraform."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    errors: list[str] = []
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    entrypoint = (ROOT / "docker" / "entrypoint.sh").read_text(encoding="utf-8")
    if "runuser --user mantis" not in entrypoint:
        errors.append("The entrypoint does not drop to the mantis user")
    if "requirements.lock" not in dockerfile:
        errors.append("Dockerfile does not install requirements.lock")
    if "HF_HUB_OFFLINE=1" not in dockerfile:
        errors.append("Dockerfile does not keep the embedding download off")
    if ".env" in dockerfile and "COPY .env" in dockerfile:
        errors.append("Dockerfile copies an env file")
    ignore = (ROOT / ".dockerignore").read_text(encoding="utf-8")
    for token in (".env", ".git", "*.sqlite", "tests"):
        if token not in ignore:
            errors.append(f".dockerignore is missing {token}")
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    if "127.0.0.1:8000:8000" not in compose:
        errors.append("Compose does not bind the API to loopback")
    if compose.count("mantis-data:/data") < 2:
        errors.append("The API and worker do not share the data volume")
    if "MANTIS_LIVE_INFERENCE" in compose:
        errors.append("Compose must leave hosted inference unset")
    if "MANTIS_API_TOKEN:?" not in compose and "MANTIS_API_TOKEN:?" not in compose.replace(" ", ""):
        if "${MANTIS_API_TOKEN:?" not in compose:
            errors.append("Compose does not require an external API token")
    workflow = json.loads((ROOT / "automation" / "n8n" / "mantis-audit.json").read_text(encoding="utf-8"))
    if workflow.get("meta", {}).get("executed") is not False:
        errors.append("The n8n file must say it was not executed")
    rendered = json.dumps(workflow)
    for secret in ("sk-", "gsk_", "BEGIN PRIVATE"):
        if secret in rendered:
            errors.append("The n8n file contains a secret marker")
    terraform = (ROOT / "infra" / "terraform" / "main.tf").read_text(encoding="utf-8")
    variables = (ROOT / "infra" / "terraform" / "variables.tf").read_text(encoding="utf-8")
    if "aws_" in terraform:
        errors.append("The active Terraform file still declares AWS resources")
    if "not a working deployment" not in terraform:
        errors.append("Terraform must say the sketch is not a working deployment")
    if "enable_resources" not in terraform or "enable_resources" not in variables:
        errors.append("Azure resources are not behind enable_resources")
    if "default     = false" not in variables and "default = false" not in variables:
        errors.append("enable_resources must default to false")
    if errors:
        for item in errors:
            print(item, file=sys.stderr)
        return 1
    print("deployment files passed static checks")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
