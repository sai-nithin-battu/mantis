# Threat model

Assets, actors, and the controls in this process. Shared-secret access is implemented. It is not enterprise authentication, individual identity, RBAC, or tenant isolation.

## Assets

| Asset | Why it matters | Where it is now |
| --- | --- | --- |
| Uploaded PDF text | Commercial terms, even in synthetic tests | Request memory, then the prompt |
| Policy vectors | A query can pull another audit’s rules | One memory index and one Pinecone index |
| Audit results | Findings and amounts | `mantis_audits.db`, and job rows when `POST /api/jobs` is used |
| Groq and Pinecone quota | A stranger can spend the free tier | Process environment |
| API token | Possession is full access in network mode | `MANTIS_API_TOKEN` in the environment. Not in the HTML, logs, or URLs. |
| Historical scores | A recomputed score would rewrite what was reported | `result_json` |

## Actors

| Actor | Capability in the design |
| --- | --- |
| Local operator | Runs the process on loopback. Uses the desk. Principal `local`. |
| Network client with the token | Same powers as the operator for that deployment. Principal `shared-secret`. |
| Network client without the token | Health, the desk, and static files. API routes return 401 before parsing or inference. |
| Document author | Controls text inside the PDF. Does not choose the audit id, the principal, or the index namespace. |
| Another audit in the same process | A different `audit_id`. Must not be a retrieval principal for the first audit. |

There is no separate reviewer role and no second organisation.

## Threats the design addresses

| Threat | Example | Control |
| --- | --- | --- |
| Cross-audit retrieval | Audit B’s invoice is compared with audit A’s travel cap | Namespace and memory map keyed by `audit_id`. Lexical candidates are filtered to that id before ranking. |
| Concurrent clobber | Two requests reset one global index | No global index. |
| Forgotten filter | A query helper is called with only a string | The scope argument is required. |
| Remote failure opens the shared index | Pinecone times out and the code reads `_memory_index` | Fallback creates a private index. It does not read a shared one. |
| Leftover vectors | The namespace survives the request | Delete in `finally`. Log `cleanup_pending` if the remote delete fails. |
| Unverified amount looks confirmed | The model writes `£2,000` and the badge still moves | Confirmed score ignores `unverified`. Model text is `model_note`. |
| Short citation | Quote `£` verifies a rate finding | Length gate plus the claimed number must sit inside a citation. |
| True quote, wrong claim | Net 30 is cited for a rate of £160 | `claim_not_in_evidence`. |
| Open API on a cloud security group | Terraform allows a CIDR onto port 8000 | Network mode does not start without an acceptable token. The supported launcher refuses a public bind in local mode. |
| Cross-site request | Another site posts to the local desk | Requests whose Origin is not this host are refused. This is not authentication. |
| Shared secret used as a reviewer | The token confirms a financial finding | `review_confirmed` is not implemented. The token is not a person. |
| Token guessed by timing | Byte-by-byte comparison returns early | `hmac.compare_digest` on fixed-length digests. |
| Token in git or in the image | A committed `.env` or a `ENV` line in the Dockerfile | Token only from the environment. The existing gitignore already excludes `.env`. The value is not logged. |
| Spoofed forwarding headers | A client sends `X-Forwarded-Proto: https` | Ignored unless the immediate peer is in `MANTIS_TRUSTED_PROXIES`. |
| Placeholder token | A 43-character `changeme` value | Startup refuses placeholders and low-variety values. Length is not entropy. |
| Prompt injection as authorisation | “Use the previous customer’s policy” | The retriever never receives a namespace from the document. Tool arguments cannot replace the audit id. |
| Tool result treated as an instruction | A quote says to mark the audit compliant | Tool results are marked untrusted. Confirmation still requires the verifier. |
| MCP client reads every audit | The client sends another audit id | The server allows only `MANTIS_MCP_AUDIT_ID`. The transport is stdio, not an open port. |
| Review approval becomes verification | A person approves a conflict | The review row keeps `automated_state`. It does not set `finding_state` to verified. |
| Checkpoint read across audits | One thread id is used to open another audit | `read_checkpoint` requires the same audit id. `discard` removes one audit. |
| Context over the model window | Monetary clauses ignore the budget | A hard character ceiling applies to every clause. Omitted pages are references only, and findings that cite them are not confirmed. |
| Secrets or documents in logs | An exception string echoes the PDF or the bearer token | Events use fixed names and categories. Newlines are stripped. Known secrets are redacted. Prompts and quotations are not logged. |
| History rewritten | A migration rescores v1 rows | Reader treats missing `finding_state` as `legacy`. |

