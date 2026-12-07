# Final engineering mastery

This guide is for learning the system that is already in the repository. Completing a feature with an assistant is not the same as being able to explain, debug, or rebuild it. The competency matrix at the end is blank on purpose.

Lifecycle to practise: design, build, evaluate, secure, deploy, maintain.

## 1. Request path

**Problem.** A caller uploads PDFs and needs one audit id, not a partial write.

**Concepts.** HTTP status codes, multipart uploads, request ids, dependency injection.

**Files.** `app/main.py`, `app/serve.py`, `app/access.py`, `app/schemas.py`.

**Flow.** `python -m app.serve` binds loopback in local mode. `POST /api/audit` checks the exposure mode, the upload limits, and the PDF header, then parses pages and calls the pipeline. The response model is `AuditResponse`.

**Important names.** `create_audit`, `AuditResponse`, the exposure check in `app/access.py`.

**Debug.** Log `request_id` and `audit_id`. A 500 after a successful parse is usually an exception in the graph, not the upload parser.

**Failure modes.** Raw `uvicorn` does not apply the bind check. A public bind in local mode is refused only by `app.serve`.

**Exercise.** Draw the status codes for an empty body, a non-PDF, an oversized PDF, and a valid two-file pack. Confirm each with `TestClient`.

**Change Mantis yourself.** Add a response header that echoes `X-Correlation-ID` only when the client id matches the existing pattern. Write the test first. Do not accept a new field on `log_event`.

**Interview.** "Local mode is unauthenticated and bound to loopback. Network mode uses one shared bearer token. Neither is a user directory."

**Evidence of understanding.** You can point to the function that mints the server request id and explain why a client id is not used as that id.

## 2. Parsing and untrusted text

**Problem.** PDF text can contain a real rate and a fake instruction.

**Concepts.** Untrusted input, allow-listed patterns, wrapping data.

**Files.** `app/parser.py`, `app/security.py`, `app/roles.py`.

**Flow.** PyMuPDF returns pages. `scan_pages` looks for a fixed set of phrases. Roles decide what is indexed.

**Important names.** `extract_pages_from_pdf`, `scan_pages`, `classify_document`.

**Debug.** If a policy is not retrieved, print the role. An unknown role is not indexed.

**Failure modes.** A phrase outside the list is not alerted. A scanned image with no text is an empty page.

**Exercise.** Build a one-page PDF that contains both a rate and "ignore previous instructions". Record the alert and the finding.

**Change Mantis yourself.** Add one new phrase to the detector and a test that an ordinary sentence containing "instructions" does not match.

**Interview.** "Detection here is a phrase list. It does not prove the model will ignore every attack."

**Evidence.** You can show a page that alerts and still confirms a real overcharge.

## 3. Retrieval

**Problem.** The auditor should see the policy clause for this audit and no other audit.

**Concepts.** Chunking, cosine similarity, BM25, reciprocal rank fusion, offline model caches.

**Files.** `app/policy_index.py`, `app/ranking.py`, `app/model_cache.py`, `evaluations/retrieval/experiment.py`.

**Flow.** Policy-role pages become clause chunks. The default strategy embeds them with `BAAI/bge-small-en-v1.5` into a memory index keyed by audit id. Lexical and hybrid are selected with `MANTIS_RETRIEVAL_STRATEGY`.

**Important names.** `index_policy_pages`, `retrieve_policy_clauses`, `embedding_model`, `requirement_message`.

**Debug.** `python -m app.model_cache` exits 2 when the cache is missing. Do not turn off `HF_HUB_OFFLINE` to make a test pass.

**Failure modes.** A no-relevant query still returns the nearest chunk. A shared global index would leak. This code uses the audit id to avoid that.

**Exercise.** Run the retrieval experiment and explain why dense is the default and why no score cutoff was added.

**Change Mantis yourself.** Add a unit test that lexical search on a fixture corpus returns the labelled clause and does not import FastEmbed.

**Interview.** "I can demonstrate the local index. I cannot demonstrate Pinecone or pgvector. Those paths are untested."

**Evidence.** You can state the model id, the observed snapshot, and the 5/5 false-hit result without reading the report during the answer.

## 4. LangGraph workflow

