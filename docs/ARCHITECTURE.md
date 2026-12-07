# Architecture

Design for the five v1.0 weaknesses. No application code has been changed. `main` and the tag `v1.0.0` stay on `d22cd4cc3071baac235c48611629ee747faa997a`.

The graph stays `extractor` → `auditor` → `verifier`. Retrieval, scoring, money, and citation checks are tightened around that graph. They are not replaced.

## Current request

```mermaid
flowchart LR
  upload["POST /api/audit"] --> parse["PyMuPDF pages"]
  parse --> graph["LangGraph"]
  graph --> extract["extractor"]
  extract --> audit["auditor"]
  audit --> index["One shared policy index"]
  index --> verify["verifier sets verified"]
  verify --> score["Risk score counts every finding"]
  score --> db["SQLite result JSON"]
```

The picture above is the v1 shape this upgrade started from. Retrieval is now scoped by audit id, and only a verified finding changes the rule-checked risk score.

## Target request

```mermaid
flowchart LR
  upload["POST /api/audit"] --> scope["New audit id and owner"]
  scope --> parse["PyMuPDF pages"]
  parse --> graph["LangGraph"]
  graph --> extract["extractor"]
  extract --> audit["auditor"]
  audit --> private["Index private to this audit id"]
  private --> calc["Decimal money check"]
  calc --> verify["Citation and claim check"]
  verify --> split["Confirmed score, review queue"]
  split --> db["SQLite, old rows left as stored"]
  split --> drop["Delete this audit's index"]
```

## Three kinds of isolation

| Kind | Question | v2.0 decision |
| --- | --- | --- |
| Audit isolation | Can audit B retrieve a clause indexed for audit A? | Required. This is the defect in the current index. |
| User isolation | Can Alice read Bob's audits? | Not provided. A shared secret has one principal. |
| Tenant isolation | Can organisation A read organisation B? | Out of scope. No tenant id, no per-tenant database. |

Audit isolation does not become user isolation by renaming the key. User isolation needs a separate identity per person. Tenant isolation needs that identity plus a hard boundary in storage and retrieval. Mantis v2.0 implements audit isolation only.

## A. Request-scoped retrieval

### Problem

`_memory_index` in `app/policy_index.py` is one global. `retrieve_policy_clauses` takes a query and no audit id. `main.py` never resets the index. Pinecone writes into one index name. A later audit can be shown an earlier policy. Prompt text cannot fix that. The retriever has to be unable to see the other audit.

### Solution

Create the audit id before indexing, not after the graph returns. Pass an `AuditScope` into indexing and retrieval.

`AuditScope` carries `audit_id`, `owner_principal`, and the document names uploaded on this request. Retrieval refuses an empty `audit_id`. There is no function that searches “the” index.

In memory, the store is a dictionary from `audit_id` to that audit’s `VectorStoreIndex`. Two concurrent audits, which the semaphore already allows, get two entries. A `try` / `finally` around the pipeline deletes that entry even when the graph raises or the client disconnects.

In Pinecone, the namespace is the `audit_id`. A query that forgets the namespace must not run. Metadata still stores `audit_id`, `doc_name`, and `page_number`, but the namespace is the boundary. If Pinecone rejects the namespace or the call fails, the audit uses a new private memory index for that same `audit_id`. It must not write into a shared namespace and it must not read the global memory index.

The index is ephemeral. The citations that matter are copied into the SQLite result. After the result is saved, delete the memory entry and delete the Pinecone namespace. If the remote delete fails, log `cleanup_pending` and the audit id. Do not keep using that namespace.

New audit ids are 128 bits (`secrets.token_hex(16)`). Historical rows that used 12 hex characters stay readable. Cleanup runs in one API process. A second process cannot take the registry lock, so it cannot delete an audit that is still running. An entry is abandoned only when its recorded process id is dead.

PDFs are not stored. Ownership of a document means its pages are tagged with this `audit_id` for the life of the request, and the saved result names the files. The bytes are discarded when the request ends.

Authorisation before retrieval: the scope’s `owner_principal` must be the principal that was authenticated for this request. In local mode that principal is `local`. In network mode it is `shared-secret`. The retriever does not accept a principal supplied by the PDF.

### Alternatives

