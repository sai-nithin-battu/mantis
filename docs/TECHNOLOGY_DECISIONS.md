# Technology decisions

Each tool below was compared with the code in Mantis v1.0.0. “Adopt” means it should be added. Nothing in this list is Adopt. The current stack already has a graph, a local embedding model, a vector fallback, a verifier, an eval script, and a log formatter. A new tool has to remove a defect those pieces cannot remove.

Hardware notes refer to a typical student laptop (8–16 GB RAM, no separate GPU) and to the cloud VM used for this review (4 vCPU, about 16 GiB `MemTotal`, no GPU). A personal laptop was not inspected.

## PostgreSQL

| | |
| --- | --- |
| Problem | SQLite is one file and one writer. Several API processes would contend. |
| Already solved? | `app/database.py` stores finished audits for one process. That matches the current desk. |
| Benefit | Real multi-instance storage. |
| Cost | A server to run, a driver, and a new failure mode. |
| Hardware | A local Postgres needs about 200–500 MB on top of the API. Fine on 16 GB. Tight on 8 GB beside FastEmbed. |
| £0 | Yes, if it stays on the laptop. A hosted database is not £0. |
| Decision | **Reject** for this upgrade. Revisit only when more than one API process must share audits. |

## pgvector

| | |
| --- | --- |
| Problem | Pinecone is a remote index, and the in-memory index is not shared across processes. |
| Already solved? | `app/policy_index.py` already embeds locally and retrieves. The defect is missing per-audit filters, not the storage engine. |
| Benefit | One less remote service if Pinecone quota runs out. |
| Cost | Postgres plus pgvector, for a policy that is a few pages. |
| Hardware | Same as Postgres, plus the existing FastEmbed model. |
| £0 | Local only. |
| Decision | **Reject as the default.** The tested path stays the in-memory FastEmbed index. An optional adapter in `app/persistence/pgvector_store.py` documents the `vector` extension and refuses to connect. That adapter was not executed. |

## MCP

| | |
| --- | --- |
| Problem | A desk or another process needs a narrow way to read one audit. |
| Already solved? | The HTTP API returns a full audit response. It is not a tool protocol. |
| Benefit | Tool discovery and typed calls over stdio, limited to one audit id. |
| Cost | The `mcp` package. A network transport would be an open listener. |
| Hardware | The stdio process is the API process's size. No extra model. |
| £0 | Yes. The package is the open-source SDK. |
| Decision | **Adopt for local stdio only.** `python -m app.mcp_server` was started in tests. SSE and streamable HTTP are not used. |

## Alembic

| | |
| --- | --- |
| Problem | The schema is created with `CREATE TABLE IF NOT EXISTS` and will not alter an old file. |
| Already solved? | There has been one schema since the table was introduced. No column change is proposed yet. |
| Benefit | Repeatable migrations once the schema actually changes. |
| Cost | A migration directory and a new command to forget. |
| Hardware | None. |
| £0 | Yes. |
| Decision | **Optional at the time of this row.** The job store later added Alembic revisions `0001_initial` and `0002_job_fence`. The original desk SQLite file is a separate database and is not migrated by those revisions. |

## Redis

| | |
| --- | --- |
| Problem | Only two audits run at once (`_AUDIT_SLOTS` in `app/main.py`). Extra callers receive HTTP 429. |
| Already solved? | The semaphore is the intended limit for one machine. |
| Benefit | A queue would smooth bursts across processes. |
| Cost | Another process and a client, for a desk that already refuses the third concurrent audit. |
| Hardware | About 50–100 MB. The complexity is not the RAM. |
| £0 | Local only. |
| Decision | **Reject**. Keep the semaphore. |

## Docling

| | |
| --- | --- |
| Problem | PyMuPDF returns little text from a scanned page. |
| Already solved? | The sample contracts, invoices, and benchmark packs are text PDFs. `extract_pages_from_pdf` keeps those pages intact, which is what the citation checker needs. |
| Benefit | Layout parsing for scans. |
| Cost | A large model download and a second parser whose text might no longer match the quotes. |
| Hardware | Often several GB of RAM and a multi-second parse. Uncomfortable on 8 GB. |
| £0 | The library can be free. The machine cost is the issue. |
| Decision | **Reject** until a real scanned fixture exists. Do not add it for text PDFs the current parser already reads. |

## A local reranking model

| | |
| --- | --- |
| Problem | Top-5 embedding search can rank a weak chunk first. |
| Already solved? | Policy pages are short. The auditor also receives the commercial lines from the invoice. A wrong clause still has to pass the citation check. |
| Benefit | Small, on a large policy handbook. The current packs are not that. |
| Cost | Another ONNX or transformer model in the request path. |
| Hardware | A small cross-encoder is often 100–500 MB and adds latency on CPU. |
| £0 | Yes, if the weights are open. |
| Decision | **Reject** for v2.0. The retrieval bug to fix is audit isolation, not ranking quality. |

