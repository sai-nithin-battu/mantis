# Core engineering report

Published status: [v2.0.0-preview.1](https://github.com/sai-nithin-battu/mantis/releases/tag/v2.0.0-preview.1) is on `main`. The report below records the work as it stood on `develop/v2.0`. Phases A to C are committed locally on `develop/v2.0`. Phase A is `5b98aae`, Phase B is `44941e5`, and Phase C is `94f92ab`. Phase D is local commit `6831aec`. Phase E, structured logs, is implemented and not committed. No live Groq or Pinecone call was made. Additional spend is £0. `main` and the tag `v1.0.0` remain at `d22cd4cc3071baac235c48611629ee747faa997a`. Nothing had been pushed when this report was written.

## Phase A — audit isolation

### Problem

Policy retrieval used one in-memory index for the process and one Pinecone index name. A second audit could retrieve the first audit's clauses. The audit id was created only after the graph finished, so it could not scope indexing.

### What changed

- `app/scope.py` creates `aud_` plus 32 hex characters (128 bits) and also accepts a historical 12-hex id for old rows and cleanup. SQLite still stores whatever id the audit was saved with.
- `app/policy_index.py` stores one memory index per audit id. Pinecone upsert, query, and delete receive that id as the namespace. A remote failure uses only that audit's memory index.
- `app/main.py` creates the scope before parsing and calls `release_audit_index` in `finally`.
- Startup takes a single-process lock, then reaps only registry entries whose process id is dead. A live process, a missing process id, and a corrupt registry do not cause a delete.
- The graph refuses to index or retrieve when the state has no server audit id.

This is audit isolation. It is not user isolation and it is not tenant isolation. Tests that replace `_pinecone_upsert`, `_pinecone_retrieve`, or `_pinecone_delete_namespace` do not establish live Pinecone isolation.

### Tests recorded with the reliability review

`PYTHONPATH=. python3 -m pytest -q` on 6 December 2026, before Phase B: **38 passed in 3.30s**. Python 3.12.3. No live Groq or Pinecone call was made. That is the result recorded for commit `5b98aae`. It is not the historical GitHub Actions result of 25 passed.

## Phase B — citation verification and confirmed risk

### Problem

v1 treated a quote found on the named page as enough to count the finding in the risk score. A short or unrelated sentence, a wrong number, or a quote from the wrong document could still raise the score. Old SQLite rows were scored under that rule and must keep the score they stored.

### What changed

Verification now has three separate questions.

1. **The quote exists.** `citation_is_supported` requires the normalised quote to be a substring of the named document and page. The quote must be at least 20 characters, and either four words or a line that contains a digit. `Invoice total: £27,500.` passes. `£900` does not. Existence is not claim correctness.
2. **The evidence is relevant.** `assess_claim` looks for the fields the sentence names, such as a billed hourly rate and a contracted hourly rate. A travel sentence cited with rate lines is not relevant.
3. **The claim is validated.** The same function accepts only a closed list of sentences. The billed value must come from a billed line, and the stated value from a contracted line. Reversed roles, conflicting citations, and a line that contains "unless" stay unconfirmed. £1,200.00 and £1200 are the same amount. Copying a quotation into the summary is not a validated claim. Severity is not evidence.
4. **Anything else is an unconfirmed observation.** `finding_state` is `unverified`, with a `review_reason`. That does not mean the observation is false. `calculate_risk_score` ignores it. `review_confirmed` is reserved and scores 0.

New audits are saved with `scoring_label="confirmed"`, `confirmed_risk_score` equal to `risk_score`, and `unconfirmed_count`. `impact_confirmed` is always false. `financial_impact` is a reported figure, not a confirmed calculation. Phase C owns confirmed amounts.

A stored v1 record has no `scoring_label`. Loading it does not rescore it. Metrics average `confirmed_risk_score` only for rows labelled `confirmed`, and they report `legacy_audit_count` separately. `total_audits` still counts every row.

The desk labels a new score "Rule-checked risk" and states that the score is not a guarantee of complete audit correctness. Validated findings and unconfirmed observations are listed separately. Needs review does not describe those observations as false. A citation is labelled as found on the page, not found, or stored. A v1 record is labelled "v1 risk score" and keeps its stored badges.

The mock evaluation plants the source quotes as the finding summary, then adds one quote that is not in the document. It checks that the verifier drops that planted quote. It does not measure the live model. `BENCHMARKS.md` was not edited.

### Tests in this session

`PYTHONPATH=. python3 -m pytest -q` on 6 December 2026, after the claim review: **49 passed in 3.25s**. Python 3.12.3. `GROQ_API_KEY` and `PINECONE_API_KEY` were unset by `tests/conftest.py`. This is not the historical CI result and it is not a new live benchmark.

## Phase C — deterministic money

### Problem

The offline reviewer multiplied rates with `float`. On the Groq path, `financial_impact` was whatever text the model returned. A citation could be real and the pound figure still wrong.

### What changed

`app/money.py` is the only place that produces a confirmed amount. It uses `Decimal` and rounds to pence with `ROUND_HALF_UP`. The supported calculations are a unit-rate overcharge, a spending limit or cap, and VAT when both the net amount and the rate are present. GBP only. Mixed currencies are not converted.

£160 against £110 for 10 hours is a confirmed discrepancy of £500.00. The same rates with no quantity leave a £50.00 unit difference and an unconfirmed total. A £500 cap and £650 of eligible spend is a confirmed discrepancy of £150.00. Net £100 at 20% VAT calculates £20.00. That VAT figure is information, not a loss, and it is excluded from the confirmed total. A zero difference is a valid calculation and is not a financial violation. A lower invoiced rate stays in review because it may be a credit note. Zero quantity is not replaced with one. NaN, Infinity, excessive scale, and amounts above £1 trillion stay in review. A quantity from another invoice is not applied to the rate.

The same loss on the same invoice is counted once. The same loss on a second invoice is counted again. When two different rules apply to the same document and page, the confirmed total is withheld because the losses may overlap.

Each input keeps its document, page, and quote. `impact_confirmed` is true only when the calculation status is `confirmed` and those quotes are on the named pages. `financial_impact` remains the reported figure. `confirmed_financial_total` adds confirmed GBP amounts once each.

The offline reviewer and the verifier both call `calculate`. A late-fee percentage can still be a validated claim. It does not become a confirmed GBP amount.

### Tests in this session

`PYTHONPATH=. python3 -m pytest -q` on 6 December 2026, after the financial review: **64 passed in 3.53s**. Python 3.12.3. No live Groq or Pinecone call was made. Additional spend is £0. This is not the historical CI result and it is not a new live benchmark. Phase C is local commit `94f92ab`. The evaluation quote check is local commit `d283e63`.

## Phase D — shared secret for network mode

### Problem

Every route was open. That is acceptable only for one operator on loopback. A published port would let a stranger upload documents, read audit results, and spend the model quota.

### What changed

`MANTIS_EXPOSURE` is `local` or `network`. The default is `local`. Local mode does not check a token. `python -m app.serve` binds to `127.0.0.1` and refuses a public bind in local mode. Direct Uvicorn does not run that check, and the process cannot change a socket it did not open. Localhost is not an authentication boundary.

Network mode also refuses placeholder and low-variety tokens. Length is not entropy. `X-Forwarded-Proto` and `X-Forwarded-Host` are ignored unless the immediate peer is in `MANTIS_TRUSTED_PROXIES`. Uploads stop at 8 MB each and 16 MB in total, before parsing. More than 40 pages is rejected before page text is read. Embedding stops before FastEmbed when the estimated chunk count is over 80. There is no timeout that cancels parsing or an embedding already in progress. The image was built later on the remote builder. The container command uses network mode, `MANTIS_BIND=0.0.0.0`, and a host publish of `127.0.0.1:8000:8000`.

Network mode calls `assert_configuration()` before serving. A missing token, a token shorter than 43 characters, or any other exposure value refuses to start. Callers send `Authorization: Bearer`. The comparison is `hmac.compare_digest` on SHA-256 digests. A missing, wrong, or malformed header gets the same 401 body. The secret is not read from the query string.

The desk stays usable. When `/health` reports `network`, the page shows a masked text field. The value is kept in a variable for that tab and sent as a bearer header. It is not written into the HTML and it is not stored with `localStorage` or `sessionStorage`.

`/docs`, `/redoc`, and `/openapi.json` return 404 in network mode. `/health` stays public and returns status, service, and exposure only. An `Origin` that does not match this host is refused with 403. That check is not authentication. Network mode on a host other than loopback or the test client requires HTTPS.

Uploads over 8 MB and files that are not PDFs are rejected before the pipeline. API routes share an in-memory limit of 30 requests a minute. Two audits can run at once. `MANTIS_MAX_AUDITS` can stop further audits in this process. None of these limits is a provider quota, and none is shared across processes. There is no Redis.

`review_confirmed` has no route. The shared secret is not a reviewer.

### Tests in this session

`PYTHONPATH=. python3 -m pytest -q` on 6 December 2026, after the security review: **74 passed in 3.63s**. Python 3.12.3. `GROQ_API_KEY` and `PINECONE_API_KEY` were unset. No live Groq or Pinecone call was made. Additional spend is £0. This is not the historical CI result.

## Phase E — structured logs

### Problem

A failure and a slow audit were plain sentences. Two concurrent audits could not be separated in the log, and the monitoring averages mixed nothing about failures, fallbacks, or tokens because those were not recorded.

### What changed

Stderr is one JSON object per line: UTC time, level, event, service, and version, plus the stage, duration, outcome, and error category when that event has them. Every request gets a new server `request_id`. A valid client token is stored separately as `client_correlation_id`. Both sit in `contextvars` for the request task, including a sync endpoint running on the worker thread. A thread started without a copied context does not see them. Newlines in values are flattened. A logging fault does not replace the audit error. Stored `latency_ms` is the time from parsing through persistence. `pipeline_completed` is only the graph. Median and p95 are nearest-rank over those stored v2 rows, and the note says they are not a live benchmark. Fewer than 20 rows is called out. Token totals stay null when usage was not reported.

The audit path records start, parse, index, retrieval, inference, citation verification, the financial outcome, persistence, completion, failure, and cleanup. Authentication rejects and limit rejects are events. Provider failures and local fallbacks are events. Token counts are stored only when the provider reports them. Otherwise the field is `unavailable`, not zero.

`/api/metrics` keeps v1 rows in `legacy_audit_count`. Median, p95, citation rate, finding counts, and confirmed-loss counts use v2 rows. The citation rate is quotes found on the page, not model accuracy. Percentiles from fewer than 20 v2 audits are labelled as a small sample. Process counters cover failures, fallbacks, auth failures, rate limits, and tokens since this process started. They are not a provider quota. The process does not open a log file.

### Tests in this session

`PYTHONPATH=. python3 -m pytest -q` on 6 December 2026, after the logging work: **81 passed in 3.58s**. Python 3.12.3. `GROQ_API_KEY` and `PINECONE_API_KEY` were unset. No live Groq or Pinecone call was made. Additional spend is £0. This is not the historical CI result. Phase E is not committed.

## Evaluation design

The v2 evaluation design is in `docs/EVALUATION_ARCHITECTURE.md` and the four notes beside it. It is not implemented. `BENCHMARKS.md` was not edited. No live Groq or Pinecone call was made.

## Not started

The evaluation framework itself, PostgreSQL, MCP, OpenTelemetry, and Langfuse.
