# Release readiness

Recommended classification: **local engineering preview**.

No readiness percentage is assigned.

## Matrix

| Question | Evidence | Ready |
| --- | --- | --- |
| Can a person run the synthetic offline demo locally? | `scripts/release_demo.py` completed | Yes |
| Did the offline suite pass on this machine? | 204 passed, 1 skipped, gates exit 0, Python 3.12.3 | Yes |
| Are labels human-validated? | `pending_human_review` | No |
| Was the held-out split executed? | Refused by the runner | No |
| Was live Groq or Pinecone called? | Keys unset, switch unset | No |
| Is installation bit-for-bit reproducible? | Direct requirements only. `pip check` passed. No lock file | Partially |
| Will a fresh CI runner verify dense retrieval? | Only if a cache is prepared. Otherwise the job exits 2 and must be reported as not run | Not executed on GitHub |
| Was the image built? | Docker was not available | No |
| Does Compose share jobs and uploads between API and worker? | Both mount `mantis-data:/data` and the image points SQLite and `MANTIS_JOB_DIR` at `/data`. Compose was not started | Designed, not executed |
| Is SQLite a cloud database? | One writer | No |
| Is the Azure sketch deployable? | No blob adapter, PostgreSQL untested, Terraform not validated or applied | No |
| Does a database backup restore the application? | It restores job, audit, money, evidence, and review rows. PDFs and checkpoints are separate files | Partial |
| Were secrets found in git? | Fixtures and examples only. No history rewrite | No secret found |

## Human review still required

- Adjudicate `dev-21` (£400 in the stated amount, £650 from the fields). Do not treat either figure as signed.
- Review the development labels before any accuracy claim.
- Freeze the held-out set before the first held-out run.

## Outstanding infrastructure tests

- GitHub Actions on Python 3.11 and 3.12.
- `docker build` and a Compose run with a mounted model cache.
- `terraform fmt` and `terraform validate`. No apply.
- A PostgreSQL run of the existing models, only if a local server is already available.
- An object-storage adapter, which does not exist yet.

## Cost

Additional expenditure for this preparation: £0. No paid API, no cloud resource, and no model download.

## Blockers for any label stronger than a local preview

1. Unsigned labels and an unexecuted held-out split.
2. No live-model measurement on the v2 set.
3. Container and CI configurations are unexecuted.
4. Cloud persistence is a sketch without the application adapters.
5. Shared-secret access and a single SQLite writer.

## Proposed merge and release procedure

Do not run this procedure as part of the assessment.

1. On a clean `develop/v2.0`, re-run the unit tests, the embedding tests with a prepared cache, the gates, the checksum command, and `python -m app.release_check`.
2. Confirm `git rev-parse main` and `git rev-parse v1.0.0^{commit}` are still `d22cd4cc3071baac235c48611629ee747faa997a`.
3. Confirm `git diff --exit-code d22cd4cc3071baac235c48611629ee747faa997a -- BENCHMARKS.md` is empty.
4. Open a pull request from `develop/v2.0` to `main`. Do not squash away the milestone commits unless the reviewer asks.
5. After merge, tag only when a human wants a release. Suggested name, if one is chosen later: a pre-release such as `v2.0.0-preview.1`. Do not tag a final `v2.0.0` while the blockers above remain.
6. Do not push the tag, publish an image, or apply Terraform until those systems have actually been executed.