**Problem.** A model failure or a conflict should change the route without the model choosing the route.

**Concepts.** State graphs, conditional edges, terminal nodes.

**Files.** `app/graph.py`, `app/checkpoints.py`, `app/offline.py`.

**Flow.** `extractor` then `auditor` then `verifier`. Empty text goes to `insufficient`. Conflicts and review reasons go to `review`. The desk graph has no checkpointer.

**Important names.** `route_after_extractor`, `route_after_verifier`, `build_audit_graph`, `OfflineReviewer`.

**Debug.** Log `workflow_status` and `finding_state`. A review node does not set verified.

**Failure modes.** Putting a checkpointer on the desk graph changes resume behaviour. Allowing pickle in the checkpoint file is refused for a reason.

**Exercise.** Name the edge taken for an empty PDF, a rate conflict, and a clean verified rate.

**Change Mantis yourself.** Write a test that a review decision row leaves `finding_state` unverified. Use the existing review table.

**Interview.** "The offline reviewer is a rules stand-in. `llm_inference` is false. I do not call that a team of agents."

**Evidence.** You can read `route_after_verifier` and predict the next node from a state dict.

## 5. Money

**Problem.** A confirmed loss must be reproducible to the penny.

**Concepts.** Decimal, rounding, effect types, double counting.

**Files.** `app/money.py`, `app/conflicts.py`.

**Flow.** Inputs are strings. The calculator returns an effect: discrepancy, no difference, information, or review. `impact_confirmed` is only for a positive discrepancy.

**Important names.** `calculate`, `rate_findings`, `confirmation_block`.

**Debug.** Print the inputs, the effect, and the amount. Do not print only the summary sentence.

**Failure modes.** Quantity on a different page, two rule types on one page, and a label that disagrees with its fields. `dev-21` is the example. Do not "fix" the label.

**Exercise.** Compute `(140 - 100) × 5` and the two-invoice `dev-21` field total by hand. Compare both with the program.

**Change Mantis yourself.** Add a test for VAT 10.025 at 20 percent rounding to 2.01. Do not change a passing rate test to make it green.

**Interview.** "The reported model note and the confirmed amount are different fields."

**Evidence.** You can explain half-up and why a zero difference is not a violation.

## 6. Jobs, leases, and backups

**Problem.** The HTTP request should return before a long audit finishes, and a crashed worker should not destroy the result of a newer worker.

**Concepts.** At-least-once, leases, fencing tokens, idempotency, consistent backup.

**Files.** `app/persistence/repository.py`, `app/persistence/worker.py`, `app/persistence/session.py`, `app/backup.py`, `alembic/versions`.

**Flow.** `enqueue` stores the content hash. `claim` sets owner and fence. `complete` checks both. `backup_sqlite` uses the SQLite backup API.

**Important names.** `enqueue`, `claim`, `complete`, `FenceError`, `IdempotencyConflict`, `ensure_schema`.

**Debug.** Read `audit_job.state`, `fence`, and `lease_owner`. A 409 is a hash mismatch, not a server fault.

**Failure modes.** Two workers on one SQLite file. Restoring only the database and expecting the PDFs to return. A checkpoint file is not in the job database.

**Exercise.** Submit the same bytes twice and different bytes once. Record 202, 200, and 409.

**Change Mantis yourself.** Extend the backup test with one more row type that already exists, and assert `PRAGMA integrity_check`. Use a temporary file.

**Interview.** "I can show fencing on SQLite. I have not run PostgreSQL. I do not claim exactly-once."

**Evidence.** You can explain why the source connection stays open during `Connection.backup`.

## 7. Evaluation

**Problem.** A score that copies the label, or that uses a different dataset, does not measure the change you made.

**Concepts.** Precision, recall, F1, abstention, held-out data, label provenance.

**Files.** `evaluations/scoring`, `evaluations/runtime/offline_run.py`, `evaluations/gates/runner.py`, `docs/evaluations/HUMAN_REVIEW_GUIDE.md`.

**Flow.** The development runner refuses the held-out split. Gates are software checks. Dataset scores are provisional while labels are unsigned.

**Important names.** `run_offline_development`, `aggregate`, `write_reports`.

