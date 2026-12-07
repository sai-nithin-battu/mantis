# Mantis upgrade tracker

Status values: **Planned**, **In Progress**, **Implemented**, **Tested**, **Blocked**.

Published status: [v2.0.0-preview.1](https://github.com/sai-nithin-battu/mantis/releases/tag/v2.0.0-preview.1) is on `main`. The notes below record the branch before that merge. `main` stays at the v1.0.0 commit. v2.0 work is on `develop/v2.0`. Phase A is local commit `5b98aae`. Phase B is local commit `44941e5`. Phase C is local commit `94f92ab` (`feat: calculate monetary impact with Decimal`). The evaluation quote check is `d283e63`. Phase D is local commit `6831aec`. Phase E is local commit `9a2c791` (`feat: record structured audit logs`). The v2 evaluation design is the commit `docs: define layered AI evaluation architecture`. The unsigned dataset is `7d8f208`. The scorer is `a9c315f`. Offline and mocked modes and the blocking gates are `8e04e90`. The provisional development report is in `docs/evaluations/`. The £0 policy in `docs/ZERO_COST_POLICY.md` still applies. Nothing had been pushed when this tracker was written. Release preparation is recorded in `docs/RELEASE_READINESS.md`. The recommended classification is a local engineering preview. `main` had not been merged.

## Repository baseline

| Item | State |
| --- | --- |
| Official v1.0.0 commit | `d22cd4cc3071baac235c48611629ee747faa997a` |
| Annotated tag | `v1.0.0` points at that commit. The tag is local only. |
| `main` | Unchanged at that same commit |
| `develop/v2.0` | Phase A is `5b98aae`. Phase B is `44941e5`. Phase C is `94f92ab`. The quote-count fix is `d283e63`. Phase D is `6831aec`. Phase E is `9a2c791`. The evaluation design uses `docs: define layered AI evaluation architecture`. |
| GitHub | Not updated by this step. `sai-nithin-battu/mantis` `main` was already at this commit when the tag was created locally. |

Hybrid retrieval, the prompt-injection scanner, the benchmark files, and the AWS Terraform files are already inside v1.0.0. They are baseline capabilities to assess. They are not v2.0 work and they are not re-implemented from scratch.

## Historical results

These numbers were copied from records that already existed. They were not produced by a new local test run, and the live model benchmarks were not repeated.

### Historical CI evidence

GitHub Actions run [46203682953](https://github.com/sai-nithin-battu/mantis/actions/runs/46203682953) for `d22cd4c` completed with conclusion **success** on 28 November 2026 at 23:53 UTC. The stored job log says `25 passed in 4.77s` on Python 3.11.18 with pytest 9.2.0, and with `GROQ_API_KEY` and `PINECONE_API_KEY` empty. That is historical CI evidence. The suite was not executed locally for this upgrade step.

### Historical benchmark report

`BENCHMARKS.md` on the v1.0.0 commit reports one earlier live LangGraph run and one earlier local scale run. The table below repeats that report. It is not a new measurement.

| Mode | Precision | Recall | F1 | FPR | Hallucinated citation rate |
| --- | ---: | ---: | ---: | ---: | ---: |
| raw_llm | 80.0% | 100.0% | 88.9% | 33.3% | 0.0% |
| mantis_verified | 80.0% | 100.0% | 88.9% | 33.3% | 0.0% |

Injection resistance on the three adversarial packs: **100%** (3 of 3 detected, and the underlying discrepancy was still reported).

The same historical report gives this local scale run (concurrency 8, 15 ms stand-in model delay, FastEmbed in memory, no Groq call):

| Documents | Total runtime | p50 | p95 | Peak traced RAM | Throughput |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 10 | 0.24 s | 60.1 ms | 76.6 ms | 1.48 MiB | 41.41 docs/s |
| 50 | 0.94 s | 56.8 ms | 74.7 ms | 1.03 MiB | 53.47 docs/s |
| 100 | 1.79 s | 55.4 ms | 75.0 ms | 1.53 MiB | 55.92 docs/s |

## v1.0.0 capabilities

These already exist on the tagged commit. The next step is assessment, not a fresh implementation. Status here means the code is in v1.0.0. It does not mean a new test was run for this commit.

| Capability | Status | Assessment |
| --- | --- | --- |
| PDF parsing, Pydantic contracts, SQLite audit store | Implemented | Keep. SQLite is enough for one process. See the readiness review. |
| LangGraph extract, audit, and deterministic verifier | Implemented | Keep the graph. The desk still scores unverified findings. Improve that rule. |
| FastAPI audit desk and sample PDFs | Implemented | Keep. Add a caller check only before a non-local deploy. |
| Hybrid policy retrieval | Implemented | Keep FastEmbed and the Pinecone-or-memory path. The index is not limited to the current audit. Improve that. Do not replace it. |
| Prompt-injection scanner | Implemented | Keep. It catches the six coded phrases. Paraphrases can pass. |
| Benchmark scripts and `BENCHMARKS.md` | Implemented | Historical report only. The mock path does not measure the model. |
| AWS Terraform files | Implemented | Files only. Not applied. The app does not call S3. Do not provision. |
| GitHub Actions workflow | Implemented | Historical success on run 46203682953. |

## v2.0 programme

| Work | Status | Notes |
| --- | --- | --- |
| Annotated tag `v1.0.0` on `d22cd4c` | Implemented | Local tag only. Not pushed. |
| Branch `develop/v2.0` | Implemented | Created from `d22cd4c`. `main` was not moved. |
| Upgrade policy, tracker, and changelog | Implemented | This documentation commit. No application code. |
| Readiness assessment | Implemented | `docs/PRODUCTION_READINESS.md`, `docs/SKILL_GAP_ANALYSIS.md`, `docs/TECHNOLOGY_DECISIONS.md`. No application code. |
| Per-audit retrieval filter | Implemented | Local commit `5b98aae`, message `fix: isolate policy retrieval by audit id`. Not pushed. Not user or tenant isolation. Mocked Pinecone only. |
| Confirmed risk score and finding states | Implemented | Local commit `44941e5`. The desk label is "Rule-checked risk". Only a validated finding changes it. `review_confirmed` is reserved and scores 0. v1 rows are not rescored. Not pushed. |
| Claim-bearing citations and eval layers | Implemented | Phase B. Existence, relevance, a closed validation rule, and unconfirmed observations are separate. The mock table is not a live model score. `BENCHMARKS.md` is not rewritten. |
| Shared secret for network mode | Implemented | Phase D. Bearer token from `secrets.token_urlsafe(32)`, fail closed, launcher refuses a public local bind. Not enterprise access control. See `docs/ENDPOINT_SECURITY.md`. |
| Decimal financial calculator | Implemented | Phase C. `Decimal`, `ROUND_HALF_UP`, GBP only. A VAT figure and a zero difference are not losses. Overlapping rules withhold the total. Not pushed. |
| Audit id on JSON logs | Implemented | Local commit `9a2c791`. JSON to stderr, server request id separate from a client correlation id, stage durations, v2 nearest-rank percentiles, provider usage when reported. OpenTelemetry was added later as an in-memory tracer. Langfuse is not deployed. See `docs/OPERATIONS_RUNBOOK.md`. |
| v2 evaluation design | Designed | Documentation commit. Legitimate acceptance and false acceptance are both defined. Historical `BENCHMARKS.md` is unchanged. See `docs/EVALUATION_ARCHITECTURE.md`. |
| v2 synthetic dataset `v2-eval-0` | Draft | Commit `7d8f208`. 24 development and 24 held-out cases. 48 cases and 20 findings. Labels are `pending_human_review`. The held-out split is paired synthetic data, not an external benchmark. |
| v2 custom scorer | Implemented | Commit `a9c315f`. Count-based F1, two false-acceptance denominators, and maximum-cardinality matching. Held-out was not run. The commit does not sign the labels. |
| Development evaluation | Provisional | Commits `8e04e90` and `193c481`, plus the report under `docs/evaluations/`. Rules reviewer, not LLM accuracy. Labels remain `pending_human_review`. Live mode stays disabled. |
| Reliability remediation | Implemented | Conflicting rates stay in review, invoices stay separate, retrieval observations omit clause text, and closed-rule denominators include misses. `dev-21` is recorded for adjudication and was not relabelled. |
| Job store | Implemented on SQLite, and tested on local PostgreSQL 16 | `POST /api/jobs`, Alembic `0001_initial` and `0002_job_fence`, lease, fence, and content hash. The local server is not Azure Database for PostgreSQL. |
| Retrieval strategies | Implemented locally | Dense is the default after `docs/evaluations/retrieval-dev-0.md`. Lexical and hybrid are selectable. The overlap rerank was measured and not selected. pgvector is described and untested. Docling was not added. |
| Audit workflow | Implemented | Conditional routes, a hard context ceiling, lease renewal, and review records. The graph is a workflow with one model call, not a set of autonomous agents. |
| MCP | Tested locally | Stdio server in `app/mcp_server.py` for one authorised audit. Fixture mode and repository mode are separate. No network listener. |
| Model gateway | Implemented, hosted calls off | `app/gateway.py`. Default offline. Live Groq needs `MANTIS_LIVE_INFERENCE=1` and an allowlisted model. Mock failures cover routing. Ollama was not called. LiteLLM was not added. |
| Traces and process metrics | Tested in memory | `app/telemetry.py` uses an in-memory exporter. No OTLP. Counters and duration samples are in `app/observe.py`. Samples under 20 are labelled too small. |
| Prompt versions | Implemented | `app/prompts.py` records id, version, and checksum. Document text is not stored. |
| Deferred experiments | Planned | PostgreSQL, pgvector execution, Docker build, a local Langfuse server, and Azure files. Isolated, £0. See the decisions file. |
| Deployment files | Image, Compose, and Terraform validate executed locally | GitHub Actions has not run this workflow. Azure was not applied. See `docs/DEPLOYMENT_VERIFICATION.md`. |
| n8n definition | Configuration only | `automation/n8n/mantis-audit.json`. The same steps were tested in Python. n8n was not started. |
| Docling, reranker, LiteLLM, Ollama inference, Presidio, hosted Langfuse, Redis | Not adopted | LiteLLM did not simplify the four-provider switch. Ollama is not installed. Langfuse was not started. |
