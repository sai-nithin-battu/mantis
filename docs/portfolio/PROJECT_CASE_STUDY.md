# Mantis case study

Student engineering project. No customer, no production deployment, and no claim of enterprise adoption.

## Business problem

A reviewer comparing a supplier invoice with a contract and a procurement policy can miss a rate difference, or can trust a model summary whose citation is not on the page.

## Original architecture

v1.0.0, commit `d22cd4cc3071baac235c48611629ee747faa997a`, is a FastAPI desk: PyMuPDF, a LangGraph extractor and auditor aimed at Groq, a citation check, and one SQLite record. Historical live-model figures live only in `BENCHMARKS.md`. They use a different set and different metric definitions from the v2 development scores.

## Technical weaknesses discovered

- One shared policy index could leak clauses across audits.
- A verified flag could be set from a quote that was not tied to the right financial field.
- Money used values that were not a single Decimal rule.
- The request thread did all the work, so a long audit held the client.
- Evaluation copied labels into a mock and reported a precision of 1 when there was nothing to score.
- Deployment notes described an AWS layout the application no longer contains.

## Engineering improvements

- Each audit has its own index namespace.
- Closed rules bind a billed rate, a contracted rate, and a quantity to pages and roles.
- Confirmed amounts use Decimal, half-up to pence. The model's text stays a reported note.
- `POST /api/jobs` persists the job before the pipeline runs. A worker claims it with a lease and a fence.
- The scorer uses one-to-one matching and leaves precision undefined when the denominator is 0.
- Retrieval was measured on an unsigned development set. Dense local embeddings became the default because they scored higher than lexical and hybrid on that set.
- Checkpoints are versioned JSON with a checksum. Pickle is refused.
- A model gateway keeps hosted inference off unless an explicit switch and an allowlisted model are present.

## Architecture decisions

SQLite and one worker were chosen because the budget is £0 and the load is a local demonstration. PostgreSQL and a blob store are sketched and not integrated. LangGraph owns the route between extract, audit, verify, and review. The model does not choose the next node. MCP is a stdio reader for one audit id, not a second agent.

## Evaluation methodology

`v2-eval-0` has 24 development cases and 24 held-out cases. Labels are AI-generated and unsigned. The development set influenced the rules, so a development score is provisional. The held-out split was not executed. Gates check software behaviour and do not treat a provisional score as a release threshold. Historical `BENCHMARKS.md` numbers are preserved and are not compared as if they were the same measurement.

## Security considerations

Uploads are size-limited. Paths cannot leave the job directory. Document text is untrusted and scanned for instruction overrides. The network mode uses one shared bearer token. That is not per-user authorisation. Logs are filtered for configured secrets. No secret value was found in the tracked tree during this review. Test fixtures use obvious fake tokens.

## Reliability improvements

Idempotency is the hash of the filenames and bytes. A second completion with an old fence fails. An expired lease can be claimed again, so processing is at-least-once. Schema upgrades take a file lock. A SQLite backup uses the backup API while a connection stays open. Uploaded files and checkpoints are separate and are not inside that backup.

## Measured results

Local offline rules reviewer, Python 3.12.3, 7 December 2026:

- Development classification: precision 10/17, recall 10/10, F1 20/27. Sample of 24 cases and 10 labelled findings.
- Genuine evidence acceptance 10/10. False rejection 0/10. Abstention on unsupported findings 7/7.
- Financial match to labels 5/10, coverage 7/10, mean absolute error £50.00 on 7 pairs. `dev-21` is an unsigned £400 versus £650 disagreement.
- Dense retrieval: precision@1 1.000, recall@5 1.000, MRR@5 1.000 on 19 scored queries. 5/5 no-relevant queries returned a neighbour. Leaks 0.
- Suite on 7 December 2026: 204 passed, 3 skipped when no PostgreSQL URL is set, gates exit 0. With a local PostgreSQL 16 URL, the job-store integration tests passed, including `pg_dump`.
- Container image `mantis:preview` is 267,744,074 bytes. Compose completed a synthetic £200.00 job. Terraform validate passed. Nothing was published or applied.

## Remaining limitations

No live-model v2 score, no held-out run, no built image, no applied Terraform, no blob adapter, and no human signature on the labels. The recommended classification is a local engineering preview.
