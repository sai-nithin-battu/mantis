# Changelog

All notable changes to Mantis are recorded here. The format follows Keep a Changelog, and versions follow semantic versions once they are tagged.

Dates are in UTC.

## Unreleased

Local development on `cursor/live-validation-plan-5981`. Not tagged and not pushed.

- The hosted auditor asks Groq for strict JSON schema (`method=json_schema`, `strict=true`) on a small finding object. The model does not set verification, review state, or the Decimal calculation.
- `reasoning_effort` defaults to `low` on ChatGroq. `MANTIS_REASONING_EFFORT=off` leaves it unset.
- `tool_use_failed` and `json_validate_failed` are `invalid_response`. They are not retried as an outage and they do not switch to the 20B model.
- A process token ceiling (`MANTIS_MAX_PROCESS_TOKENS`, default 60,000) refuses the next hosted call when the character estimate plus reported tokens would pass it.
- Offline regression on 7 December 2026: `196 passed, 3 skipped, 26 deselected` with `pytest -m "not embedding and not external"` after the hours-line tests. Blocking gates passed.
- Live Groq on the free plan, `openai/gpt-oss-120b`, strict JSON schema, 7 December 2026. The seven-case script confirmed £200.00, a clean invoice with no loss, £200.00 while rejecting a GBP 900 narrative, no confirmed loss when hours were missing, £200.00 with two injection alerts, and no confirmed loss when the contract stated both £100 and £120. That conflict finding stayed unverified, and `financial_total_status` stayed `confirmed` rather than `review`. The same script returned one £200.00 finding for two invoices. A repeated call after the per-invoice instruction returned two verified £200.00 findings and a confirmed total of £400.00. Citation verification was 1.0 wherever citations were evaluated, and null on the clean invoice. Provider-reported tokens on the measured calls were 14,948. Two earlier auditor calls did not return usage. Expenditure: £0. This is not a held-out evaluation.

## 2.0.0-preview.1 - 2026-12-07

