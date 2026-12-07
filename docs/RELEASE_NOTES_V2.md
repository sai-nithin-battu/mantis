# Mantis v2 local engineering preview

These notes describe `develop/v2.0`. They are not a published GitHub release. The application version is `2.0.0-preview.1`. No tag was created. Human review is postponed, so evaluation figures stay provisional.

## What changed since v1.0.0

v1.0.0 remains commit `d22cd4cc3071baac235c48611629ee747faa997a`.

- Audit-scoped retrieval and closed-rule citation checks.
- Decimal confirmation of monetary discrepancies, with review when the evidence conflicts or the quantity is missing.
- A persistent job API, a single worker, lease fencing, and idempotency hashes.
- Alembic revisions for the job database.
- A LangGraph route for insufficient text, conflicts, and review. Review rows do not verify findings.
- A stdio MCP server for one authorised audit.
- A model gateway that defaults to the offline rules reviewer.
- JSON logs and in-memory traces.
- An unsigned 48-case dataset, a development score, and software gates. The held-out split was not run.
- A published image, a GitHub Actions run of this workflow, and an applied Azure deployment. The image and Terraform validate ran locally.

## How to run the preview

Install from `requirements-dev.txt`. Prepare the FastEmbed cache described in `docs/DEPENDENCIES.md`. Export `HF_HUB_OFFLINE=1` and `FASTEMBED_CACHE_PATH`. Start `python -m app.serve` and, for jobs, `python -m app.persistence.worker`.

## What this preview does not include

A hosted-model quality score, a human-signed dataset, a published image, a GitHub Actions run of this workflow, or a cloud deployment. The image and PostgreSQL 16 were exercised locally. pgvector and Azure were not.

## Measured on this machine

Python 3.12.3. Full local suite 204 passed, 1 skipped. Gates passed. Development F1 20/27 on unsigned labels. Dense retrieval precision@1 1.000 on 19 scored queries, with 5/5 false hits when no clause was relevant.

`BENCHMARKS.md` is unchanged and is not a v2 result.