| Alternative | Why it is not the design |
| --- | --- |
| Tell the model to ignore other policies | The other policy is already in the prompt if retrieval returned it. |
| Metadata filter only | One missed filter searches the whole index. |
| Reset one global index at the start of each request | The second concurrent audit deletes the first audit’s index. |
| A new vector database | The defect is the missing scope, not the engine. |

### Trade-off

Deleting the namespace at the end means a replay cannot re-query Pinecone. The stored citations are the record. That matches the product: the PDF is not kept either. It also protects the free-tier index from filling up.

### Security

A bug that omits the namespace is a cross-audit leak. The function signature makes the scope required so that bug does not compile as a one-argument call. Tests must run two audits in one process.

### Skill

Request-scoped state, and the difference between a prompt rule and an access check.

### Tests

See the regression list in `docs/IMPLEMENTATION_PLAN.md`. No Groq and no live Pinecone. The Pinecone client is a fake that records the namespace.

### Cost

£0. Namespaces use the existing Pinecone account only when a key is already set. The default path is the private memory index.

## B. Findings and risk

### Problem

`benchmarks/run_eval.py` drops findings with `verified=false`. The API keeps them, stores them, and scores them. The desk labels the badge, then displays one risk number that includes both.

A quote on a page is not a confirmed amount. That split is in section E. This section is the policy for how a state is stored and scored.

### States

| State | Meaning | In the confirmed risk score | On screen |
| --- | --- | --- | --- |
| `proposed` | Produced by the model or the offline reviewer. Checks have not finished. | No | Not returned. It exists only inside the graph. |
| `verified` | Citations pass section E and every money claim is confirmed or absent. | Yes | Verified |
| `unverified` | A citation failed, or a money claim could not be confirmed. | No | Needs review |
| `review_confirmed` | A later human accepts an `unverified` finding. | Yes | Confirmed by review |
| `review_rejected` | A later human dismisses it. | No | Dismissed |
| `legacy` | A row saved before this change. `finding_state` is absent. | Do not recompute | Show the stored v1 badge and the stored v1 score, labelled as v1 scoring |

### Transitions

```mermaid
stateDiagram-v2
  [*] --> proposed
  proposed --> verified: citations and money checks pass
  proposed --> unverified: a check fails or inputs are incomplete
  unverified --> review_confirmed: human accept
  unverified --> review_rejected: human dismiss
  verified --> review_rejected: human dismiss
  review_confirmed --> review_rejected: human dismiss
```

Nothing moves to `verified` or `review_confirmed` because a model said so. `review_confirmed` is only a human transition. That endpoint is not part of the first implementation, because there is no per-person identity yet. Until it exists, `unverified` stays in the review list and cannot change the score. The list is the route to a human. It is not an email and it is not a silent promotion.

`verified` on the old boolean remains. New writes set `verified=true` only for `verified` and `review_confirmed`. Old files are not rewritten.

### Scores

`confirmed_risk_score` uses the existing weights, and only `verified` and `review_confirmed`. High is 40, medium is 15, low is 5, capped at 100. The same function is used by the API, the row that is stored, and `mantis_verified` in the benchmark.

`unconfirmed_count` is the number of `unverified` findings. It is not a second score.

For new audits, `risk_score` is stored as the confirmed score so the current desk number matches the rule. The response also includes `confirmed_risk_score` and `unconfirmed_count`.

Old rows keep the score they were saved with. `get_metrics` splits them: averages for new rows, and `legacy_audit_count` for rows with no `finding_state`. Mixing those averages would hide the definition change.

### Alternatives

| Alternative | Why it is not the design |
| --- | --- |
| Delete unverified findings | The reviewer never sees the claim. |
| Keep scoring them | The current bug. |
| Rescore old SQLite rows on read | Changes history. A v1 score would no longer match what the user saw. |

### Skill

One definition of a metric, used in the product and the eval.

### Cost

£0. Schema growth is a new optional field on the JSON already stored in `result_json`. No database server.

## C. Access control

### Problem

Every route in `app/main.py` is open. That is tolerable for one person bound to loopback. It is not tolerable if the process listens on a network, which is what the Terraform security group allows on port 8000.

### Solution

`MANTIS_EXPOSURE` is `local` or `network`. The default is `local`.

Local mode does not require a token. The supported bind is `127.0.0.1`. The design does not put a token in the static page.