Published engineering preview on `main`: [v2.0.0-preview.1](https://github.com/sai-nithin-battu/mantis/releases/tag/v2.0.0-preview.1). No cloud apply and no published image.

- The application version is `2.0.0-preview.1`.
- The image installs `requirements.lock`.
- n8n submits the synthetic PDFs as multipart field `files`, polls at most five times, and records completion, human review, or failure. The token is read from the environment.
- A corrupt PDF no longer stops the worker process. The job is marked failed after its attempts.
- `GET /api/jobs/{id}/audit` returns the published audit for a completed job.
- The container starts as root only to prepare `/data`, then continues as user `mantis`. A read-only embedding cache is copied inside the container and is not downloaded.
- Compose disables the HTTP health check on the worker, because the worker does not listen on port 8000.
- PostgreSQL 16 was tested locally for migrations, claims, fencing, Decimal amounts, and `pg_dump`. pgvector still raises.
- n8n 1.76.1 imported the workflow. Execution reached the API and was rejected because the node sends no PDF.
- Terraform 1.9.8 validated the Azure sketch. Nothing was applied.
- `requirements.lock` records the image resolution. `pip-audit` reported no known vulnerabilities for that file.
- Dataset checksums in CI run from the dataset directory. A PostgreSQL job is prepared for GitHub and has not been executed there.



Release preparation on `develop/v2.0`. No merge, tag, push, image publish, or cloud apply.

- Split offline unit tests from embedding integration tests. A missing FastEmbed cache exits 2 with `INTEGRATION PREREQUISITE UNAVAILABLE` and does not download weights. The model id is `BAAI/bge-small-en-v1.5`. The observed ONNX snapshot is `aa8f8b060edb00e03bfdd08813a2949946c8ba55`.
- Backup of an isolated SQLite file uses `Connection.backup` while the source connection stays open. Uploaded PDFs and checkpoint files are outside that backup.
- The README, architecture notes, portfolio pages, and release assessment describe the local rules reviewer. They do not describe a production deployment.
- `BENCHMARKS.md` is unchanged. GitHub Actions has still not run. The later preview entry records the local image, PostgreSQL, n8n, and Terraform validation.



Changes on `develop/v2.0` after the v1.0.0 tag. Phase A is `5b98aae` and Phase B is `44941e5`. Phase C is `94f92ab`. The evaluation quote check is `d283e63`. Phase D is `6831aec`. Phase E is `9a2c791`. The v2 evaluation design uses `docs: define layered AI evaluation architecture`. The unsigned dataset is `7d8f208`. The scorer is `a9c315f`. Offline and mocked evaluation modes and the blocking gates are `8e04e90`. Nothing has been pushed.

- Added `.cursor/rules/mantis-v2-constraints.mdc` with the £0, history, and approval constraints.
- Added `docs/ZERO_COST_POLICY.md`.
- Added `docs/UPGRADE_TRACKER.md`.
- Recorded hybrid retrieval, security scanning, benchmarks, and Terraform as v1.0.0 baseline capabilities to assess, not as new v2.0 work.
- Added the readiness assessment: `docs/PRODUCTION_READINESS.md`, `docs/SKILL_GAP_ANALYSIS.md`, and `docs/TECHNOLOGY_DECISIONS.md`.
- Added the architecture design: `docs/ARCHITECTURE.md`, `docs/DATA_FLOW.md`, `docs/THREAT_MODEL.md`, `docs/ARCHITECTURAL_DECISIONS.md`, and `docs/IMPLEMENTATION_PLAN.md`.
- Phase A, local commit `5b98aae`: request-scoped policy retrieval. Audits cannot read each other's indexes. This is not user or tenant isolation, and the Pinecone checks are mocked. New ids use 128 bits. Historical 12-hex ids still load. One API process is enforced with a file lock.
- Phase B, local commit `44941e5`: a finding is validated only when its quote is on the named page and a closed rule binds each value to the correct financial field. Reversed roles, conflicting citations, exceptions, and copied quotations stay unconfirmed. The rule-checked risk score counts only validated findings and is not a guarantee of complete audit correctness. Stored v1 rows keep their scores.
- Phase C, local commit `94f92ab`: confirmed losses come from `Decimal` calculations. A unit-rate overcharge and a spending limit can be confirmed discrepancies. A VAT result and a zero difference are calculations, not losses. The same loss is counted once. A second invoice is counted separately. Overlapping rules on the same page withhold the total. The model's figure stays a reported amount.
- Evaluation design: layered metrics, a 48-case dev and held-out spec, pytest plus a custom scorer, and no new framework. `BENCHMARKS.md` is unchanged.
- Synthetic dataset `v2-eval-0`, commit `7d8f208`: 24 development cases and 24 held-out cases. Labels are AI-generated and pending human review. Discrepancy, evidence, closed-rule support, calculation, confirmed amount, human review, and rejection are separate fields. The held-out split is not an external benchmark. The commit is not human approval of the labels.
- Custom scorer, commit `a9c315f`: dataset checks, maximum-cardinality one-to-one matches, classification, retrieval at K, citation and claim rates, Decimal money error, security flags, and operational counts. F1 is `2TP / (2TP + FP + FN)`, and it is 0 when that denominator is positive and TP is 0. Precision stays undefined when its denominator is 0. Draft labels cannot be described as human-validated. No Ragas, DeepEval, or Promptfoo.
- Development evaluation, commits `8e04e90` and `193c481`: the rules reviewer, a scripted model reply, and blocking software gates. Security counts cover labelled attacks and unsupported claims. Live calls and the held-out split stay refused. The provisional report is `docs/evaluations/v2-eval-0-dev.md`. It is not an LLM accuracy figure and it does not replace `BENCHMARKS.md`.
- Reliability: unresolved rate conflicts and duplicate descriptions of one invoice no longer confirm a loss. Separate invoices stay separate. Policy indexing uses a document role, not only the word "policy" in the filename. Retrieval observations are returned without clause text. The scorer treats a missing retrieval observation as unavailable. `docs/evaluations/dev-21-label-adjudication.md` records the £400 versus £650 disagreement without editing the dataset.
- Jobs: `POST /api/jobs` and `GET /api/jobs/{id}` queue work in SQLAlchemy tables migrated by Alembic. The worker leases a row and can retry after an expired lease. Processing is at-least-once. PostgreSQL was not started. The existing `POST /api/audit` SQLite path remains.
- Job safety: an idempotency key is bound to the upload hash, a completion requires the current fence, and a terminal job deletes its PDFs. The same upload ceilings as the synchronous route apply.
- Retrieval: policy pages are chunked by clause. The default ranker is the existing FastEmbed index. BM25 and reciprocal-rank fusion are selectable. A small overlap rerank was measured and is not the default. The comparison is `docs/evaluations/retrieval-dev-0.md`, on unsigned labels. pgvector is documented and was not executed. Docling was not added.
- Context and jobs: a hard character ceiling applies to monetary clauses. Omitted pages stay as references and block confirmation of findings that cite them. A worker thread renews the lease until the job ends or the lease is lost. That is still at-least-once, not exactly-once.
- Workflow: the graph routes on missing text, model failure, conflicts, and context gaps. Review decisions are stored separately and do not verify a finding. The shared secret is not a reviewer identity.
- Tools and MCP: five in-process tools use the server audit scope. A local stdio MCP server answers four read-only tools for one authorised audit. No network MCP port was opened.
- Checkpoints: schema version 1 is JSON with a SHA-256 and mode `0o600`. Legacy pickle files are not loaded and are not deleted. Restart recovery applies only to the new file. In-memory resume is unchanged.
- Context: a confirmed financial finding is kept when the verifier can read every omitted page and those pages do not state a different sterling amount. A missing page, or a different amount, requires review.
- MCP repository mode: `MANTIS_MCP_SOURCE=repository` reads one stored audit. Fixture mode remains the default. The response includes `source`.
- Model gateway: the default stays the rules reviewer. Live Groq requires `MANTIS_LIVE_INFERENCE=1` and an allowlisted model. Quota stops hosted calls. Offline output is not labelled as model inference. LiteLLM was not added. Ollama was not called.
- Traces and metrics: OpenTelemetry spans stay in memory. Process counters cover retries, findings, leases, and durations. A missing duration is null. Langfuse was not started.
- Prompts: `app/prompts.py` records id `auditor.system`, version `2`, and a checksum. Document text is not part of that record.
- Release safety: span retention is bounded, model attempts share one locked budget, quota stops a later hosted call, checkpoint payloads outside the allowlist are rejected, and an unrelated sterling amount does not cancel a rate finding.
- Workflow: `automation/n8n/mantis-audit.json` is an import file that was not executed. `app/workflow.py` runs the same steps against the job API with a synthetic PDF.
- Deployment files: a non-root Dockerfile, Compose profiles, a CI workflow, and an Azure Terraform sketch with resources disabled. None of those systems was executed. The image does not download embedding weights.
- Phase E, local commit `9a2c791`: stderr is JSON. Each audit carries a server request id and an audit id. Stage durations, provider failures, fallbacks, and cleanup are events. Token counts are recorded only when the provider sends them. v2 percentiles exclude v1 rows. The citation rate is not model accuracy. No log file and no external collector.
- Phase D, local commit `6831aec`: local mode stays open. `python -m app.serve` refuses a public bind in that mode. Network mode refuses to start without a shared secret from `secrets.token_urlsafe(32)`, including placeholders. Audit, history, and monitoring routes require `Authorization: Bearer`. The desk asks for that secret in the tab and does not embed it. Cross-origin API calls are refused. Forwarding headers are ignored unless the peer is trusted. Oversized and non-PDF uploads stop before the pipeline. In-memory rate and audit budgets cover one process only. `review_confirmed` still has no action, because the shared secret is not a reviewer. Docker was not built here.

## v1.0.0 — 28 November 2026

Tagged locally at `d22cd4cc3071baac235c48611629ee747faa997a`. `main` stays on this commit. The tag has not been pushed.

This version already includes the audit desk, hybrid policy retrieval, the prompt-injection scanner, the benchmark files, and the AWS Terraform files. Those Terraform files have not been applied.

Historical CI evidence, not a local re-run: GitHub Actions run 46203682953 reported `25 passed in 4.77s` on Python 3.11.18.

Historical benchmark report in `BENCHMARKS.md`, not a new measurement: verified precision 80.0%, recall 100.0%, F1 88.9%, false-positive rate 33.3%, hallucinated citation rate 0.0%. Injection resistance was reported at 100% on three adversarial packs. Scale figures for 10, 50, and 100 documents are in that file.
