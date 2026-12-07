# Operations runbook

The application version in this preview is `2.0.0-preview.1`. Older example lines below may still show `0.3.0`.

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

## Model and checkpoint incidents

These notes are the response procedure. They are not a paging system. No alert is configured in this repository, and no production service level was measured.

### Provider outage

- Detection: `provider_failure` with `error_category` `provider`, and `GET /health/operations` showing `circuit_open` false while calls fail as `unavailable`.
- Investigation: confirm `execution_mode` on the audit state. An `offline` mode with `degraded` false means live inference was never switched on.
- Containment: leave `MANTIS_LIVE_INFERENCE` unset. Do not point the provider at another vendor.
- Recovery: the rules reviewer continues. A degraded audit says so in the status log.
- Verification: a sample audit finishes with `execution_mode` `offline` and the same citation checks.
- Prevention: keep the default offline. Treat a hosted outage as a reason to stay offline.

### Invalid model responses

- Detection: status text `JSON fallback could not be parsed`, or a mock class `invalid_response`.
- Investigation: the failure class is not retried. The finding list is empty and `workflow_status` can be `model_failed`.
- Containment: do not accept the raw text as a finding.
- Recovery: the verifier still runs on the empty list. No amount is confirmed from the bad payload.
- Verification: the audit response has no new verified finding from that call.
- Prevention: schema validation stays in `parse_discrepancy_payload`.

### Quota exhaustion

- Detection: failure class `quota`. The circuit opens. `circuit_reason` is `quota` on `/health/operations`.
- Investigation: this is the provider account, not `MANTIS_MAX_MODEL_CALLS`.
- Containment: hosted calls stop. There is no fallback to a different paid model.
- Recovery: later calls use the rules reviewer and set `degraded`.
- Verification: `_build_groq` is not called while the circuit is open. The test `test_quota_stops_hosted_inference_without_a_paid_model` covers that with a mock.
- Prevention: a Groq project spend cap and a key that cannot use other models. The process caps do not guarantee the provider will not bill the account.

### Retrieval failure

- Detection: `retrieval_status` `unavailable` on the audit, and the review route.
- Investigation: the log event is `retrieval_completed` with a failure outcome, or the status is `unavailable` with no clause text in the log.
- Containment: the auditor continues with no clauses. The verifier still has the uploaded pages.
- Recovery: fix the index for that audit id. Do not read another audit's index.
- Verification: a second run of the same upload retrieves only that audit's clauses.
- Prevention: the scope filter stays in front of ranking.

### Database failure

- Detection: the job route returns 500, or `enqueue` raises. SQLite lock errors show as `persistence`.
- Investigation: `MANTIS_DATABASE_URL` and whether two processes share one SQLite file.
- Containment: stop the second writer. Do not switch the URL to a hosted database to get past the error.
- Recovery: retry the job after the file is writable. A completed job is not written twice.
- Verification: `GET /api/jobs/{id}` shows one state, and a second complete raises a fence error.
- Prevention: one API process for SQLite. A local PostgreSQL 16 test passed for the job store. That test is not a multi-writer production layout.

### Job backlog

- Detection: `queue_depth` on the process snapshot after `set_gauge` is used, or several `queued` rows in `audit_job`. A missing gauge is null, not a measured zero.
- Investigation: count rows in `queued`. The worker is manual `run_once`, so a backlog means the worker was not called.
- Containment: do not start extra workers against one SQLite file.
- Recovery: call `run_once` until `claim` returns no job.
- Verification: queued count returns to the number of jobs you intentionally left.
- Prevention: the desk's synchronous route does not use this queue.

### Expired leases

- Detection: `lease_lost` and process counter `lease_losses`. The job returns to `queued` from `recover_expired`.
- Investigation: the owner and fence on the row, and whether the heartbeat thread is alive.
- Containment: the expired worker's `complete` raises `FenceError` and does not delete the new owner's files.
- Recovery: the next `claim` runs the job again. That is at-least-once.
- Verification: one stored calculation for the job.
- Prevention: the heartbeat interval stays below the lease.

### Worker crash

- Detection: the process exits during `run_once`. The job stays `running` until the lease time passes.
- Investigation: no `audit_completed` for that job id. Uploads remain until a terminal state.
- Containment: do not mark the job completed by hand.
- Recovery: after the lease expires, `recover_expired` queues it. A new `run_once` finishes it.
- Verification: the PDF directory is removed only after completion or the last failure.
- Prevention: `LeaseHeartbeat.close` joins the thread when `run_once` returns.

### Increased latency

- Detection: `duration_summary` for `job`, `retrieval`, `model`, or `verification`. No samples means `median_ms` is null.
- Investigation: a sample under 20 is labelled too small. Do not treat it as a service level.
- Containment: leave live inference off if the model stage is the slow one.
- Recovery: compare a later sample of at least 20 with the earlier sample. This repository has no measured production target.
- Verification: the stage span or the log `duration_ms` matches the slow stage.
- Prevention: context ceilings and the retrieval top-k stay bounded.

### Unexpected financial results

- Detection: a confirmed amount the source pages do not support, or a total withheld because two rules overlap.
- Investigation: `finding_state`, `impact_confirmed`, and the calculation `effect`. The model note `financial_impact` is not the confirmed amount.
- Containment: an unverified finding does not change rule-checked risk.
- Recovery: correct the documents and run the audit again. Do not edit a stored amount in SQLite to force a figure.
- Verification: the calculator tests, including the penny gate, still pass.
- Prevention: confirmation requires the deterministic calculator and the citation check.

### Suspected prompt injection

- Detection: `Security:` on the status log, from `app/security.py`.
- Investigation: the phrase list is not complete. A miss is not proof the document is safe.
- Containment: page text stays in the untrusted wrapper. It does not select `MANTIS_PROVIDER` or a prompt id.
- Recovery: the verifier still checks quotes against the pages. An instruction in the PDF does not confirm a finding.
- Verification: the injection gate still flags the six coded phrases.
- Prevention: prompt changes go through `app/prompts.py` and the regression tests.

### Checkpoint corruption

- Detection: `AuditCheckpointer.load_error` is set and `persistent` is false.
- Investigation: a file that starts with the SQLite header or a pickle opcode is a legacy file. A JSON file with a bad `sha256` was modified.
- Containment: the process does not load it and does not delete it.
- Recovery: resume in the same process still uses memory. A restart needs a new schema version 1 file, or the audit is run again.
- Verification: `test_legacy_pickle_checkpoint_is_rejected_and_kept` and `test_modified_checkpoint_checksum_is_rejected`.
- Prevention: mode `0o600` on the JSON file. Do not re-enable pickle.

## Proposed alerts

These conditions are a policy for a future collector. None of them is configured, and none of them was fired by an external monitor during this work. The tests assert the counters and the failure classes directly.

| Proposed condition | Signal already in the process | Not a measured service level |
| --- | --- | --- |
| Hosted calls after quota | `circuit_open` true and `circuit_reason` `quota` | No paging rule is deployed |
| Authentication failures | `auth_failures` increasing while live inference is on | No threshold was measured in production |
| Lease loss | `lease_losses` greater than zero during a quiet period | At-least-once is expected after a crash |
| Exporter failure | `exporter_failures` greater than zero | The exporter is memory, so this is a bug, not a collector outage |
| Review backlog | `review_pending` growing and no reviewer workflow | The desk does not assign a person |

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