## MCP

| | |
| --- | --- |
| Problem | None in this application. Mantis does not expose tools to a desktop agent. |
| Already solved? | The audit is an HTTP call and a graph. |
| Benefit | None for the desk. |
| Cost | A protocol server beside the API. |
| Hardware | Small. |
| £0 | Yes. |
| Decision | **Reject**. |

## LiteLLM

| | |
| --- | --- |
| Problem | A single provider interface if many model vendors are used. |
| Already solved? | `GroqModelRouter` already calls Groq and falls back to the 20B model or the offline reviewer. |
| Benefit | Easier switching later. |
| Cost | A proxy in front of one provider. |
| Hardware | None beyond the current process. |
| £0 | The library is free. A new model vendor may not be. |
| Decision | **Reject**. Add a provider only when Groq’s free tier is unusable, and then only a free local path that already exists (`OfflineReviewer`). |

## Ollama

| | |
| --- | --- |
| Problem | Groq is a remote free tier and can stop. |
| Already solved? | With no key, the offline reviewer still produces findings from the documents. It is not a chat model, and it does not need to be one for the current rules. |
| Benefit | A local model could run the same prompts without Groq. |
| Cost | A 7B model is slow on 4 CPU cores and wants 8 GB for itself. Quality on invoice tables is unproven here. |
| Hardware | Not comfortable on 8 GB. Marginal on 16 GB beside FastEmbed and the API. This review VM has no GPU. |
| £0 | The runtime is free. |
| Decision | **Reject** as a default. **Optional** later only on a 16 GB machine, after the deterministic money checks exist, so the model is not the source of the pound figure. |

## Ragas, DeepEval, and Promptfoo

| | |
| --- | --- |
| Problem | The live eval is 11 packs, and `--mock` does not measure the model. |
| Already solved? | `benchmarks/run_eval.py` already defines precision, recall, F1, false-positive rate, and hallucinated citation rate. |
| Benefit | A known JSON format and extra metrics. |
| Cost | A second scoring system that can disagree with `ModeScore`, plus extra model calls inside some of those libraries. |
| Hardware | The libraries are light. Their default judges often call a model. |
| £0 | Only if they never call a paid model. Easy to get wrong. |
| Decision | **Reject**. Improve the existing script and the pack set. Keep the historical `BENCHMARKS.md` figures labelled as historical. |

## Microsoft Presidio

| | |
| --- | --- |
| Problem | A real invoice contains names and account details. The desk stores the full audit JSON. |
| Already solved? | The fixtures are synthetic. There is no redaction step. |
| Benefit | A place to strip personal data before storage, if real documents are ever used. |
| Cost | A spaCy-class model and another pipeline stage. |
| Hardware | Several hundred MB. |
| £0 | The library is free. |
| Decision | **Optional**, and only if the project starts using real documents. Do not add it for the synthetic packs. |

## Langfuse

| | |
| --- | --- |
| Problem | Logs do not carry an audit id, and there is no trace of the three graph steps. |
| Already solved? | `JsonFormatter` and `status_log` already exist. They need fields, not a new product. |
| Benefit | A hosted trace UI. |
| Cost | Audit text would leave the machine. The free cloud tier is a third-party service and can change. |
| Hardware | None locally if hosted. A self-hosted Langfuse needs a database. |
| £0 | Not guaranteed. |
| Decision | **Reject**. Extend the current logger. |

## OpenTelemetry

| | |
| --- | --- |
| Problem | The same tracing gap as Langfuse. |
| Already solved? | Not as traces. The JSON log can carry `audit_id`, step, and latency without a collector. |
| Benefit | Standard spans, if a collector is already running. |
| Cost | An SDK and an exporter. A collector is another process. |
| Hardware | The SDK is small. A local collector is extra RAM. |
| £0 | Yes, if nothing is sent to a paid backend. |
| Decision | **Optional** after the log line includes `audit_id`. Do not block the upgrade on it. |

## n8n

| | |
| --- | --- |
| Problem | A visual runner for submit, poll, and classify. |
| Already solved? | `app/workflow.py` performs those steps on the job API. The graph remains the audit itself. |
| Benefit | An importable file for a later n8n. |
| Cost | A Node server that was not started, and a second copy of the classification rules. |
| Hardware | n8n 1.76.1 used a 512 MiB container limit. |
| £0 | The container image is free. A paid n8n account was not created. |
| Decision | **Started, not a completed audit.** The CLI reached the API. The HTTP node sends no PDF, so the request was rejected. `app/workflow.py` remains the tested path. |

