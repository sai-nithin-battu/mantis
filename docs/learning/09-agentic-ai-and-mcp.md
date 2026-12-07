# Agentic AI and MCP

Mantis does not run a team of autonomous agents. It runs one workflow. The extractor and the verifier are ordinary functions. The auditor is the only step that calls a model, and when `GROQ_API_KEY` is unset that step is the offline reviewer. The model does not choose the next node, and it does not confirm a sum of money.

## Agents and workflows

An autonomous agent picks its next action, often by calling tools in a loop, until it decides to stop. That loop can repeat, spend a budget, or skip a check.

A workflow names the steps in advance. A conditional edge chooses among those steps from data the program already trusts: whether the pages have text, whether the step counter is too high, whether the verifier left a review reason. `route_after_extractor`, `route_after_auditor`, and `route_after_verifier` in `app/graph.py` are those choices. None of them calls the model.

```mermaid
flowchart LR
  subgraph before [Before]
    e1[extractor] --> a1[auditor]
    a1 --> v1[verifier]
    v1 --> end1[end]
  end
  subgraph after [After]
    e2[extractor] --> a2[auditor]
    e2 --> stop2[insufficient or terminal]
    a2 --> v2[verifier]
    v2 --> review2[review record]
    v2 --> done2[complete]
  end
```

The review node records a decision. It is not a second model.

## State

`AuditState` is a `TypedDict`. One field, `pages`, holds the document text. The catalog, financial lines, retrieval observations, findings, calculations, omitted-evidence references, tool results, and review rows are the other fields. API keys are not fields.

`run_audit_pipeline` builds the initial dictionary and passes it to LangGraph. Each node returns only the keys it changes. LangGraph merges those keys into the state for the next node. The audit id on the state is the server id. A tool cannot overwrite it, because tool schemas use `extra = forbid` and do not include an audit id (`app/tools.py`).

## Edges and limits

The compiled edges are extractor to auditor, insufficient, or terminal; auditor to verifier or terminal; verifier to review, complete, or terminal. Every branch then ends. There is no edge back to the auditor, so the graph cannot spin.

Inside the auditor, a failed structured call is followed by one JSON parse. `model_attempts` counts those calls. `node_visits` above eight routes to `terminal`. That is a bound, not a proof that every future edit will stay acyclic. The edge set is the thing to re-check.

## Context

`app/context_budget.py` has two character ceilings and a separate token estimate. Characters are counted exactly. Tokens are `characters / 4`, labelled `character_estimate`. `MANTIS_MODEL_TOKEN_LIMIT` is a configured ceiling, not a reading from a model tokeniser. The hard character ceiling is the smaller of `MANTIS_CONTEXT_HARD_CHARS` and that token ceiling converted at four characters per token.

Monetary clauses are packed first. A clause that does not fit is omitted. The omitted value is a clause id, document name, and page number. Findings that cite an omitted page lose confirmation in `withhold_incomplete_context`. Findings that do not cite it keep the verifier's decision.

Retrieved clauses are marked `applicability = candidate` in `public_observations`. A quote that happens to sit on a policy page still needs a closed financial rule. Setting `verified` on the way in does not survive `verify_discrepancies`.

## Checkpointing

Job status lives in `audit_job`. The graph does not write that column.

Interrupt and resume need a LangGraph checkpointer. The installed saver is in-memory. `AuditCheckpointer` copies that memory into a SQLite blob after each write and loads it when a new saver is constructed on the same file. `read_checkpoint` returns nothing unless the requester's audit id is the thread id. `discard` deletes one audit.

The desk leaves `enable_interrupt` unset, so a review is stored and the HTTP call still finishes. Tests that set the flag and a checkpointer observe a real pause and a `Command(resume=...)` continuation. Resuming stores the person's decision and does not set `finding_state` to `verified`.

`langgraph-checkpoint-sqlite` was not installed. The blob file is the local substitute. It is not safe to load a file this process did not write, because the payload is pickled.

## Human review

`app/review.py` appends rows. States are `pending_review`, `approved`, `rejected`, and `needs_more_evidence`. Reasons include conflicts, missing quantities, insufficient context, uncertain roles, and ambiguous identity. The original automated state is a column on the row. An attempt to store `verified` as the review state is stored as `pending_review` instead.

