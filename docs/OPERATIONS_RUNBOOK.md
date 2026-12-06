# Operations runbook

Mantis writes one JSON object per line to stderr. It does not open a log file. Keep the collector's retention short, for example 14 days, and cap the volume. A line never includes the bearer token, API keys, the PDF, the prompt, the model reply, or a source quotation.

Two ids tie a line to one audit:

- `request_id` is always minted by the server for that request. Two calls that send the same client value still get different server ids.
- `client_correlation_id` is set only when `X-Request-ID` matches `^[A-Za-z0-9_-]{8,32}$`. It is not the server id. The response returns it as `X-Correlation-ID`.
- The supported launcher disables the Uvicorn access log. A direct Uvicorn process can still log the request line, so secrets must not be placed in URLs. SDK loggers are held at WARNING.
- `audit_id` is the server id for that audit, `aud_` plus 32 hex characters.

`duration_ms` on `audit_completed` is the whole audit. The same field on `document_parsing_completed`, `indexing_completed`, `retrieval_completed`, `model_inference_completed`, or `citation_verification_completed` is that stage only. Both use `time.perf_counter`. A stage duration is not cancelled work: this process does not abort a PDF parse or an embedding that has already started.

## Trace one failed audit

```text
{"timestamp":"2026-12-06T21:40:00Z","level":"INFO","event":"audit_started","service":"mantis","version":"0.3.0","stage":"api","outcome":"started","request_id":"req-desk-01","audit_id":"aud_0123456789abcdef0123456789abcdef"}
{"timestamp":"2026-12-06T21:40:01Z","level":"INFO","event":"audit_failed","service":"mantis","version":"0.3.0","stage":"pipeline","outcome":"error","error_category":"internal","duration_ms":840,"request_id":"req-desk-01","audit_id":"aud_0123456789abcdef0123456789abcdef"}
{"timestamp":"2026-12-06T21:40:01Z","level":"INFO","event":"cleanup_completed","service":"mantis","version":"0.3.0","stage":"cleanup","outcome":"ok","request_id":"req-desk-01","audit_id":"aud_0123456789abcdef0123456789abcdef"}
```

Search stderr for that `audit_id`, then for the same `request_id`. The response header `X-Request-ID` is the same id. `error_category` is a fixed label. The exception text is not in the line.

## Incidents

### Document parsing failures

- Symptoms: HTTP 400, event `audit_failed` with `stage` `parse` and `error_category` `parse`. No `model_inference_completed` line for that audit.
- Likely causes: the file is not a PDF, it is encrypted, it has more than 40 pages, or the extracted text is over the character budget.
- Investigate: confirm the `audit_id` has `document_parsing_completed` missing and `audit_started` present.
- Recovery: ask for a smaller, unencrypted PDF. Do not raise the cap to force a document through.
- Escalate when: valid sample PDFs start failing the same way after a parser upgrade.

### Retrieval failures

- Symptoms: `retrieval_completed` with `outcome` `skipped`, or `local_fallback_activated` with `provider` `pinecone`.
- Likely causes: the audit id was missing, Pinecone returned an error, or `PINECONE_API_KEY` is unset so memory was used on purpose.
- Investigate: `retrieval_backend` is `memory` or `pinecone`. A memory result with no fallback event means Pinecone was not configured. That is not an outage.
- Recovery: leave the key unset to stay on the private memory index. If the key is set and every audit falls back, stop sending traffic that depends on Pinecone and fix the key or the network. Do not point the index at another audit's namespace.
- Escalate when: fallback starts while the key has not changed and the desk was previously retrieving from Pinecone.

### Groq unavailability

- Symptoms: `provider_failure` with `provider` `groq`, then either a second model (`fallback` `secondary-model`) or `audit_failed`.
- Likely causes: the primary model is down, rate limited, or the key is rejected.
- Investigate: count `provider_failure` in the process metrics. `token_usage` stays `unavailable` when the provider sends no counts. Do not read a missing count as zero.
- Recovery: the router already tries `openai/gpt-oss-20b` unless `GROQ_MODEL` disabled that. Unset `GROQ_API_KEY` to use the rules review. That is `local_fallback_activated` with `provider` `offline`.
- Escalate when: both models fail and the rules review is not an acceptable result for the operator.

### Pinecone unavailability

- Symptoms: `local_fallback_activated` with `provider` `pinecone` and `retrieval_backend` `memory`.
- Likely causes: network, key, or index error. The audit continues on a private memory index.
- Investigate: one fallback event per index or retrieval, not per chunk.
- Recovery: same as retrieval. The memory index is deleted on cleanup for that audit id.
- Escalate when: memory fallback coincides with `cleanup_pending`, so remote vectors may remain.

### Unexpected fallback

- Symptoms: `fallbacks` in `/api/metrics` under `process` increases while the operator expected Groq and Pinecone.
- Likely causes: a missing key in this process, or a provider error.
- Investigate: `provider` on the fallback event. `offline` means no Groq key. `pinecone` means the vector call failed. `secondary-model` means the primary Groq model failed.
- Recovery: restore the intended key and restart the one process. Restarting clears the in-memory counters. Stored audits remain.
- Escalate when: fallback continues after a restart with the keys present.

