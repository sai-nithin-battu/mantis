# Known limitations

- The public demo is an offline rules reviewer. It is not a live model and not a production service.
- V1 measurements in `BENCHMARKS.md` are a different system and a different set.
- V2 development labels are unsigned. The held-out split has not been scored.
- Injection detection is a phrase list plus a few structural signals. A paraphrase can miss both. Containment is separate: the document wrapper stays closed, a PDF cannot call a tool, and a confirmed loss still needs a closed rule. That is not a complete solution.
- The demo database is one SQLite file. It is not per-user isolation.
- On a cloud free tier or on Container Apps with a minimum of zero replicas, that file disappears when the container stops.
- The desk cap is 32 MiB in demo mode. Older rows are deleted to make room.
- PostgreSQL, the worker, MCP, and n8n stay in the local engineering profile. They were not redeployed.
- Dense retrieval needs a prepared embedding cache. The image sets `HF_HUB_OFFLINE=1` and does not download weights.
- Two audits run at once in one process. The rate limit is also per process.
- Azure resources have not been created. Render V1 at https://mantis-laoq.onrender.com/ is unchanged.
- `orjson` is not in the lock. `langgraph-sdk` 0.4.17 and `langsmith` 0.16.12 use `meteorjson` 3.13.0. Upstream `orjson` 3.13.0 is still unfixed. See `SECURITY.md`.
- GitHub Actions has not run for this branch on GitHub. The same checks were run locally. The GHCR image is not published until that workflow runs.
