# Implementation plan

This is the order of work written before implementation. The published preview is [v2.0.0-preview.1](https://github.com/sai-nithin-battu/mantis/releases/tag/v2.0.0-preview.1) on `main`. The steps below are the plan as written. No application file had been edited when this plan was first committed. Do not treat the steps as unfinished solely because this page still lists them.

When this plan was written, the branch was `develop/v2.0`, and `main` and `v1.0.0` stayed on `d22cd4cc3071baac235c48611629ee747faa997a`. Each step is a conventional commit. Nothing was to be pushed unless that push was approved on its own.

## Step 1 — Audit-scoped retrieval

**Problem:** shared index.

**Change:** add an `AuditScope` and thread it through `index_policy_pages` and `retrieve_policy_clauses`. Memory store becomes a map. Pinecone calls use the audit id as the namespace. `finally` deletes the entry. Generate the audit id before the graph runs.

**Tests:**

- Index policy A under audit `a` and policy B under audit `b`. A query for A’s clause with scope `b` returns nothing.
- Run those two indexes overlapping in time. Both results stay correct.
- A fake Pinecone client records the namespace and is not called with an empty one.
- Raising inside the pipeline still removes the map entry.
- Calling retrieve without a scope fails.

**Done when:** those tests pass with `PINECONE_API_KEY` unset, and the fake client covers the namespace rule.

## Step 2 — Finding states and the confirmed score

**Problem:** one score for two kinds of finding.

**Change:** add `finding_state` as an optional field so v1 JSON still loads. New audits set it. `confirmed_risk_score` counts `verified` and `review_confirmed` only. Store that value in `risk_score` for new rows. Add `unconfirmed_count`. Teach the benchmark’s kept-finding set to use the same helper as the API. Split metrics into new rows and `legacy_audit_count`.

**Tests:**

- A high finding with `verified=false` does not change the confirmed score and increments the review count.
- A verified medium finding adds 15.
- A saved v1 payload without `finding_state` still loads and is not rescored.
- The mock eval and the API helper agree on the planted fake quote.

**Done when:** the desk’s designed fields are present in the API model. The static page is updated so the large number is the confirmed score and unverified cards sit under Needs review.

**Human transitions:** not in this step. `unverified` remains reviewable data. No promote endpoint until a principal identifies a person.

## Step 3 — Calculator

**Problem:** floats and model-written amounts.

**Change:** add the `Decimal` calculator and call it from the offline reviewer and from the verifier, after field extraction. Persist `confirmed_amount`, `formula`, and `model_note`. A money finding with `incomplete` stays `unverified`.

**Tests:**

- `(160.00 - 110.00) * 40` is `2000.00` GBP, `ROUND_HALF_UP`.
- Missing quantity confirms the rate gap only.
- `£` and `$` on the same claim is `incomplete`.
- VAT is computed only when net and rate are both supplied. `100.00` at `20%` is `20.00`.
- A stubbed model note of `£9,999` does not become `confirmed_amount`.

**Done when:** the pos-01 style fixture passes without Groq.

## Step 4 — Citation rule

**Problem:** substring match is too weak, and length alone would still be too weak.

**Change:** normalisation, document and page identity, junk-length gate, claimed numbers must appear in a citation, calculator agreement when money is present.

**Tests:**

- Quote `£` on the right page fails.
- A real Net 30 quote does not support a £160 rate claim.
- A quote split by a newline still matches `£110/hr`.
- A curly apostrophe matches a straight one.
- A quote from page 2 does not verify a page 1 citation.

**Done when:** the old unit tests that used a long real quote still pass, and the new false-accept cases fail closed.

## Step 5 — Network lock

**Problem:** open routes.

**Change:** `MANTIS_EXPOSURE`, startup check, Bearer comparison, principal on the row. Leave `/health` open. Do not put the token in the HTML.

**Tests:**

- Network mode with no token: the app factory raises before serving.
- Wrong and missing tokens get the same 401 body.
- A correct token reaches `GET /api/audits`.
- Local mode does not require a header.
- A test double asserts the compare is `hmac.compare_digest`, not `==`.

**Done when:** those tests pass. The README note, when implementation is allowed to touch it, tells the operator to bind `127.0.0.1` for local mode. That README edit is part of implementation, not this design commit.

## Step 6 — Logs and eval labels

**Change:** `audit_id` on the JSON log. A short comment in the eval script’s output that `--mock` is the verifier layer. Do not edit `BENCHMARKS.md`.

**Tests:** the formatter emits `audit_id`. The mock test still checks the table and checks that the output names the layer.

**Done when:** a grep of the test log shows the id, and the historical benchmark file is unmodified.

## Regression set to keep green

The current offline suite, 25 tests on v1.0.0, must stay green except where a test encoded the old score. Those tests are updated in the same commit as the behaviour, with the old expectation named in the test docstring.

No step calls live Groq or live Pinecone. A later end-to-end model run is a separate approval.

## Suggested commits

1. `fix: isolate policy retrieval by audit id`
2. `fix: score only confirmed findings`
3. `feat: calculate monetary impact with Decimal`
4. `fix: require claim-bearing citations`
5. `feat: require a shared secret in network mode`
6. `docs: label eval layers and log the audit id`

## Out of this plan

The deferred experiments in `docs/ARCHITECTURAL_DECISIONS.md` are not steps 1 to 6. Docker build validation and Azure files are also outside this plan. They need their own approval so they are not mixed into the correctness fixes.
