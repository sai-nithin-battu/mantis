# CV material

Supported by this repository. This is a student project, not commercial employment.

## Three UK AI Engineer bullets

- Built Mantis, a local audit desk that parses contract and invoice PDFs, retrieves policy clauses per audit, and confirms a sterling loss only after a citation check and a Decimal calculation.
- Added a SQLite job queue with idempotency hashes, lease fencing, and Alembic migrations, plus a stdio MCP reader limited to one authorised audit.
- Measured an offline rules reviewer on an unsigned 24-case development set (precision 10/17, recall 10/10, F1 20/27) and kept a separate held-out split unexecuted.

## Detailed technical version

- Designed a LangGraph workflow whose route is code, not a model tool choice: extract, audit, verify, and a review branch that does not flip `finding_state` to verified.
- Implemented clause retrieval with FastEmbed `BAAI/bge-small-en-v1.5` in a per-audit memory index, compared it with local BM25 and reciprocal-rank fusion, and kept dense as the default on the unsigned development queries.
- Separated reported model text from confirmed money. Unit-rate and spending-limit discrepancies use Decimal half-up. VAT and zero differences do not become confirmed losses.
- Bound model calls with a gateway that defaults to an offline rules reviewer. Live Groq stays behind `MANTIS_LIVE_INFERENCE` and an allowlist. That path was not enabled for the measured scores.
- Recorded JSON logs and in-memory OpenTelemetry spans. No collector was deployed.
- Wrote a Dockerfile, Compose file, and a disabled Azure Terraform sketch. The image was not built and Terraform was not applied. The application has no Azure Blob client.

## Short portfolio description

Mantis is a local financial-audit prototype. It checks supplier invoices against contracts and policies, confirms only cited and calculated losses, and leaves unsigned evaluation labels open for a human reviewer.

## One-sentence summary

Mantis is a Python audit desk that pairs a LangGraph workflow and local retrieval with deterministic citation and Decimal checks, measured on unsigned development data with hosted inference left off.
