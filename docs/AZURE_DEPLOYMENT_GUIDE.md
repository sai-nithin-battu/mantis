# Azure deployment guide

The restricted public demo is deployed. `enable_resources` still defaults to false, so a later plan creates nothing until that variable is set.

Public URL: https://mantis-v2.nicesea-55858031.germanywestcentral.azurecontainerapps.io

Image: `ghcr.io/sai-nithin-battu/mantis@sha256:dfc88cdc5ce1faff15c92ae89f26d116f1cc8d5f85fea1cb07d199c2e63145cc`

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

## Checks

Use `scripts/v2_azure_smoke.py` only against a local HTTP loopback simulation. Use `scripts/v2_azure_public_smoke.py` against the public HTTPS URL. Leave at least one minute between public checks that consume the 30-call rate limit.

On 13 December 2026, `scripts/v2_demo_smoke.py` passed against the public URL. `scripts/v2_azure_public_smoke.py` later printed `v2 azure public smoke passed`. The browser desk showed the £7,900.00 approval-threshold amount as a spending-limit exception, not as calculated VAT and not as a confirmed financial loss.

The 32 MiB desk cap was validated locally, including eviction of the oldest audit and rejection of one audit larger than the cap. Do not fill the public deployment to repeat that check.

## Cost

Germany West Central Consumption pricing read for this deployment is about $0.054 per hour while one 0.5 vCPU and 1 GiB replica is running. The monthly grant covers about 100 hours of that size. Scale-to-zero keeps idle time unbilled. The budget `mantis-v2-10` is filtered to `rg-mantis-v2` and reported £0.00 current spend on 13 December 2026. That alert does not stop spending. The student spending limit remained On.

## Rollback

1. Activate the previous revision of `mantis-v2`.
2. Or deploy a new revision pinned to the last known-good digest.
3. Delete `rg-mantis-v2` to remove the demo and stop its charges.

## Cleanup

Deleting the resource group removes the app and its environment. No Azure registry was created.