Network mode refuses to start unless `MANTIS_API_TOKEN` is set and at least 43 characters, the length of `secrets.token_urlsafe(32)`. A missing or short token is a failed startup, not an open API. Comparison uses `hmac.compare_digest` on the SHA-256 of the provided value and the SHA-256 of the expected value, so the compare length does not follow the guess. The token is read from the environment. It is not written into the image, the Terraform files, git, the HTML, or the browser's persistent storage.

Protected routes are `POST /api/audit`, `POST /api/audit/sample`, `GET /api/audits`, and `GET /api/metrics`. `GET /health` stays open and returns only status, service, and exposure. In network mode the desk asks for the secret in a password field and keeps it in a variable for that tab. The served HTML does not contain the deployment secret. `/docs`, `/redoc`, and `/openapi.json` return 404 in network mode.

The principal stored on the audit is `local` or `shared-secret`. The history list is the whole database for this one process. It is not a tenant filter. There are no roles.

Rate limiting stays at two concurrent audits. API routes also count against an in-process limit of 30 requests a minute (`MANTIS_RATE_LIMIT_PER_MINUTE`). It is not shared across machines and it is not Redis. It does not measure a provider quota.

### What a shared secret is not

Anyone who has the token can upload, read every audit, and spend the Groq quota. There is no per-person revocation, no read-only role, and no audit trail of which person called. Rotation means changing the one secret and restarting. This is a network lock, not enterprise access control, and not RBAC.

Individual user authentication would give each person an identity and could attach `owner_principal` to that person. RBAC would then allow a reviewer to confirm findings without allowing that person to read another tenant. Neither is required to close the open port. Both are a later design if more than one person uses a deployment.

### Skill

Fail closed, and saying precisely what an attacker with the secret can still do.

### Cost

£0. No identity service.

## D. Deterministic money

### Problem

`review_tagged_text` in `app/offline.py` uses binary floats. The Groq path never calls it. `financial_impact` on that path is model text, and the desk can present it as the impact.

### Solution

A calculator owns the amounts. The model may name the fields and the pages. It does not own the result.

Amounts are `Decimal`. Currency is an ISO code. v2.0 calculates GBP only. A mix of `$` and `£` is incomplete. There is no conversion.

The calculator supports:

- contracted rate, invoiced rate, and quantity in the stated unit
- travel charge against a cap
- late-fee percentage against a stated maximum
- invoice total against a stated approval threshold
- VAT only when the document states both the net amount and the rate

Rounding for money is two decimal places, `ROUND_HALF_UP`. A percentage is one decimal place. The formula is stored, for example `(160.00 - 110.00) * 40`.

Each input is a structured value plus the document, page, and quote it came from. If hours are missing, a per-hour gap can be confirmed and the total impact is `incomplete`. Missing or ambiguous numbers are not guessed. The finding stays `unverified` for review.

The model’s sentence is stored as `model_note`. The confirmed amount is `confirmed_amount`, and only when the calculator status is `confirmed`. The UI shows the confirmed amount as the impact. It shows `model_note` as model text, not as the money.

The offline regexes become a way to fill the calculator inputs. They stop being a second, float-based answer.

### Alternatives

| Alternative | Why it is not the design |
| --- | --- |
| Trust `financial_impact` when the citation verified | The citation can be real and the multiplication wrong. |
| Call an LLM judge | That is another unverified model. |
| Keep floats | `0.1 + 0.2` is already the wrong tool for pounds. |

### Skill

Separating extraction from a checkable calculation.

### Cost

£0. The `decimal` module is in the standard library.

## E. Citations and evaluation

### Problem

`citation_is_supported` returns true when the normalised quote is a substring of the named page. The quote `£` passes. A true sentence that does not contain the claimed number also passes. `--mock` copies the labelled quotes into the prediction and then scores them. That is a verifier test. It is not model accuracy. The historical table in `BENCHMARKS.md` is one live run of 11 packs.

### Citation rule

All of these are required:

1. Normalise case, whitespace, dashes, and pound-sign variants.
2. The document name and the 1-based page must match.
3. The quote is at least 20 normalised characters and at least four words. This only rejects junk. It does not prove the claim.
4. The quote is a substring of that page after normalisation.
5. Every number and currency amount in the finding summary appears in at least one citation on that finding.
6. If the calculator produced a confirmed amount, that amount is the amount in the finding, and the calculator’s inputs appear in the citations.

