# Maintained V1 public demo

The live site is https://mantis-laoq.onrender.com/. On 12 December 2026 its health body was `{"status":"ok","service":"mantis"}`, which is the V1 probe. `POST /api/audit/sample` returned HTTP 500 `The audit failed before a result could be saved.` in about five seconds. Render's deploy log was not available. That body is raised only when the audit graph throws before a row is saved. The extractor does not catch a hosted-model error. A failure of that shape matches a Groq call that does not complete. It is not proof of the provider's exact status code.

Tag `v1.0.0` points at `d22cd4c`. That is the benchmarked release. This branch adds the maintenance patch on top and does not move `v1.0.0`, `v2.0.0-preview.1`, or `v2.0.0-preview.2`. `BENCHMARKS.md` is unchanged from `v1.0.0`.

A hosted failure is retried with the rules reviewer only when the exception comes from the provider or the network and a Groq key is configured. A bug in the application is returned as a failed audit and is not saved as a rules review. With no key, the sample is the rules reviewer from the start. A missing FastEmbed cache does not stop that sample: indexing failures were already ignored, and the image sets `HF_HUB_OFFLINE=1`.

## What changed

- If a hosted provider or network error is raised while `GROQ_API_KEY` is set, the same documents are reviewed again by the existing rules reviewer and the result is saved. Other exceptions are not retried.
- The response header `X-Mantis-Analysis` is `rules` for that saved review. The desk says the hosted call failed. A review with no key still uses `offline`.
- If the rules reviewer also throws, the error names both exception classes and does not include the provider body.
- The image reads `PORT` when Render sets it, and otherwise listens on `8000`. The bind stays `0.0.0.0`.
- `HF_HUB_OFFLINE=1` is set in the image so the free instance does not download embedding weights. Policy indexing already continues when that cache is missing.

The verifier, the upload limits, and the citation check are the same code as `d22cd4c`.

## Render settings for the existing service

Keep the service that owns `mantis-laoq`. Do not point it at `main`.

| Setting | Value |
| --- | --- |
| Repository | `sai-nithin-battu/mantis` |
| Branch | `release/v1.0-render` |
| Runtime | Docker |
| Plan | Free |
| Health check path | `/health` |
| Auto-deploy | On for this branch only |

In the Render dashboard, set the service branch to `release/v1.0-render` and turn off auto-deploy from `main`. A push to `main` is the V2 preview and must not replace this service.

| Variable | Required | Value |
| --- | --- | --- |
| `PORT` | Set by Render | Do not pin a second port. |
| `GROQ_API_KEY` | No | Leave it only if you still want a live model attempt. A failed call now saves the rules review. |
| `GROQ_MODEL` | No | Unset uses `openai/gpt-oss-120b`. |
| `PINECONE_API_KEY` | No | Leave unset on the free demo. |
| `HF_HUB_OFFLINE` | Set in the image | `1` |

No new disk, database, or worker. SQLite stays on the instance filesystem. A spin-down or redeploy deletes saved audits. That was already true for V1.

## Rollback

Render can roll back to one of the two previous deploys. The previous successful image is the `d22cd4c` image that binds port `8000` and returns HTTP 500 for the sample when the hosted call throws. Rolling back restores that failure. To return to the benchmarked source without the maintenance patch, deploy commit `d22cd4c` rather than deleting the branch.