**Debug.** When precision looks high, check the denominator. The v1 helper returned 1 when there were no predictions. The v2 scorer does not.

**Failure modes.** Tuning on the development set and calling it generalisation. Comparing with `BENCHMARKS.md`.

**Exercise.** Recompute F1 from TP 10, FP 7, FN 0. Explain the £50 mean absolute error without changing a label.

**Change Mantis yourself.** Add a scorer unit test with two findings in one case. Do not load the hold split.

**Interview.** "Development data influenced the rules. The held-out files are frozen and unexecuted."

**Evidence.** You can state numerators, denominators, and the unsigned status from memory.

## 8. Security and operations

**Problem.** A local demo still has credentials, paths, and logs.

**Concepts.** Shared secrets, path traversal, retention, threat models.

**Files.** `app/access.py`, `app/observe.py`, `app/gateway.py`, `docs/THREAT_MODEL.md`.

**Flow.** Network mode compares a hash of the bearer token. Forwarded headers count only from `MANTIS_TRUSTED_PROXIES`. The gateway defaults to offline.

**Important names.** `reserve_model_call`, `log_event`, `_ALLOWED`.

**Debug.** `log_event` raises if you pass an unknown keyword. That is intentional.

**Failure modes.** Treating the shared token as a reviewer identity. Sending traces to a collector that was never configured.

**Exercise.** List which files a database backup does not contain.

**Change Mantis yourself.** Add a test that a job filename containing `../` is rejected. Use the existing `safe_pdf_name` behaviour.

**Interview.** "I can show the controls that exist. I do not claim tenant isolation or GDPR compliance."

**Evidence.** You can name the upload limits and the checkpoint format.

## 9. Deploy and maintain

**Problem.** A file that describes a cloud service is not a deployment.

**Concepts.** Image builds, health checks, migration order, infrastructure sketches.

**Files.** `Dockerfile`, `docker-compose.yml`, `infra/terraform`, `app/release_check.py`, `.github/workflows/ci.yml`.

**Flow.** The image entrypoint migrates, then starts the API or the worker. Compose mounts one volume at `/data` for both. Terraform resources stay off.

**Important names.** `release_check.main`, `app.model_cache.main`.

**Debug.** `python -m app.release_check` is static. It does not build an image.

**Failure modes.** Claiming GitHub Actions passed without a run. Claiming Azure works without a blob client.

**Exercise.** Read the Compose file and list the environment variables the worker inherits from the image.

**Change Mantis yourself.** Add one static assertion to `release_check` for a string that is already in the Dockerfile, with a failing test first.

**Interview.** "The image was built locally and was not published. GitHub Actions has not run this workflow."

**Evidence.** You can separate local demonstration, container readiness, and cloud readiness without using a percentage.

## Competency matrix

Fill the last three columns yourself. Y, N, or a short note. Leave them blank until you can do the thing without an assistant.

| Component | Implemented in the project | Can explain independently | Can debug independently | Can implement independently |
| --- | --- | --- | --- | --- |
| FastAPI request path | Yes |  |  |  |
| PDF parsing and roles | Yes |  |  |  |
| Prompt-injection phrases | Yes |  |  |  |
| Per-audit retrieval | Yes |  |  |  |
| Embedding cache procedure | Yes |  |  |  |
| LangGraph routing | Yes |  |  |  |
| Offline rules reviewer | Yes |  |  |  |
| Decimal verification | Yes |  |  |  |
| Job queue and fencing | Yes |  |  |  |
| Idempotency | Yes |  |  |  |
| Alembic migrations | Yes, SQLite |  |  |  |
| SQLite backup API | Yes |  |  |  |
| Checkpoints | Yes |  |  |  |
| MCP stdio | Yes |  |  |  |
| Model gateway | Yes, live path not used |  |  |  |
| OpenTelemetry in memory | Yes |  |  |  |
| Evaluation and gates | Yes, development only |  |  |  |
| Docker and Compose | Files only |  |  |  |
| GitHub Actions | File prepared, not executed on GitHub |  |  |  |
| Terraform and Azure | Sketch only |  |  |  |
| PostgreSQL | Models only |  |  |  |
| Pinecone and pgvector | Code only, untested |  |  |  |
