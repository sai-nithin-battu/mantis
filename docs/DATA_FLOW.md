# Data flow

How one audit moves through the designed pipeline. The code still follows the v1.0 path until the implementation is approved.

## Happy path

```mermaid
sequenceDiagram
  participant Client
  participant API as FastAPI
  participant Scope as AuditScope
  participant PDF as PyMuPDF
  participant Graph as LangGraph
  participant Index as Private index
  participant Money as Decimal calculator
  participant Check as Citation check
  participant DB as SQLite

  Client->>API: PDF bytes and, in network mode, Bearer token
  API->>API: Exposure check and compare_digest
  API->>Scope: audit id and principal
  API->>PDF: pages, 40 page cap
  PDF->>Graph: page records tagged with the audit id
  Graph->>Index: policy pages only, this audit id
  Index-->>Graph: clauses from this namespace only
  Graph->>Money: extracted rates, quantities, caps
  Money-->>Graph: confirmed Decimal or incomplete
  Graph->>Check: quotes, page ids, numbers in the summary
  Check-->>API: verified or unverified
  API->>DB: confirmed score, review count, result JSON
  API->>Index: delete this audit id
  API-->>Client: findings, confirmed score, needs-review count
```

The model, when a Groq key is set, sits inside the extractor and the auditor. It does not sit inside the calculator or the citation check. With no key, the offline reviewer fills the same calculator inputs.

## Local and network

```mermaid
flowchart TD
  start["Process starts"] --> mode{"MANTIS_EXPOSURE"}
  mode -->|local| bind["Bind 127.0.0.1, no token"]
  mode -->|network| token{"Token present and long enough"}
  token -->|no| stop["Exit, do not listen"]
  token -->|yes| listen["Require Bearer on the API routes"]
  bind --> request["Request"]
  listen --> request
  request --> health{"GET /health"}
  health -->|yes| ok["200, no token"]
  health -->|no| auth{"Token matches"}
  auth -->|no| deny["401"]
  auth -->|yes| audit["Audit scope for this principal"]
```

## Failure scenarios

| What happens | Designed behaviour |
| --- | --- |
| Two audits run at the same time | Each has its own index entry. Neither query uses the other audit id. |
| The graph raises | `finally` deletes that audit’s memory index. The client receives the existing 500. Nothing is saved as a success. |
| The client disconnects | The same `finally` runs. |
| Pinecone returns an error | That audit uses a new memory index for its own id. The log says the fallback happened. The shared index is not read. |
| Pinecone namespace delete fails | The audit result is already saved. The log records `cleanup_pending` and the audit id. The next audit does not reuse the namespace. |
| The quote is on the page and the pounds are wrong | The calculator result wins. The finding is `unverified` if the confirmed amount is missing or disagrees. `model_note` is kept as model text. |
| The quote is only `£` | Rejected before the substring check can succeed. |
| The quote is a real sentence that does not contain the claimed number | `unverified`, reason `claim_not_in_evidence`. |
| Hours are not on the page | Per-hour gap may be confirmed. The total is `incomplete` and the finding stays on the review list. |
| A v1 row is read back | The stored score and `verified` flag are shown as v1. They are not passed through the new scorer. |
| Network mode and an empty token | The process does not start. |
| Network mode and a wrong token | 401. The body is the same for a wrong token and a missing token. |
| Local mode, bound to `0.0.0.0` by mistake | The design’s supported command uses `127.0.0.1`. A startup warning names the bind. Local mode still does not invent a token. |
| The PDF asks the model to ignore the policy | The scanner records the phrase if it matches. Retrieval still uses only this audit. The citation check still has to see the quote. The PDF is not an authorisation source. |

## What is stored

| Data | Where it lives after the response | Isolation |
| --- | --- | --- |
| PDF bytes | Nowhere | Dropped with the request |
| Policy vectors | Deleted with the audit id | Audit |
| Confirmed score and findings | `result_json` in SQLite | One principal per deployment |
| Model note | Inside the finding JSON, labelled as a note | Not a confirmed amount |
| Token | Environment or a `0600` file | Not in SQLite and not in git |

## What the desk shows

The current page already prints Verified or Unverified on each card. The designed response gives it a confirmed score and a needs-review count. The implementation will bind the large number to the confirmed score and list `unverified` findings under Needs review. v1 history keeps the number that was stored.
