# Azure deployment guide

The restricted public demo is deployed. `enable_resources` still defaults to false, so a later plan creates nothing until that variable is set.

Public URL: https://mantis-v2.nicesea-55858031.germanywestcentral.azurecontainerapps.io

Image: `ghcr.io/sai-nithin-battu/mantis@sha256:6ded82c18bdd285a0b8260c5bf3c001817cdcc376c21eec10c4efc50915aa033`

## Deployed shape

- Resource group `rg-mantis-v2` remains in UK South.
- Container Apps environment `mantis-v2-env` and app `mantis-v2` run in Germany West Central on the Consumption profile.
- External HTTPS ingress, target port 8000, probe `/health`.
- 0.5 vCPU, 1 GiB, minimum replicas 0, maximum 1.
- Environment: `MANTIS_EXPOSURE=demo`, `MANTIS_BIND=0.0.0.0`, `MANTIS_PORT=8000`, `MANTIS_RETRIEVAL_STRATEGY=lexical`, `MANTIS_LIVE_INFERENCE=0`, `HF_HUB_OFFLINE=1`, `MANTIS_MAX_DESK_BYTES=33554432`.
- `MANTIS_ALLOWED_HOSTS` and `CONTAINER_APP_HOSTNAME` are set to the public container app hostname.
- `GROQ_API_KEY`, `PINECONE_API_KEY`, and `MANTIS_API_TOKEN` are unset.
- Registry, storage, Key Vault, PostgreSQL, the worker, and monitoring were not created.

The public hostname is allowed explicitly. HTTPS terminates at the ingress. Do not set `CONTAINER_APP_HOSTNAME` on a laptop.

## Live checks, 12 December 2026

`scripts/v2_demo_smoke.py` passed against the public URL. The sample audit and the three-document upload completed offline, with citation verification rate 1.0 and Decimal amounts `4500.00`, `1800.00`, and `7900.00`. Malformed PDF upload returned 400. Oversized upload returned 413. Stored audits and jobs returned 401. Documentation paths returned 404. The rate limit returned 429. The idle revision later reported 0 replicas and `ScaledToZero`.

`scripts/v2_azure_smoke.py` did not pass against the public URL, because the ingress returned 404 for the probe IP host header used by that local simulation.

## Cost

Germany West Central Consumption pricing read for this deployment is about $0.054 per hour while one 0.5 vCPU and 1 GiB replica is running. The monthly grant covers about 100 hours of that size. Scale-to-zero keeps idle time unbilled. The budget `mantis-v2-10` is filtered to `rg-mantis-v2` and reported £0.00 current spend. That alert does not stop spending. The student spending limit remained On.

## Rollback

1. Activate the previous revision of `mantis-v2`.
2. Or deploy a new revision pinned to the last known-good digest.
3. Delete `rg-mantis-v2` to remove the demo and stop its charges.

## Cleanup

Deleting the resource group removes the app and its environment. No Azure registry was created.
