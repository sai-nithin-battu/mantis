# Architectural decisions

Each decision names the problem, the choice, the options that were set aside, and the consequence. Implementation has not started.

The earlier file `docs/TECHNOLOGY_DECISIONS.md` said Reject for several tools. That meant “not in the core for this upgrade”. It was not a permanent ban. Section “Deferred experiments” below is the rule from here on: a tool can be tried in an isolated experiment with a written pass/fail. It is not imported by the audit path unless a later decision says so.

## ADR 1 — Isolate retrieval by audit id

**Status:** accepted for implementation, not yet coded.

**Problem:** one memory index and one Pinecone index serve every audit.

**Decision:** `AuditScope.audit_id` is the memory-map key and the Pinecone namespace. Retrieval cannot be called without a scope. The index is deleted when the request ends. A remote failure uses a private memory index for that id only.

**Options set aside:** prompt instructions, a metadata filter with no namespace, resetting one global index, adding pgvector.

**Consequence:** policy vectors do not outlive the request. A replay uses the stored citations. Concurrent audits need the existing semaphore and separate map entries, not a lock around one index.

**Security:** the document cannot choose the namespace.

**Skill:** scope on every read, not only on the write.

**Test:** two policies, one process, crossed queries.

**Cost:** £0.

## ADR 2 — Confirmed risk ignores unverified findings

**Status:** accepted for implementation, not yet coded.

**Problem:** the benchmark drops `verified=false` and the API scores it. The desk already shows both labels.

**Decision:** states are `proposed`, `verified`, `unverified`, `review_confirmed`, `review_rejected`, and `legacy`. Only `verified` and `review_confirmed` enter `confirmed_risk_score`. New `risk_score` values use that function. Old rows stay as stored and are labelled v1 when read. Human promotion is specified and not built until a person can be identified.

**Options set aside:** delete unverified findings, keep the v1 score, rescore history.

**Consequence:** the headline number can fall relative to v1 for the same documents. That is the correction. Metrics do not average v1 rows with new rows.

**Security:** an attacker who injects a high finding without a real quote cannot move the confirmed score.

**Skill:** one metric definition across API, storage, UI, and eval.

**Test:** a stubbed high finding with a bad quote leaves the score unchanged and increments `unconfirmed_count`.

**Cost:** £0.

## ADR 3 — Shared secret only in network mode

**Status:** accepted for implementation, not yet coded.

**Problem:** the API has no caller check, and the Terraform file can expose port 8000.

**Decision:** `local` is the default and has no token. `network` exits on startup without a token from `secrets.token_urlsafe(32)` (43 characters). Comparison is `hmac.compare_digest` on SHA-256 digests. The desk stays usable: the operator types the secret into a password field, and the page keeps it in memory for that tab. The token is not embedded in the HTML. The principal is `local` or `shared-secret`.

**Options set aside:** a token in every mode including loopback, a token inside `index.html`, user accounts, RBAC, an identity vendor.

**Consequence:** this is one shared lock. It is not per-user authorisation and it is not enterprise access control. Anyone with the token can read every audit on that deployment.

**Security:** fail closed for network mode. Local mode remains open on the loopback interface by design.

**Skill:** choosing a control that matches a single-operator deployment, and writing down what it does not do.

**Test:** startup without a token in network mode, 401 for a bad token, 200 for `/health`, local mode without a header.

**Cost:** £0.

## ADR 4 — Decimal calculator owns amounts

**Status:** accepted for implementation, not yet coded.

**Problem:** floats in the offline reviewer, and model prose as the impact when Groq is on.

**Decision:** a calculator takes structured inputs and returns `confirmed` or `incomplete` with a formula. Currency mixing is incomplete. VAT is calculated only when net and rate are both present. `model_note` is never copied into `confirmed_amount`. An incomplete money claim cannot be `verified`.

**Options set aside:** an LLM judge, trusting a verified citation as a verified product, keeping `float`.

**Consequence:** some findings that v1 marked verified will become `unverified` when the pounds do not tie out. That is intended.

**Security:** the model cannot set the confirmed amount.

