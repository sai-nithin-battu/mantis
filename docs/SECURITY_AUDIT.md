# Security audit

Scope: local source review and the tests named in `docs/RELEASE_READINESS.md`. No cloud service was attacked. No credentials were printed. This is not a GDPR assessment and not an enterprise penetration test.

## What the code enforces

- Demo mode leaves `POST /api/audit`, `POST /api/audit/sample`, and `GET /api/metrics` open. `GET /api/audits`, job routes, and `/docs` stay closed. Test: `test_demo_runs_the_sample_without_publishing_stored_audits` and the Azure hostname test.
- Network mode requires a long bearer token on API routes. The comparison uses SHA-256 digests. Local mode does not.
- Uploads are limited to 8 files, 8 MB each, and 16 MB together. The name is the base name only. The bytes must start with `%PDF`.
- Two audits can run at once. A third receives HTTP 429. The per-process rate limit defaults to 30 API calls a minute.
- Demo desk SQLite is capped at 32 MiB. One row that cannot fit is not stored.
- Logs replace configured `GROQ_API_KEY`, `PINECONE_API_KEY`, `MANTIS_API_TOKEN`, and bearer values with `[redacted]`.
- Retrieval for one audit id does not return another audit's clauses. The embedding-suite test and the gate both passed locally.
- MCP tool calls are scoped to one audit id. A different id is refused by the existing MCP tests. This audit did not start a live n8n process.
- The image entrypoint prepares `/data` as root and then continues as the `mantis` user. That drop was read in `docker/entrypoint.sh`. The running image was not built here.

## Injection

`coded_injection_phrases` detected six fixed phrases. That is a scanner, not a guarantee. A document that avoids those phrases is not caught by the scanner. A confirmed loss still needs a closed rule and a quote found on the named page, so the scanner is not the only control. It is also not sufficient to claim that untrusted text cannot influence a live model. Live inference is off in the public demo.

## Audit isolation is not tenant isolation

Each audit has its own id and its own retrieval scope. The demo database is one SQLite file for every caller. There is no per-person account. A token in network mode is a shared secret, not a user directory.

## orjson, checked on 12 December 2026

PyPI's latest `orjson` is 3.13.0. No patched upstream release exists. The lock no longer installs it. `langgraph-sdk` 0.4.17 and `langsmith` 0.16.12 depend on `meteorjson` 3.13.0. `pip-audit` on the updated lock reported no known vulnerabilities. Details are in `SECURITY.md`.

| Advisory | CVE | Function | Affected range | Fix listed |
| --- | --- | --- | --- | --- |
| PYSEC-2026-4403 | CVE-2026-111182 | `orjson.loads` key cache | 2.0.10 through 3.13.0 | none |
| PYSEC-2026-4404 | CVE-2026-111186 | `orjson.dumps` mixed arrays | 3.12.0 and 3.13.0 | none |
| PYSEC-2026-4405 | CVE-2026-111189 | `orjson.loads` on a released memoryview | 3.5.0 through 3.13.0 | none |
| PYSEC-2026-4406 | CVE-2026-120506 | `orjson.dumps` nested arrays | 3.10.6 through 3.13.0, plus some 3.8 wheels | none |

The locked chain is now `langgraph` 1.2.25 → `langgraph-sdk` 0.4.17 → `meteorjson` 3.13.0, and `langsmith` 0.16.12 → `meteorjson` 3.13.0. `app/` does not import either JSON package. `scripts/triage_pip_audit.py` still exits 1 when any advisory is present. It did not need an ignore rule for this lock.

## V1, not modified

`v1.0.0` at `d22cd4c` and `release/v1.0-render` have `requirements.txt` and no lockfile. Neither file names `orjson`. Both name `langgraph` and `langchain-core`, which on a current install pull the same chain. The running V1 image was not pulled or scanned. V1 was not rebuilt.

## Not verified here

- Container image vulnerability scan. Docker is absent. Trivy is configured in `.github/workflows/v2-demo.yml` and has not run.
- PostgreSQL tests were skipped. The workflow starts PostgreSQL 16 and has not run.
- The public V1 URL was not used as an attack target.