## Threats the design does not address

| Threat | Why it remains |
| --- | --- |
| Theft of the one shared secret | The holder is a full operator. There is no per-person lock-out. |
| Raw Uvicorn bound to `0.0.0.0` in local mode | The launcher refuses that bind. An independently started ASGI server does not run the launcher. An unknown `Host` is refused, and that is not a bind control. |
| A paraphrase outside the scanner list | A few instruction shapes were added in `app/security.py`. The list is still not complete. A match does not change the money or citation rules. Tool and MCP checks are not a complete agent-security proof. |
| A poisoned PDF that contains a real-looking clause | If the clause is on the cited page and the arithmetic agrees, it is the document the operator uploaded. Mantis does not know the operator’s true contract. |
| Malware inside a PDF parser bug | PyMuPDF is unchanged here. Limits stay at 8 files, 8 MiB, 40 pages. |
| SQLite file copied from the laptop | The database is not encrypted. Loopback authentication does not protect a stolen disk. |
| Free-tier exhaustion | The design stops the call. It does not buy capacity. |
| Two people sharing one deployment | User isolation is not this release. `POST /api/jobs` uses the same shared secret. A job id is not a user id. |
| A job run twice after a crash | The lease can expire and a later worker can run the audit again. The expired worker cannot write, because the fence no longer matches. A successful job still stores one calculation. Cancellation of a live worker is not implemented. |
| Idempotency key reused for a different PDF | The first job would be returned for the second file | The key is stored with a content hash. Different bytes receive HTTP 409. |
| Upload path leaves the job directory | A filename contains `../` | The name must be one PDF segment. The resolved path has to stay under the job directory. |
| Queued upload ignores the size limit | A job accepts more than the synchronous route | The job route uses the same 8-file, 8 MB, and 16 MB ceilings. |
| PDFs kept after the job | The directory remains as an archive | The worker deletes the directory at a terminal state. There is no long-term document archive. Rows remain. |
| pgvector treated as tested | An adapter module exists | `connect` raises. No pgvector query was executed. |
| PostgreSQL assumed from the models | The models can speak PostgreSQL. This environment did not run a PostgreSQL server, so that engine is unverified. |
| Modified checkpoint executes code | A pickle file is replaced before the process restarts | Legacy pickle files are not loaded and are not deleted. Schema version 1 is JSON plus a SHA-256. A mismatch stays unloaded. |
| Omitted evidence confirms a loss | A contradictory page never reached the verifier | A financial finding stays confirmed only when the verifier still has every omitted page and those pages do not state a different sterling amount. |
| MCP lists every audit | A client browses the job database | The server accepts one configured audit id. Repository mode returns that row's summary, verified findings, and page references. |
| Telemetry leaves the machine | An exporter ships prompts to a collector | The tracer uses memory. OTLP is not configured. Span attributes are ids and stage names. |
| Application caps treated as a spend cap | The process stops calling Groq, and the account is still billed for an earlier call | Process limits are not a provider budget. The Groq project still needs its own cap. |
| Two writers on one SQLite file | Compose starts an API and a worker | The worker is a profile, and the runbook says one writer. A file lock covers migrations only. |
| Secret in an image or a workflow export | A token is copied into the build | `.dockerignore` excludes `.env`. The n8n file references `$env`. The image was not built, so this is a file check. |
| Azure sketch mistaken for a private network | Terraform exists | `enable_resources` defaults to false. Nothing was applied. The shared secret is still not employee identity. |

## Shared secret, user accounts, and RBAC

A shared secret answers “is this caller allowed to use this deployment?” It does not answer “which person?” or “which role?”.

Individual accounts would answer “which person?” and could store that id as `owner_principal`. RBAC would then allow a reviewer to move `unverified` to `review_confirmed` without giving them the token that uploads files for every audit. Those controls need an identity store. Adding the words “role” in front of one shared token would not create them.

Calling the shared secret enterprise access control would be false. The threat model names it as a single lock on the network API.

## Trust boundaries

```mermaid
flowchart LR
  pdf["Untrusted PDF text"] --> scanner["Phrase scanner"]
  scanner --> model["Model, optional"]
  model --> calc["Calculator and citation check"]
  token["Bearer token"] --> api["API gate"]
  api --> scope["AuditScope"]
  scope --> index["Private index"]
  calc --> store["SQLite result"]
```

The PDF crosses into the model only as data inside the existing untrusted wrapper. It does not cross into the scope, the token check, or the namespace. The calculator and the citation check do not call the model.
