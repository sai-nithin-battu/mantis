# Skill gaps

This note is for the engineer building Mantis. It lists the skills the v2.0 fixes will practise, and the skills that would be practised only by adding tools the assessment rejected.

The codebase already shows working skill in typed Python, a small LangGraph pipeline, a deterministic check after a model, local embeddings, and a measured eval script. The gaps are about judgement, not about missing frameworks.

## Gaps the upgrade should close

### 1. A checked claim is not the same as a displayed claim

`verifier_node` sets `verified`. The benchmark then drops unverified findings. The API keeps them and `calculate_risk_score` adds them up. A high finding with a quote that is not on the page still contributes 40 points on the desk.

Practice: decide the product rule, implement it in one place, and test the API and the metric with the same fixture. The historical 0.0% hallucinated citation rate did not mean the desk ignores unsupported findings.

### 2. Retrieval state is part of the request

`_memory_index` in `app/policy_index.py` lives for the life of the process. Tests call `reset_local_policy_index` because they have to. The API does not. Two uploads in a row can mix policies.

Practice: name the scope of every cache (request, process, or remote index) and write a test that would fail if the scope is wrong.

### 3. The model does not own the arithmetic

`review_tagged_text` computes a travel overage and a rate difference. The Groq path puts a string in `financial_impact`. An auditor who cannot recompute £160 against £110 for 40 hours cannot explain the figure.

Practice: extract one function that takes the parsed amounts and returns the impact. Call it from both paths. Keep the model for the narrative.

### 4. Know what a metric run actually measured

`--mock` builds the expected quotes and one fake quote, then scores the verifier. The historical live table is 11 packs and was not repeated in this assessment. Treating either number as “the model’s precision” is the gap.

Practice: write, next to every table, the date, the command, the pack count, and whether a model was called. Leave `BENCHMARKS.md` as the historical report.

### 5. A regex is a detector, not a guarantee

`app/security.py` catches `ignore previous instructions` and misses a polite paraphrase. The wrapper tells the model that document text is data. The citation check is what stops a made-up quote. Defence is the stack, not the pattern list.

Practice: add a synthetic pack when a bypass is found. Do not replace the scanner with a new product for its own sake.

### 6. Authentication is a deployment decision

Localhost with no token is a reasonable student setup. The Terraform security group opens port 8000 to a CIDR and the application still has no caller check. Shipping that file without the check teaches the wrong lesson.

Practice: bind a shared secret to the routes that read or spend quota, and keep `/health` open. Test both cases with httpx.

### 7. Logs need an id before they need a tracing vendor

`JsonFormatter` has no `audit_id`. A hosted trace tool would not fix a log line that cannot be tied to the audit the user is looking at.

Practice: add the id to the formatter and the completion log. Read one audit back from SQLite and find the matching line.

## Gaps that are already in good shape

- Pydantic v2 contracts with `extra="forbid"` and a closed severity list.
- A provider fallback that stays on the free Groq models or the offline reviewer, and does not switch to a paid API.
- Page-level PDF text for invoices, with chunking reserved for policies.
- CI that clears the provider keys before pytest.
- A non-root Docker user, even though this session did not build the image.

## Tools that would not close these gaps

PostgreSQL, pgvector, Redis, Docling, a reranker, MCP, LiteLLM, Ollama, Ragas, DeepEval, Promptfoo, Presidio, Langfuse, and n8n are recorded in `docs/TECHNOLOGY_DECISIONS.md`. Installing them would practise integration, not the judgement above. OpenTelemetry and Alembic are optional later, after the log id and a real schema change.

## How to tell the gap has closed

| Gap | Evidence to keep |
| --- | --- |
| Checked claims | A test where an unsupported high finding does not change `risk_score`, and the benchmark uses that same rule. |
| Retrieval scope | A test with two policies in one process. |
| Arithmetic | A test that the pos-01 pack’s impact matches the hours and the two rates, with the model stubbed. |
| Metrics | New runs stored separately from the November historical table, with the command written down. |
| Scanner | The existing adversarial packs still pass offline. New phrases get a new pack, not a new dependency. |
| Access | An httpx test that `/api/audits` rejects a missing token when the token is required. |
| Logs | A unit test that the JSON line contains `audit_id`. |
