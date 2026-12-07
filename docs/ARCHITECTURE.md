# Architecture

The published engineering preview is [v2.0.0-preview.1](https://github.com/sai-nithin-battu/mantis/releases/tag/v2.0.0-preview.1) on `main`. The v1.0.0 commit remains `d22cd4cc3071baac235c48611629ee747faa997a`. Sections below "As built" keep the design notes from the upgrade.

## As built

Implemented and exercised locally with hosted inference off:

- FastAPI desk and job API, PyMuPDF parsing, LangGraph workflow, closed-rule reviewer, Decimal verification, SQLite job store, local FastEmbed index, stdio MCP, JSON logs, and in-memory traces.
- Locally tested beyond that suite: the container image, Compose, PostgreSQL 16 for the job tables, and an n8n 1.76.1 synthetic audit. The image was not published.
- Still not a working deployment: Pinecone, pgvector, the Ollama provider, and Azure. Terraform validate passed. Apply was not run.

```mermaid
flowchart TB
  user["Desk or API client"] --> api["FastAPI on loopback"]
  api --> sync["POST /api/audit"]
  api --> jobs["POST /api/jobs"]
  sync --> pipe["LangGraph pipeline"]
  jobs --> sqlite["SQLite job store"]
  worker["Local worker"] --> sqlite
  worker --> pipe
  pipe --> parse["PyMuPDF"]
  pipe --> rules["Rules reviewer"]
  pipe --> money["Decimal verifier"]
  pipe --> deskdb["Desk SQLite record"]
  pipe --> index["Per-audit index"]
  mcp["stdio MCP"] --> sqlite
```

```mermaid
sequenceDiagram
  participant Client
  participant API
  participant Graph
  participant Store
  Client->>API: POST /api/audit PDF bytes
  API->>API: size, type, and path checks
  API->>Graph: parse, review, verify
  Graph->>Store: save the desk record
  API->>Client: audit id, findings, alerts
```

```mermaid
sequenceDiagram
  participant Client
  participant API
  participant SQLite
  participant Worker
  Client->>API: POST /api/jobs plus Idempotency-Key
  API->>SQLite: insert queued job and content hash
  API->>Client: 202 and job id
  Worker->>SQLite: claim with fence
  Worker->>Worker: same pipeline as the desk
  Worker->>SQLite: complete or fail if the fence still matches
```

```mermaid
flowchart LR
  pages["Policy-role pages"] --> chunks["Clause chunks"]
  chunks --> dense["FastEmbed cosine"]
  chunks --> lexical["Local BM25"]
  dense --> fuse["RRF when hybrid is selected"]
  lexical --> fuse
  dense --> result["Top clauses for this audit id"]
  fuse --> result
```

Dense is the default. Hybrid and the overlap rerank were measured and are not the default.

```mermaid
flowchart TD
  start["extractor"] -->|pages have text| auditor
  start -->|no text| insufficient
  start -->|visit guard| terminal
  auditor --> verifier
  verifier -->|conflict, gap, or review reason| review
  verifier -->|otherwise| complete
  insufficient --> stop["END"]
  review --> stop
  terminal --> stop
  complete --> stop
```

The compiled desk graph does not attach a checkpointer. Resume tests use a separate graph and a JSON checkpoint file.

```mermaid
flowchart LR
  finding["Model or rules finding"] --> cite["Quote must be on the named page"]
  cite --> role["Field role must match the document"]
  role --> calc["Decimal ROUND_HALF_UP"]
  calc --> effect{"effect"}
  effect -->|discrepancy| confirmed["impact_confirmed"]
  effect -->|review or information| held["No confirmed loss"]
```

Only `finding_state == verified` changes rule-checked risk. A review row does not verify a finding.

```mermaid
flowchart LR
  client["MCP client over stdio"] --> server["python -m app.mcp_server"]
  server --> guard["Authorised audit id"]
  guard --> fixture["Fixture JSON"]
  guard --> repo["published_audit in SQLite"]
```

There is no list-all tool and no PDF bytes in the repository response.

```mermaid
flowchart TD
  call["get_chat_model"] --> gateway["app.gateway.build_model"]
  gateway -->|default| offline["Rules reviewer"]
  gateway -->|MANTIS_LIVE_INFERENCE=1 and allowlisted model| groq["Groq"]
  gateway -->|ollama| refused["Refused. No local model is installed"]
```

The live branch was not enabled for this release preparation.

```mermaid
flowchart LR
  code["log_event and span"] --> stderr["JSON on stderr"]
  code --> memory["In-memory spans, cap 200"]
  code --> counters["Process counters"]
```

No OTLP endpoint is configured. Logs are not written to a file.

```mermaid
flowchart TB
  subgraph local["Implemented locally"]
    api2["API and one worker"]
    vol["One SQLite file and one upload directory"]
  end
  subgraph proposed["Written, not deployed"]
    aca["Azure Container Apps sketch"]
    blob["Storage account container uploads"]
    pg["Optional PostgreSQL"]
  end
  api2 --> vol
  aca -.-> blob
  aca -.-> pg
```

The application has no Azure Blob adapter. The sketch is not a working deployment. Local PostgreSQL 16 was tested for the job store, and that test is not an Azure database. SQLite is one writer and is not a horizontally scalable database.

## Trade-offs

Deterministic verification sits beside generated findings because a fluent summary can cite the wrong page or the wrong amount. The quote check and the Decimal calculator can reject that output. The cost is coverage: a genuine discrepancy outside the closed rules stays unverified. That is the reason an unsigned label and a rules score are not an accuracy claim for a hosted model.

The job store uses a lease and a fence so a late worker cannot overwrite a newer attempt. The delivery is at-least-once. A crash after the model call and before the commit can run the work again.

One SQLite file keeps the local worker and the API on the same jobs without another service. It also means a second writer is unsupported.

## Current request

```mermaid
flowchart TB
  upload["POST /api/audit"] --> parse["PyMuPDF pages"]
  parse --> orchestration["LangGraph"]
  orchestration --> extract["extractor"]
  extract --> audit["auditor"]
  audit --> index["Shared policy index"]
  index --> verify["Verifier sets verified"]
  verify --> score["Score counts every finding"]
  score --> db["SQLite result JSON"]
```

The picture above is the v1 shape this upgrade started from. Retrieval is now scoped by audit id, and only a verified finding changes the rule-checked risk score.

## Target request

```mermaid
flowchart TB
  upload["POST /api/audit"] --> scope["New audit id and owner"]
  scope --> parse["PyMuPDF pages"]
  parse --> orchestration["LangGraph"]
  orchestration --> extract["extractor"]
  extract --> audit["auditor"]
  audit --> private["Private audit index"]
  private --> calc["Decimal money check"]
  calc --> verify["Citation and claim check"]
  verify --> split["Score and review queue"]
  split --> db["SQLite keeps old rows"]
  split --> drop["Delete this audit index"]
```

## Three kinds of isolation

| Kind | Question | v2.0 decision |
| --- | --- | --- |
| Audit isolation | Can audit B retrieve a clause indexed for audit A? | Implemented for the memory index. Retrieval is scoped by audit id. |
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

The default desk is one process and SQLite. The image and Compose were started locally with a loopback publish. `infra/terraform` describes Azure resources that stay uncreated while `enable_resources` is false. `docs/DEPLOYMENT_VERIFICATION.md` records which of those statements were tested.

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

`app/persistence/pgvector_store.py` describes a `vector` extension and a table. `connect` raises. PostgreSQL 16 was started for the job store. No pgvector query was run.

Docling was not added. PyMuPDF already returns the page text these chunks use. Docling's gain would be layout models, and those models would be downloaded. That cost was not justified by a parse failure in the current PDFs.

## Job store

`POST /api/audit` still parses, runs the graph, and writes the JSON row in `app/database.py`. `POST /api/jobs` only queues. `app/persistence/worker.py` leases one row and runs the same graph off the request. The normalised tables are created by Alembic revisions `0001_initial` and `0002_job_fence`. SQLite is the default engine. PostgreSQL 16 uses the same models behind `MANTIS_DATABASE_URL` and was executed locally, including backup restore. GitHub Actions runs the job-store tests and deselects the backup restore.

A repeated idempotency key is accepted only when the SHA-256 of the filenames and bytes matches. A different upload is HTTP 409. The worker can finish a job only while its fence and lease are current. `renew_lease` extends that lease. A second complete does not insert another calculation. Upload names must be a single PDF filename, and the same 8-file, 8 MB, 16 MB limits apply. The worker deletes the PDF directory when the job completes or fails for the last time. The SQLite rows stay. A failure category is the word `worker`, not the exception text.

```mermaid
flowchart TB
  submit["POST /api/jobs"] --> queue["audit_job queued"]
  queue --> worker["worker thread"]
  worker --> orchestration["Existing pipeline"]
  orchestration --> tables["Audit rows and calculation"]
```
