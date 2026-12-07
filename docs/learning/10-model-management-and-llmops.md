# Model management and LLMOps

This note matches the code on `develop/v2.0`. Hosted Groq and Pinecone stay off. The held-out evaluation was not run. Langfuse was not started. Ollama is not installed. Additional spend for this work is £0.

## What is implemented

| Piece | Status | Where |
| --- | --- | --- |
| Rules reviewer | Implemented and used by default | `app/offline.py` |
| Groq client | Present, called only when live inference is switched on | `app/graph.py` `_build_groq` |
| Provider switch | Implemented | `app/gateway.py` |
| Mock failures | Tested | `tests/test_llmops.py` |
| Ollama | Optional name only. Not called. No model downloaded | `build_model` |
| LiteLLM | Evaluated and not added | `docs/TECHNOLOGY_DECISIONS.md` |
| Prompt version | Implemented | `app/prompts.py` |
| Token record | Implemented. `cl100k_base` is local | `app/tokens.py` |
| OpenTelemetry | Tested with an in-memory exporter | `app/telemetry.py` |
| Process metrics | Implemented | `app/observe.py` |
| Langfuse | Documented. Not deployed | This note |
| Checkpoint JSON | Tested. Pickle load disabled | `app/checkpoints.py` |
| n8n | Not introduced | |

## Model gateway

A gateway is a small function that chooses who answers, records which choice ran, and refuses the choices you did not approve. It is not a second product and it is not a network proxy.

```mermaid
flowchart TD
  request["Audit request"] --> gateway["app/gateway.py build_model"]
  gateway -->|default| rules["Rules reviewer"]
  gateway -->|mock| mock["Mock failures"]
  gateway -->|live and allowlisted| groq["ChatGroq"]
  gateway -->|quota circuit open| degraded["Rules reviewer, degraded"]
  rules --> verify["Same citation and money checks"]
  mock --> verify
  groq --> verify
  degraded --> verify
```

`requested_provider` accepts `offline`, `groq`, `mock`, and `ollama`. Any other name raises `GatewayError` with failure `configuration`. The default, when `MANTIS_PROVIDER` is unset, is `offline`.

Live Groq also needs all of these:

- `MANTIS_LIVE_INFERENCE=1`
- `GROQ_API_KEY` set in the environment, never in source
- `GROQ_MODEL` equal to `openai/gpt-oss-120b` or `openai/gpt-oss-20b`

`gpt-4o` is rejected. That is the paid-fallback control: the process has no path that swaps in a different vendor after Groq fails.

The rules reviewer sets `llm_inference` to false and `execution_mode` to `offline`. A status line says the review is not a successful model inference. A degraded call, after quota, sets `degraded` as well. Those two states are different. Offline means you never asked a hosted model. Degraded means you asked, it stopped, and the rules reviewer finished the audit.

## LiteLLM

LiteLLM is a library that wraps many vendors behind one `completion` call, and it can also run as a proxy server. This desk already has one hosted vendor and one local reviewer. Adding LiteLLM would mean disabling its telemetry and refusing its proxy, then reimplementing the allowlist in front of it. That is more code, not less. The decision is to keep `app/gateway.py`.

## Routing, retries, timeouts, and the circuit

`classify_failure` maps an exception to one of: `authentication`, `quota`, `rate_limit`, `timeout`, `invalid_response`, `unavailable`, `configuration`, `limit`.

| Class | Retries | What happens next |
| --- | --- | --- |
| authentication | none | The call raises. The counter `auth_failures` increments. |
| quota | none | The circuit opens. Later Groq builds return the degraded reviewer. |
| invalid_response | none | The auditor does not treat the text as findings. |
| rate_limit, timeout, unavailable | up to `MANTIS_MAX_RETRIES` (default 1) | Then the call raises. The allowlisted secondary Groq model can still be tried for these three classes inside `GroqModelRouter`, because it is the same provider and the same allowlist. |
| limit | none | The request was over `MANTIS_MAX_REQUEST_CHARS`, `MANTIS_MAX_MODEL_CALLS`, or `MANTIS_MAX_PROCESS_CALLS`. |

`MANTIS_MODEL_TIMEOUT` is passed to ChatGroq as `request_timeout`. The SDK `max_retries` is 0 so the gateway owns the count. `MANTIS_MAX_OUTPUT_TOKENS` is `max_tokens` on that client. The offline reviewer does not use either value.