A quote that is on the page but does not contain the claimed number leaves the finding `unverified`. Example: the page contains both `£110/hr` and `Payment terms are Net 30`. A finding that says the rate is £160, cited only with the Net 30 sentence, fails.

False rejects to keep passing: a line break between `£110` and `/hr`, and a curly apostrophe. Normalisation joins whitespace and straightens apostrophes. The quote does not have to be the whole page.

### Evaluation layers

| Layer | What it may claim | What it must not claim |
| --- | --- | --- |
| Unit tests | Normalisation, `Decimal`, state transitions | That the model is accurate |
| Mocked verifier tests | The verifier drops a planted fake quote | End-to-end precision |
| Retrieval tests | Audit A cannot retrieve audit B | That the auditor understood the policy |
| Financial tests | The pos-01 style fixture yields the expected `Decimal` | That Groq extracted the fields |
| End-to-end model evaluation | A live graph run, dated, with the command and the pack count | A comparison that pretends `--mock` was that run |
| Adversarial tests | The scanner saw the phrase and the breach was still reported | General injection immunity |

`BENCHMARKS.md` stays as it is. Reports that cite it must say: 11 packs, one expected finding on the positive packs, quote-in-text matching, three clean packs, and the mock path does not call the model. A future live run is written to a new file. It does not replace that history.

Copied ground truth is allowed inside the mocked verifier test. It is not allowed as the prediction in an end-to-end accuracy report.

### Skill

Writing down what a number was allowed to mean.

### Cost

£0 for the unit, mock, retrieval, and financial layers. A live model run uses the existing Groq free tier and needs a separate approval. It stops if the quota is exhausted.

## Logging

The completion log and the JSON formatter include `audit_id`. A Pinecone fallback logs that it used the private memory index. Traces stay in this process. See the model gateway section.

## Deployment shape

The running desk is one process and SQLite. `Dockerfile` and `docker-compose.yml` describe a non-root image and a loopback publish. They were not built or started. `infra/terraform` describes Azure resources that stay uncreated while `enable_resources` is false. `docs/DEPLOYMENT_VERIFICATION.md` records which of those statements were tested.

## What stays

FastEmbed `BAAI/bge-small-en-v1.5`, the offline reviewer, the phrase scanner, the Docker file, the GitHub Actions test job, and the unapplied Terraform files. The memory index now stores clause chunks from `app/chunking.py`. The Pinecone path still uses the LlamaIndex sentence splitter and was not called.

## Workflow

The audit graph is a deterministic workflow with one model call inside the auditor node. The extractor, verifier, review record, and terminal nodes do not choose their own next step, and the model cannot choose it either.

```mermaid
flowchart TD
  startNode[extractor] -->|pages have text| auditor
  startNode -->|no text| insufficient
  startNode -->|too many steps| terminal
  auditor --> verifier
  verifier -->|needs judgement| review
  verifier -->|nothing to judge| complete
  insufficient --> finishNode[end]
  review --> finishNode
  terminal --> finishNode
  complete --> finishNode
```

`node_visits` stops a run after eight steps. The auditor tries the structured call and, on failure, one JSON parse. It does not loop. `workflow_status` records the path. Job status remains in the job tables. The graph checkpoint does not set that status.

A review row stores the automated finding state beside a later decision of `pending_review`, `approved`, `rejected`, or `needs_more_evidence`. Approval does not set `finding_state` to `verified`. The shared secret does not name the reviewer, so the stored reviewer is `unattributed`.

Interrupt and resume use a checkpointer and `enable_interrupt`. The desk path leaves that flag unset, so a review is recorded and the audit still returns. `langgraph-checkpoint-sqlite` is not installed. The supported saver is LangGraph's in-memory saver. `app/checkpoints.py` can also write schema version 1 JSON with a SHA-256 and mode `0o600`. A legacy pickle file is refused and left on disk. A checksum mismatch is refused. Resume inside one process uses memory. A new process recovers only a file this schema wrote. `discard` removes one audit from that file. It is not a second job queue.

When the context pack is incomplete, a confirmed financial finding stays confirmed only if every omitted page is still in the uploaded pages and none of those pages states a different sterling amount. A page the verifier cannot read, or a different amount on a page the model did not see, sends the finding to review.

## Model gateway

