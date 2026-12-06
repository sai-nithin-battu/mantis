# Observability for an audit pipeline

## Logs, metrics, and traces

A log is one event: audit started, provider failed, cleanup pending. A metric is a number over a set of events: how many audits failed since the process started, or the p95 latency of stored v2 audits. A trace is the path of one request through parsing, retrieval, the model, verification, and the database. Mantis ties that path together with `request_id` and `audit_id`. It does not ship a separate tracing product.

## Structured JSON

Each stderr line is one JSON object with `timestamp` in UTC, `level`, `event`, `service`, and `version`. Other fields appear only when that event has them: `stage`, `duration_ms`, `outcome`, `error_category`, `provider`, `retrieval_backend`, `fallback`, `token_usage`. A newline inside a value is turned into a space so a document cannot forge a second log line.

## Correlation and contextvars

`contextvars` hold the server request id, an optional client correlation id, and the audit id for the current task. The client value is never used as the server id. Another audit running at the same time has its own task and its own values. A new thread does not see those values unless the caller runs it inside `contextvars.copy_context()`. The graph runs on the request task, so the ids stay with the audit. A client may send `X-Request-ID` only when it is 8 to 32 letters, digits, `_`, or `-`. Anything else is replaced.

## Clocks and percentiles

`time.perf_counter` measures a duration. It is not a wall clock, so a step backwards in the system time does not shrink the measurement. The whole audit and each stage are timed separately.

The median and p95 use nearest rank on v2 audits only. With one audit, both numbers are that audit's latency, and the desk says the sample is too small. Under 20 audits, do not treat p95 as a stable service level.

## Errors, tokens, and evaluation

An error rate needs a denominator. Process success rate is succeeded divided by started since this process booted. Stored rows are completed audits only, so SQLite alone cannot show a failure rate.

Token fields are copied from the provider response when it includes them. If it does not, the log says `unavailable`. That is not a measured zero, and the counters are not the remaining free-tier quota.

The citation rate is the share of quotes found on the named page. That is an operational check. It is not a model accuracy score. Benchmark precision and recall stay in the historical report.

## Incidents, SLI, SLO, SLA

An SLI is the measurement, such as the share of audits that emit `audit_completed`. An SLO is the target you choose for that SLI, such as "99 of 100 audits on loopback finish without `audit_failed`". An SLA is a promise to someone else, often with a consequence. Mantis records the SLI ingredients. It does not declare an SLO or an SLA.

`docs/OPERATIONS_RUNBOOK.md` lists what to look at for parsing, retrieval, Groq, Pinecone, latency, money, the database, cleanup, authentication, rate limits, and oversized uploads.

## Why this matters

A wrong pound figure and a failed Pinecone delete look the same if the only output is "500". The event name, the stage, and the two ids say which one happened and which audit to open. They do it without copying the contract into the log.

## Later tools, not this phase

OpenTelemetry can carry the same `request_id` as a span across processes and export it to a collector. Langfuse can store prompts, replies, and scores for later review. Both are out of this phase: they are extra services, and prompts must not be exported until there is a place that is allowed to hold them. The JSON events here are the source those tools would subscribe to.

## Interview answer

"I log JSON to stderr with a server request id and the audit id in context variables, so two audits do not share a line. I time stages with a monotonic clock and I keep v1 rows out of the v2 percentiles. If the provider does not report tokens I write unavailable, not zero. I do not log the PDF, the prompt, or the bearer token."

## Exercise

Write a script that does not import Mantis. Use `logging` and `contextvars`. Bind a request id, log one JSON line with `event`, `request_id`, and `duration_ms` from `time.perf_counter`, then start a second thread and show that it does not see the id unless you pass `contextvars.copy_context()`. Assert the line is one JSON object and that a value containing a newline cannot break into a second object.
