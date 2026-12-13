# Changelog

All notable changes to Mantis are recorded here. The format follows Keep a Changelog, and versions follow semantic versions once they are tagged.

Dates are in UTC.

## Unreleased

- V2.0 development is frozen as a restricted public demo. The corrected image `ghcr.io/sai-nithin-battu/mantis@sha256:dfc88cdc5ce1faff15c92ae89f26d116f1cc8d5f85fea1cb07d199c2e63145cc` is deployed to the Germany West Central Container App. This is not an enterprise production release.
- The desk labels the £7,900 approval-threshold calculation as an approval threshold exceedance and a spending-limit exception, not as calculated VAT and not as a confirmed financial loss.
- Azure smoke checks are split into a local proxy simulation and a public HTTPS deployment check. The local check keeps the probe hostname rules.
- The restricted public demo runs on Azure Container Apps in Germany West Central, with the resource group kept in UK South. The public hostname is allowed explicitly, and the live demo smoke test passed.
- Container startup failures in the V2 demo workflow print container state and logs, and the readiness check fails before the smoke test runs.
- The non-root demo image keeps the process lock and in-flight index registry under `/data`, because `/app` is not writable by UID 10001.
- The public demo image removes setuid and setgid bits from `mount` and `umount`.
- The 47 documented HIGH CVE and package findings are accepted for the restricted public demo until 11 January 2027. New findings, CRITICAL findings, fixable HIGH findings, and secret findings remain blocked.
- Package publication continues to anonymous digest verification when the package is already publicly readable.

## 2.0.0-preview.2 - 2026-12-07

Published pre-release: [v2.0.0-preview.2](https://github.com/sai-nithin-battu/mantis/releases/tag/v2.0.0-preview.2). This is not an independent or held-out evaluation.

Frozen implementation for the live suite: `ce5b9ba7b36f9cbe4711904921850f489ed681bc`. Model `openai/gpt-oss-120b`. Auditor schema `auditor-batch-1`. Auditor prompt SHA-256 `d1721f4fbb06d7d5b578da8ec46d91d0303b03a8aabd020e05926f78a98613b7`. `reasoning_effort=low`. Retrieval `lexical`. `HF_HUB_OFFLINE=1`. Caps for that run: 20 chat completions, 40,000 provider-reported tokens, 512 output tokens.

- Unresolved contract or billed-rate conflicts publish `financial_total_status=review` and a null total. A clean audit with no conflict stays `confirmed` with a null total.
- A missing hours line is attached only when it sits beside the cited billed rate in the same invoice section, and a stray hours line in that section is not paired to another rate.
- First live pass, 7 December 2026, 04:45 Europe/London, no later substitution: 7 of 7 cases accepted. Finding-level precision, recall, and F1 were 1.0 on 5 expected impact-confirmed amounts (0 false positives, 0 false negatives). Audit-status accuracy 7 of 7. Confirmed amounts: £200.00, no loss, £200.00 (not £900), withheld, no loss, £200.00 with 2 injection alerts, £400.00. Citation rate 1.0 on the six cases that evaluated citations; the clean invoice evaluated none, so its rate is null. Provider-reported tokens 11,215 across 14 requests, 0 requests with unavailable usage. Wall time 30.3 seconds, including the 3-second gaps. Expenditure £0.
- Offline tests after the freeze: `201 passed, 3 skipped, 26 deselected` excluding embedding and external tests. Cached embedding tests: `26 passed`. PostgreSQL job-store test: `1 passed, 1 deselected`. Blocking gates passed. Image `mantis:ci` built locally and not published. `BENCHMARKS.md` was not changed.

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