## More Azure deployment files

| | |
| --- | --- |
| Problem | A written Azure option was requested. The previous Terraform file described unapplied AWS resources. |
| Already solved? | The application runs locally without a cloud. |
| Benefit | One Terraform sketch for Container Apps, identity, Key Vault, and private storage, switched off by default. |
| Cost | Files that can be mistaken for a live deployment. Applying them would create billed resources. |
| Hardware | None, while `enable_resources` is false. |
| £0 | Files only. No subscription was used. |
| Decision | **Validated sketch.** Terraform 1.9.8 and azurerm 3.117.1 passed `fmt`, `init -backend=false`, and `validate`. No credentials and no apply. Do not apply them. |

## What to improve instead

| Existing piece | Decision |
| --- | --- |
| `app/policy_index.py` | **Improve existing.** Filter by audit. Keep FastEmbed and the Pinecone-or-memory split. |
| `verify_discrepancies` and `calculate_risk_score` | **Improve existing.** Do not add a new guard model. |
| `app/offline.py` money rules | **Improve existing.** Call them from the live path. |
| `app/security.py` | **Improve existing** only when a synthetic pack shows a miss. Do not replace it with a new scanner product. |
| `benchmarks/run_eval.py` | **Improve existing.** State what `--mock` measures. Keep the historical numbers untouched. |
| `app/logging_config.py` | **Improve existing.** Add `audit_id`. |
| `Dockerfile` and Terraform | **Improve existing** as documents. Do not apply them. |
| `app/gateway.py` | **Add a small switch.** Groq, the rules reviewer, a mock, and a refused Ollama path. Do not add a proxy. |
| `app/checkpoints.py` | **Replace pickle.** JSON schema version 1. Leave old files on disk. |
| `app/telemetry.py` | **Add the SDK with an in-memory exporter.** Do not set an OTLP endpoint. |

## LiteLLM

| | |
| --- | --- |
| Problem | The desk may call more than one model vendor. |
| Already solved? | `app/gateway.py` selects offline, Groq, or mock, and classifies failures. |
| Benefit | One client for many vendors. |
| Cost | A dependency with telemetry and a proxy mode this desk would have to disable. |
| Hardware | The library plus whatever model client it imports. |
| £0 | The library is free. A hosted proxy is not. |
| Decision | **Reject.** Four providers do not need it. Groq stays on `langchain-groq` when live inference is deliberately enabled. |

## OpenTelemetry

| | |
| --- | --- |
| Problem | Stage timings existed only as log fields. A worker thread could not show its parent request. |
| Already solved? | JSON logs already name the stage. They are not a span tree. |
| Benefit | Parent and child spans for a job, a retrieval, and a model call, kept in this process. |
| Cost | `opentelemetry-api` and `opentelemetry-sdk`. |
| Hardware | Negligible beside FastEmbed. |
| £0 | Yes, while the exporter is memory. |
| Decision | **Adopt for local spans.** `InMemorySpanExporter` is the exporter. `OTEL_EXPORTER_OTLP_ENDPOINT` is ignored. No collector was started. |

## Langfuse

| | |
| --- | --- |
| Problem | Prompt versions, scores, and token use are easier to browse in a trace UI. |
| Already solved? | Prompt id, version, and checksum are in `app/prompts.py`. Scores stay in the evaluation reports. Tokens stay in `app/observe.py`. |
| Benefit | A local UI for traces and scores. |
| Cost | A server, a database, and a place that would hold audit text if it were pointed at the desk. |
| Hardware | Docker was not installed in this environment, so the server was not started. |
| £0 | A local compose file would be £0. A Langfuse Cloud account would not. |
| Decision | **Defer.** No account was created. No audit was sent. A local configuration, if Docker is installed later, is Langfuse and Postgres on loopback only, with `LANGFUSE_HOST=http://127.0.0.1:3001` and no public port. That configuration was not executed. The in-memory span exporter is what the tests run. |

## Ollama

| | |
| --- | --- |
| Problem | A local model would avoid a hosted call. |
| Already solved? | The rules reviewer already runs with no model. |
| Benefit | Real local generation. |
| Cost | A model download, which this milestone forbids, and a running server. |
| Hardware | `ollama` is not installed here. |
| £0 | Yes, if a model is already on disk. |
| Decision | **Optional and untested.** `MANTIS_PROVIDER=ollama` checks `127.0.0.1:11434` and then refuses to call. No model was downloaded and no generation was claimed. |