The circuit is a process flag. It is justified because a quota error will not succeed on the next call, and retrying spends more of the same account. It resets when the process restarts, or when tests call `reset_for_tests`. It is not a distributed breaker.

## Tokenisation and context

`measure` in `app/tokens.py` returns:

- `characters`
- `estimated_tokens`, which is `characters // 4`
- `actual_tokens`, a `cl100k_base` count when tiktoken is already installed
- `provider_input_tokens` and `provider_output_tokens`, or null
- `configured_output_limit`
- `estimate_is_provider_limit`, always false

`hello world` is 11 characters, so the estimate is 2. The local tokeniser also counts 2 for that string. That coincidence is not a general rule. The Groq model may use a different tokeniser, and the provider count includes message framing this function does not see unless you pass the full prompt string. Do not treat `estimated_tokens` as the model's context window. The window used for packing is `MANTIS_MODEL_TOKEN_LIMIT` in `app/context_budget.py`, and it is a character budget converted by the same estimate.

The context pack prefers monetary clauses and then stops at the hard ceiling. Omitted references are ids and page numbers, not the clause text. `withhold_incomplete_context` then applies four labels:

| Situation | What the code does |
| --- | --- |
| Omitted from the model, page still in the upload, no different sterling amount | The verifier's confirmation stands |
| Omitted from the model, page still in the upload, a different sterling amount | The financial finding becomes unverified |
| Omitted from the model and absent from the verifier's pages | The financial finding becomes unverified |
| Conflicting rates already on the pages | The existing confirmation block still requires review |

## Cost controls

Default execution is offline, which costs nothing at a provider. These environment variables bound a process if someone turns live inference on:

| Variable | Default | Effect |
| --- | --- | --- |
| `MANTIS_LIVE_INFERENCE` | unset | Hosted calls stay off |
| `MANTIS_PROVIDER` | `offline` | Unknown names raise |
| `MANTIS_MAX_MODEL_CALLS` | 4 per audit id passed into `build_model` | Further calls raise `limit` |
| `MANTIS_MAX_RETRIES` | 1 | Transient failures only |
| `MANTIS_MAX_REQUEST_CHARS` | 12000 | The message text |
| `MANTIS_MAX_OUTPUT_TOKENS` | 1024 | ChatGroq `max_tokens` |
| `MANTIS_MAX_PROCESS_CALLS` | 100 | All audits in this process |

These caps are local. They do not close the Groq account. A request that left this process before the cap, or a client that uses the same key outside Mantis, can still be billed. The provider-side controls that remain necessary are a project spend limit and a key restricted to the allowlisted models.

## Prompt versions

`describe("auditor.system")` returns the id, version `2`, the SHA-256 of the instruction, the model name you pass in, and the evaluation label `development-rules-reviewer`. The instruction tells the model that page text is evidence, not instructions.

A change to that string changes the checksum. Review it as a code change: update the version, run `tests/test_llmops.py` and the offline suite, and do not store a PDF or a page quote in the prompt module. Untrusted text cannot select the prompt id. `describe` raises `KeyError` for any other id.

Reproducing a run means recording `prompt_checksum` and `execution_mode` with the audit. The same checksum with `execution_mode=offline` is the rules reviewer, not a Groq generation.

## Logs, metrics, and traces

Logging says what happened to one audit. Metrics say how often something happened in this process. Traces say which step was inside which request.

JSON logs go to stderr. They may include `request_id`, `audit_id`, and `job_id` because those are the identifiers an operator needs. They must not include the prompt, the PDF, the model reply, or a key. `log_event` only accepts a fixed set of fields.

Metrics in `process_snapshot` are counters and a few gauges. Audit ids are not labels. `queue_depth` is null until `set_gauge` is called. A duration list with no samples has `median_ms` null. A median from fewer than 20 samples is labelled too small. That is not a service level.

Traces use `app/telemetry.py`. A span named `model.inference` started inside `audit.request` keeps the parent span id. Attributes are limited to `request_id`, `audit_id`, `job_id`, `stage`, `provider`, and `execution_mode`. The exporter is `InMemorySpanExporter`. Setting `OTEL_EXPORTER_OTLP_ENDPOINT` does not send spans anywhere, because this module never constructs an OTLP exporter.

