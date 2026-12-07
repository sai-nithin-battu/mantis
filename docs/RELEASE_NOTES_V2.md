# Mantis v2 local engineering preview

These notes describe the engineering preview `2.0.0-preview.1`. Human review is postponed, so evaluation figures stay provisional. This is not a production release.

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

## How to run the preview

Install from `requirements-dev.txt`. Prepare the FastEmbed cache described in `docs/DEPENDENCIES.md`. Export `HF_HUB_OFFLINE=1` and `FASTEMBED_CACHE_PATH`. Start `python -m app.serve` and, for jobs, `python -m app.persistence.worker`.

## What this preview does not include

A hosted-model quality score, a human-signed dataset, a published container image, or a cloud deployment. pgvector is not connected. Azure was validated and not applied.

## Measured results

Local Python 3.12.3, with the FastEmbed cache present: 206 passed, 3 skipped. The three skips are the PostgreSQL tests when `MANTIS_POSTGRES_TEST_URL` is unset. With that URL set, the PostgreSQL job-store tests passed, including backup restore. Gates passed, including the dense-retrieval gate.

GitHub Actions on Python 3.11 and 3.12, run 47736442583: offline tests **180 passed, 3 skipped, 26 deselected**. The deselected tests are the embedding marker. Embedding pytest was **not executed**. The runner printed `INTEGRATION PREREQUISITE UNAVAILABLE` and did not download weights. That is not a retrieval pass. The PostgreSQL job **passed 1 and deselected 1** (the dump restore). The image build passed and was not published. On Python 3.11 the arithmetic, injection, and upload gates passed. The dense-retrieval gate was recorded non-blocking because the cache was absent.

Development F1 20/27 is on unsigned labels. Dense retrieval precision@1 1.000 on 19 scored queries, with 5/5 false hits when no clause was relevant. Those retrieval figures used a prepared local cache. They were not reproduced on the GitHub runner.

`BENCHMARKS.md` is unchanged and is not a v2 result.
