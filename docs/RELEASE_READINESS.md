# Release readiness

Recommended classification: **local engineering preview `2.0.0-preview.1`**. That preview is published on `main`: [v2.0.0-preview.1](https://github.com/sai-nithin-battu/mantis/releases/tag/v2.0.0-preview.1).

The container image, Compose, and a local PostgreSQL 16 instance were exercised on the remote Ubuntu builder. GitHub Actions run 47736442583 passed for the offline suite, the PostgreSQL job, and the image build. Embedding tests were not executed on that runner. The image was not published. Azure was not applied. Human review of the labels is postponed.

No readiness percentage is assigned.

## Matrix

| Question | Evidence | Ready |
| --- | --- | --- |
| Can a person run the synthetic offline demo locally? | `scripts/release_demo.py` completed | Yes |
| Did the offline suite pass on this machine? | 206 passed, 3 skipped, with the cache present, Python 3.12.3 | Yes |
| Are labels human-validated? | `pending_human_review` | No |
| Was the held-out split executed? | Refused by the runner | No |
| Was live Groq or Pinecone called? | Keys unset, switch unset | No |
| Is installation bit-for-bit reproducible? | The image installs `requirements.lock`. `requirements.txt` remains unpinned | Image lock only |
| Will a fresh CI runner verify dense retrieval? | Run 47736442583 deselected 26 embedding tests and printed `INTEGRATION PREREQUISITE UNAVAILABLE`. That is not a pass | Not executed on GitHub |
| Was the image built? | `mantis:preview`, 267,744,074 bytes, uid 10001, Python 3.11.18. Not published | Built locally |
| Does Compose share jobs and uploads between API and worker? | Shared volume. Synthetic job completed at £200.00. Row survived a restart | Yes, on this machine |
| Is SQLite a cloud database? | One writer | No |
| Was local PostgreSQL tested? | `postgres:16-alpine` on loopback. Job-store tests and `pg_dump` passed | Yes |
| Is pgvector tested? | `connect` raises | No |
| Is the Azure sketch deployable? | Validated with Terraform 1.9.8. No blob adapter. No apply | No |
| Does a database backup restore the application? | It restores job, audit, money, evidence, and review rows. PDFs and checkpoints are separate files | Partial |
| Were secrets found in git? | Fixtures and examples only. No history rewrite | No secret found |

## Human review still required

- Adjudicate `dev-21` (£400 in the stated amount, £650 from the fields). Do not treat either figure as signed.
- Review the development labels before any accuracy claim.
- Freeze the held-out set before the first held-out run.

## Outstanding infrastructure tests

- Dense retrieval on a fresh GitHub runner. The offline jobs passed. The embedding tests were not executed.
- An object-storage adapter, which does not exist yet.
- pgvector. The interface raises and no extension was installed.
- Publishing the image and applying the Azure sketch. n8n's local synthetic run is recorded in `docs/DEPLOYMENT_VERIFICATION.md`.

Completed on this machine, and not a production claim: `docker build`, Compose, local PostgreSQL 16, and Terraform validate without apply.

## Cost

Additional expenditure for this preparation: £0. No paid API, no cloud resource, and no model download.

## Blockers for any label stronger than a local preview

1. Unsigned labels and an unexecuted held-out split.
2. No live-model measurement on the v2 set.
3. GitHub Actions did not execute the embedding tests, and the image was not published.
4. Cloud persistence is a validated sketch without the application adapters.
5. Shared-secret access and a single SQLite writer.

## Proposed merge and release procedure

Do not run this procedure as part of the assessment.

1. On a clean `develop/v2.0`, re-run the unit tests, the embedding tests with a prepared cache, the gates, the checksum command, and `python -m app.release_check`.
2. Confirm `git rev-parse main` and `git rev-parse v1.0.0^{commit}` are still `d22cd4cc3071baac235c48611629ee747faa997a`.
3. Confirm `git diff --exit-code d22cd4cc3071baac235c48611629ee747faa997a -- BENCHMARKS.md` is empty.
4. Open a pull request from `develop/v2.0` to `main`. Do not squash away the milestone commits unless the reviewer asks.
5. After merge, tag only when a human wants a release. Suggested name, if one is chosen later: a pre-release such as `v2.0.0-preview.1`. Do not tag a final `v2.0.0` while the blockers above remain.
6. The local image, Compose, PostgreSQL, and Terraform validate have now been executed. Publishing the image, pushing the tag, and `terraform apply` still wait for a separate approval. GitHub Actions must actually run before anyone says the workflow passed.