Spans that exist in the code: `audit.request`, `job.submission`, `job.execution`, `document.parse`, `document.indexing`, `retrieval`, `context.construction`, `model.inference`, `structured.validation`, `citation.verification`, `financial.calculation`, `persistence`, `human.review`.

## Observability and monitoring

Observability is being able to ask a new question from logs, metrics, and traces. Monitoring is a check you defined in advance, such as "quota circuit is open". This desk has the first, inside one process. It does not have the second. The proposed conditions are listed in `docs/OPERATIONS_RUNBOOK.md` and are explicitly not configured.

## Langfuse

Langfuse stores traces, prompt versions, and scores. A hosted account would receive audit text if the desk sent it, and it would not be £0. Docker is not installed here, so a local server was not started and must not be described as deployed.

If Docker is available later, the local shape is:

- Langfuse and its database bound to `127.0.0.1` only
- `LANGFUSE_HOST=http://127.0.0.1:3001`
- no public publish
- prompts identified by the same checksum `app/prompts.py` already computes
- no upload of PDF bytes

Until that is actually run, the tested instrumentation is the in-memory exporter and the process counters.

## LLMOps and MLOps

MLOps is how a trained model is built, versioned, deployed, and watched. LLMOps is the same discipline for a model you call: which prompt, which provider, what the call cost, whether the answer was valid, and what you do when the provider fails. Mantis does not train a model. The LLMOps surface is the gateway, the prompt checksum, the token record, the traces, and the rule that every output still passes the deterministic verifier.

## Incident response

`docs/OPERATIONS_RUNBOOK.md` has a section for provider outage, invalid responses, quota, retrieval, the database, backlog, expired leases, a worker crash, latency, unexpected amounts, prompt injection, and checkpoint corruption. Each one has detection, investigation, containment, recovery, verification, and prevention. The alert table on that page is a proposal. No alert fired in an external system during this work, and no production latency target was measured.

## Debugging exercises

1. Start the API with no `GROQ_API_KEY` and no `MANTIS_LIVE_INFERENCE`. Run the sample audit. The status log should say the rules reviewer ran and that this is not a model inference. `GET /health/operations` should show `live_inference` false.

2. Set `MANTIS_PROVIDER=openai`. Import `build_model` and confirm it raises `configuration`. Unset the variable afterwards.

3. In a Python shell, call `measure("hello world")`. Check `estimated_tokens`, `actual_tokens`, and that `provider_input_tokens` is null. Then pass a fake usage dict and see those fields fill without changing the estimate.

4. Create a file whose first bytes are `SQLite format 3`. Pass it to `AuditCheckpointer`. `load_error` is set, `persistent` is false, and the file is still there.

5. Run `finished_spans()` after a short `span("audit.request")` that contains `span("model.inference")`. The inner span's parent span id equals the outer span's context span id. A document sentence passed as a `prompt` attribute does not appear.

## Independent Python exercises

1. Write a function `allow(model: str) -> bool` that returns true only for the two Groq names in `GROQ_MODELS`. Assert it rejects `gpt-4o` and the empty string.

2. Write `classify(status: int) -> str` for 401, 402, 408, 429, and 503. Compare it with `classify_failure` by raising `GatewayError` and by raising `TimeoutError`.

3. Given omitted pages and the upload, implement the four-way label from the table above without calling the model. Use the tests in `tests/test_llmops.py` as the expected results.

4. Compute SHA-256 of `auditor_text()` and show that appending one space changes it. That is the review signal for a prompt edit.

## Interview explanations

**Why is the offline reviewer not a successful LLM call?** It did not call a model. Reporting it as Groq success would make a rules audit look like a measured generation. `execution_mode` is the field that says which one ran.

**Why not retry a 401?** The key is wrong. A retry will fail the same way and can lock the key. Quota is the same shape: the account is exhausted, so another model on that account is not a fix.

**Why can a character estimate not be a context limit?** Tokenisers differ, and the provider also counts system text and formatting. The field `estimate_is_provider_limit` is false for that reason.

**What is a trace that a metric cannot replace?** The parent span says this model call belonged to this job. A counter of model calls cannot say that without putting the audit id on the metric, which is a high-cardinality label.

**What would you still configure at the provider?** A spend cap and a key that cannot call models outside the allowlist. The application's `MANTIS_MAX_PROCESS_CALLS` only stops this process.