The reviewer label is `unattributed`. A shared deployment secret does not identify a person.

## Tools

| Tool | Permission | What it returns |
| --- | --- | --- |
| `retrieve_applicable_clauses` | `audit:read` | Candidate clauses for this scope |
| `get_audit_summary` | `audit:read` | Document names and a verified count |
| `inspect_evidence` | `audit:read` | Whether a quote is on a page in this scope |
| `calculate_discrepancy` | `audit:calculate` | A figure with `confirmed_finding: false` |
| `get_audit_job_status` | `audit:read` | The job id the server already trusted |

Eight calls per tool per audit, then `call_limit`. Unknown names, extra fields, and a job whose stored audit id is different are refused. There is no SQL tool, no shell, and no payment tool.

A script that maps the word "clause" to `retrieve_applicable_clauses` is a fixture. It is not evidence that a live model chose the tool.

## MCP

MCP splits a host, a client, and a server. The host is the program that owns the process. The client speaks the protocol. The server lists tools and runs them.

This server is `python -m app.mcp_server`. Transport is stdio: the client starts the process and talks on its standard streams. There is no listening port. The official `mcp` package is the SDK. Tests in `tests/test_agent.py` start that process, list the tools, call a valid id, reject a bad id, and reject a different audit id.

The server's tools are read-only and bound to `MANTIS_MCP_AUDIT_ID`:

- `get_audit_summary`
- `get_verified_findings`
- `get_evidence_reference`
- `get_audit_job_status`

They read a JSON fixture. They do not return PDF bytes or credentials. MCP resources and prompts are not implemented. The server does not grant the client a way to add tools.

## Lease renewal

`LeaseHeartbeat` in `app/persistence/worker.py` renews the current fence on a timer. `close` sets a stop event and joins the thread, including when the job raises. If renewal raises `FenceError`, the thread records `lease_lost` and stops. The worker then does not call `complete`, so a newer owner keeps the result. A second `complete` still cannot insert another calculation. This is at-least-once processing. Cancellation of a running graph is not implemented.

## Security that was tested

- A plants clause with `verified` preset stays unverified.
- A tool argument that includes an audit id is `invalid_arguments`.
- The ninth summary call is `call_limit`.
- A job completed for audit A is `denied` to audit B.
- A checkpoint for audit A is invisible to a requester who names audit B.
- A resume value of `approved` does not mark the automated state verified.
- An empty upload never reaches the auditor.
- The auditor still routes to the verifier when `workflow_status` is `model_failed`.

These tests do not show that every prompt injection or every future tool is safe.

## Interview answer

"The graph is a workflow. One node may call a model. Routes look at pages, step counts, and verifier output. Money is confirmed only by the existing rules, and a review approval is a separate row. Tools and the MCP server are bound to an audit id the server chose. The MCP transport is stdio. Checkpoints are per audit and are not the job queue."

## Debugging exercises

1. Run an upload with empty pages and confirm `workflow_status` is `insufficient_evidence` and the status log has no `Auditor:` line.
2. Set `MANTIS_CONTEXT_HARD_CHARS` below the length of a monetary clause. Confirm `context_incomplete`, an omitted reference, and no confirmation for a finding that cites that page.
3. Start a `LeaseHeartbeat` with a short interval, expire the lease, claim the job as another owner, and confirm `lost` becomes true and the thread has stopped after `close`.
4. Call `get_audit_summary` through the MCP client with the authorised id and with a second id. Only the first returns the fixture.

## Independent exercises

1. Draw a three-node graph that has a cycle. Add a counter and show the edge that breaks the cycle after two visits.
2. Write a Pydantic model with `extra = forbid` and show that an unexpected `audit_id` field fails validation.
3. Explain, without code, why a review status of `approved` must not be copied into `finding_state`.

## Why this shape

An unrestricted agent could skip the verifier, call a tool with another customer's id, or keep retrying. The workflow makes those paths unreachable: the verifier is the only successor of the auditor, tool schemas have no audit id, and the step counter ends the run. The cost is that a new kind of judgement needs a new edge, not a prompt.