`app/gateway.py` selects the reviewer. The default is the offline rules reviewer in `app/offline.py`. Hosted Groq runs only when `MANTIS_LIVE_INFERENCE=1`, `MANTIS_PROVIDER=groq`, the model is `openai/gpt-oss-120b` or `openai/gpt-oss-20b`, and `GROQ_API_KEY` is set. Unknown providers are rejected. Authentication and quota failures are not retried. Quota opens an in-process circuit and later hosted calls use the rules reviewer with `degraded` set. That output is not recorded as a successful model inference. A mock provider exists for tests. Ollama is refused unless a local server is already running, and this build does not call it. LiteLLM is not a dependency.

`app/prompts.py` versions the auditor instruction. The record is an id, a version, a SHA-256, the model name, and the evaluation label. Page text is not stored in that record and cannot select the provider.

`app/tokens.py` records characters, a character estimate, a local `cl100k_base` count when tiktoken is already installed, and provider-reported counts when a response includes them. The estimate is not the provider's context limit.

`app/telemetry.py` writes spans to an in-memory exporter. It does not read an OTLP endpoint. `app/observe.py` keeps process counters. A duration with no samples has a null median. Queue depth is null until a gauge is set. Audit ids stay on spans and logs, not on metric labels.

## Tools and MCP

`app/tools.py` runs five tools inside a server-built `AuditScope`: retrieve candidate clauses, summarise that audit, check one quote, calculate a figure, and read the trusted job id. Arguments cannot carry an audit id. Each tool stops after eight calls. A calculation is not a confirmed finding.

`python -m app.mcp_server` speaks MCP over stdio for the audit id in `MANTIS_MCP_AUDIT_ID`. `MANTIS_MCP_SOURCE=fixture` reads a fixture file. `MANTIS_MCP_SOURCE=repository` reads one stored audit from the job database. There is no tool that lists other audits, and the repository mode does not return PDF bytes or a stored quote. It does not open a port. The tested tools are `get_audit_summary`, `get_verified_findings`, `get_evidence_reference`, and `get_audit_job_status`. The response field `source` says which mode answered.

## Retrieval

```mermaid
flowchart LR
  page["PyMuPDF page text"] --> chunks["clause chunks"]
  chunks --> lexical["BM25 list for this audit"]
  chunks --> dense["FastEmbed memory index for this audit"]
  lexical --> rank["selected strategy"]
  dense --> rank
  rank --> context["context window"]
```

The default strategy is `dense`. `MANTIS_RETRIEVAL_STRATEGY` can select `lexical`, `hybrid`, or `hybrid_rerank`. Candidates are filtered to the audit id and the uploaded filenames before ranking. Clause ids are a hash of audit, document, page, and text. They do not include the rank.

A monetary clause is kept in the model context even when the character budget is full. The response then sets `context_limited`. Rule checks still read the uploaded pages.

`app/persistence/pgvector_store.py` describes a `vector` extension and a table. `connect` raises. No PostgreSQL server was started, and no pgvector query was run.

Docling was not added. PyMuPDF already returns the page text these chunks use. Docling's gain would be layout models, and those models would be downloaded. That cost was not justified by a parse failure in the current PDFs.

## Job store

`POST /api/audit` still parses, runs the graph, and writes the JSON row in `app/database.py`. `POST /api/jobs` only queues. `app/persistence/worker.py` leases one row and runs the same graph off the request. The normalised tables are created by Alembic revisions `0001_initial` and `0002_job_fence`. SQLite is the tested engine. PostgreSQL is the same models behind `MANTIS_DATABASE_URL` and has not been executed here.

A repeated idempotency key is accepted only when the SHA-256 of the filenames and bytes matches. A different upload is HTTP 409. The worker can finish a job only while its fence and lease are current. `renew_lease` extends that lease. A second complete does not insert another calculation. Upload names must be a single PDF filename, and the same 8-file, 8 MB, 16 MB limits apply. The worker deletes the PDF directory when the job completes or fails for the last time. The SQLite rows stay. A failure category is the word `worker`, not the exception text.

```mermaid
flowchart LR
  submit["POST /api/jobs"] --> queue["audit_job queued"]
  queue --> worker["worker thread"]
  worker --> graph["existing pipeline"]
  graph --> tables["stored audit, findings, evidence, calculation"]
```