### High audit latency

- Symptoms: `audit_completed` `duration_ms` is far above the recent v2 median. The desk shows median and p95 only for v2 rows, and it says when the sample is under 20.
- Likely causes: a large but still allowed PDF, a slow model, or embedding on CPU.
- Investigate: compare stage durations for the same `audit_id`. Parsing, index, retrieval, inference, and verification are separate. v1 rows are not in the p95.
- Recovery: retry one audit. Two audits can run at once; a third receives 429. There is no timeout that cancels the running audit.
- Escalate when: p95 stays high across 20 or more v2 audits after the model and documents are unchanged.

### Financial validation failures

- Symptoms: `financial_calculation_completed` with `outcome` `review`. The API still returns the audit. The confirmed total may be withheld.
- Likely causes: missing quantity, mixed currency, overlapping rules, or a quote that is not on the page. The log does not contain the amount or the quote.
- Investigate: open the audit in the desk. The finding carries the review reason. Do not treat `outcome` `review` as a confirmed loss.
- Recovery: no data repair. The calculation is deterministic. A code change is required if the rule itself is wrong.
- Escalate when: a known sample invoice changes from a confirmed discrepancy to review without a document change.

### Database errors

- Symptoms: HTTP 500 with "could not be saved", `audit_failed` `error_category` `persistence`.
- Likely causes: the SQLite file is not writable, or the disk is full. `MANTIS_DB_PATH` selects the file.
- Investigate: the audit id was not committed. Process `audits_failed` increased. `audits_succeeded` did not.
- Recovery: restore write access and run the audit again. Do not copy another environment's database over this one.
- Escalate when: new audits fail to save and the file permissions have not changed.

### Failed index cleanup

- Symptoms: `cleanup_pending` and process `cleanup_failures`. The audit result may already be saved.
- Likely causes: Pinecone delete failed. The memory index for that id is still dropped.
- Investigate: the line includes `audit_id` and `request_id`. It does not include vector contents.
- Recovery: a later successful delete of that namespace is safe. Do not delete any namespace that is not an `aud_` id from this deployment.
- Escalate when: `cleanup_pending` repeats for new audits.

### Authentication failures

- Symptoms: HTTP 401, event `authentication_rejected`, process `auth_failures`. The body is `Unauthorised.` The token is not in the line.
- Likely causes: missing header, wrong secret, or a placeholder that never started the process.
- Investigate: network mode only. Local mode does not emit this event for a missing header. Confirm `exposure` on `/health`.
- Recovery: rotate by changing `MANTIS_API_TOKEN` to a new `secrets.token_urlsafe(32)` value and restart every process. The old secret stops at restart. There is no per-person revocation.
- Escalate when: failures continue from the operator's own desk after a restart with a known-good secret.

### Rate-limit violations

- Symptoms: HTTP 429, `resource_limit_exceeded`, process `rate_limit_rejections` or `limit_rejections`.
- Likely causes: more than `MANTIS_RATE_LIMIT_PER_MINUTE` API calls in one process, two audits already running, or `MANTIS_MAX_AUDITS`.
- Investigate: the event `stage` is `api`. These counters are memory for this process only. They are not the Groq quota.
- Recovery: wait, or restart the process to clear the in-memory window. Restart does not raise the provider quota.
- Escalate when: a single operator on loopback hits the limit during normal desk use.

### Resource exhaustion

- Symptoms: HTTP 413, or HTTP 400 for page or text limits. `resource_limit_exceeded` or `audit_failed` with `error_category` `limit` or `parse`.
- Likely causes: body over 16 MB, a file over 8 MB, more than 40 pages, text over the character budget, or a policy over 80 estimated chunks.
- Investigate: no `model_inference_completed` should follow a rejected upload. The read stops at the byte cap.
- Recovery: split the document. Do not disable the cap on a shared deployment.
- Escalate when: the bundled sample pack starts returning 413.

## What the metrics mean

`/api/metrics` has two sources.

Stored rows, all time, SQLite:

- `total_audits` counts every saved row, including v1.
- `legacy_audit_count` is rows that are not v2 (`scoring_label` is not `confirmed`).
- `confirmed_audit_count`, `avg_latency_ms`, `avg_risk_score`, `avg_verification_rate`, median, and p95 use v2 rows only.
- `avg_verification_rate` is citations found on the page. It is not model accuracy.
- `verified_findings`, `unconfirmed_observations`, and `confirmed_financial_calculations` are sums over v2 rows.
- Failed audits are not rows. There is no stored success rate.

This process, since start, memory:

- `process.audits_started`, `audits_succeeded`, `audits_failed`, and `success_rate` (`succeeded / started`, or null when nothing has started).
- Provider failures, fallbacks, auth failures, rate-limit rejections, other limit rejections, cleanup failures, and inference requests.
- `token_usage` is `measured` only when every inference reported tokens. Otherwise it is `unavailable`, and the token fields are null. Null is not zero and not the remaining free tier.