**Skill:** deterministic checks around an extractor.

**Test:** `(160 - 110) * 40` is `2000.00` GBP. Missing hours do not invent a total. A dollar sign beside a pound sign is incomplete.

**Cost:** £0. Standard-library `Decimal`.

## ADR 5 — A quote on the page is not a proved claim

**Status:** accepted for implementation, not yet coded.

**Problem:** substring match, including very short quotes, and a mock eval that pastes the ground truth into the prediction.

**Decision:** normalisation, document id, page id, a minimum size that only blocks junk, the claimed numbers present inside a citation, and agreement with the calculator when money is involved. Evaluation is split into unit, mocked verifier, retrieval, financial, live end-to-end, and adversarial layers. The mock must not be reported as model accuracy. `BENCHMARKS.md` is left unchanged and described as an 11-pack historical run.

**Options set aside:** minimum length as the only new rule, a new eval framework in the core, overwriting `BENCHMARKS.md`.

**Consequence:** recall on a future live run can drop against the historical 100% because the match is stricter. The reports must not be placed in one table without that note.

**Security:** a real sentence from the wrong clause cannot support a number it does not contain.

**Skill:** false accept and false reject, and labelling an evaluation layer.

**Test:** `£` fails. Net 30 cited for a £160 claim fails. A line-broken `£110/hr` passes normalisation.

**Cost:** £0 for the offline layers. Live end-to-end remains an approved, quota-limited run.

## ADR 6 — Log the audit id before adding a tracer

**Status:** accepted as part of the same implementation, not yet coded.

**Problem:** `JsonFormatter` cannot tie a line to an audit.

**Decision:** add `audit_id` to the formatter and to the completion line. Record Pinecone fallback and `cleanup_pending` there.

**Options set aside:** Langfuse, a required OpenTelemetry collector.

**Consequence:** OpenTelemetry can be an experiment later. The core does not import it.

**Skill:** structured logs that a human can grep.

**Test:** one JSON line contains the audit id. No network.

**Cost:** £0.

## Deferred experiments

These are allowed on a separate branch or under a script that the API does not import. Each one has a stop rule. None of them are dependencies of ADR 1 to 6.

| Experiment | Question | Pass | Stop |
| --- | --- | --- | --- |
| In-process job record in SQLite | Can the client poll a job after the POST returns? | One synthetic audit moves from `running` to `succeeded`, and a crash marks it `failed`. | Do not add Redis or a worker fleet if a thread and a row are enough. |
| PostgreSQL and Alembic, compose profile only | Does a second process see the same audit? | Round trip plus a migration up and down. The default `Dockerfile` unchanged. | Stay on SQLite if one process is still the deployment. |
| Local vectors only | Does the private memory index pass the isolation tests with Pinecone unset? | The crossed-audit test passes with no key. | Do not add pgvector unless that test fails for a reason memory cannot fix. |
| MCP read-only process | Can a client list audits through a tool that calls the local API? | The tool uses the same Bearer rule and is a separate process. | Delete it if the token would have to be embedded in a prompt. |
| More synthetic packs in the current eval script | Does the clean-set false-positive rate still rest on one pack? | A new report file with more than three clean packs. `BENCHMARKS.md` untouched. | Do not add Ragas, DeepEval, or Promptfoo to the API. |
| OpenTelemetry to a local collector | Can one span carry `audit_id`? | A local collector shows that span. The default image does not run the collector. | Remove the SDK from the core branch if the log line is enough. |
| Docker build of the current file | Does the existing image serve `/health`? | `docker build` and a local `GET /health`. | No new services in that image. |
| Azure files | Can a template be validated without a subscription? | A local validate command, or a written file with no apply. | No account, no apply, no spend. |

Docling, a reranker, LiteLLM, Ollama, n8n, Presidio, and Langfuse stay out of the core. A later experiment has to name a fixture they would handle that ADR 1 to 6 cannot. A scanned PDF would be the fixture for Docling. A 16 GB machine would be the precondition for an Ollama trial, and the calculator would still own the amounts.
