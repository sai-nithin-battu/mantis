# Azure Container Apps, not yet created

This page prepares a public demo on Azure Container Apps. No resource group, registry, or container app has been created. The V1 site at https://mantis-laoq.onrender.com/ is a different host and is not part of this plan. GitHub Actions has not run for this Azure change.

`infra/terraform/` creates the consumption demo when `enable_resources` is true. That flag still defaults to false. The app image is `ghcr.io/sai-nithin-battu/mantis` pinned by digest. Registry, storage, Key Vault, PostgreSQL, the worker, and monitoring stay off unless their own flags are set. Do not apply until that plan is approved. A $10 budget alert is included and does not stop spending.

## What would be created, after approval

| Piece | Name | Why it is in the plan |
| --- | --- | --- |
| Resource group | `rg-mantis-v2` | One boundary so the demo can be deleted together. |
| Region | UK South | Close to this project. Use another region only if the subscription has no Container Apps quota there. |
| Container Apps environment | Consumption | The app is billed only while a replica is running. Dedicated workload profiles are reserved capacity and are not part of this plan. |
| Container app | `mantis-v2` | One external HTTPS ingress, target port 8000, health probe `/health`. |
| Scale | minimum 0, maximum 1 | Zero replicas while idle. One replica is enough for the demo and avoids a second copy of the SQLite file. |
| Size | 0.5 vCPU, 1 GiB | The smallest practical size for this image. |
| Registry | Not selected | See the cost section. A Basic registry is a daily charge even when the app is scaled to zero. |

Environment for the app:

```text
MANTIS_EXPOSURE=demo
MANTIS_BIND=0.0.0.0
MANTIS_PORT=8000
MANTIS_RETRIEVAL_STRATEGY=lexical
MANTIS_LIVE_INFERENCE=0
HF_HUB_OFFLINE=1
MANTIS_MAX_DESK_BYTES=33554432
```

Leave `GROQ_API_KEY`, `PINECONE_API_KEY`, and `MANTIS_API_TOKEN` unset. Azure injects `CONTAINER_APP_HOSTNAME`. The process allows that hostname and treats the public scheme as HTTPS, because the ingress terminates TLS and then connects to the container with HTTP. A caller-supplied `X-Forwarded-Proto` is still ignored unless `MANTIS_TRUSTED_PROXIES` names the immediate peer. Do not set `CONTAINER_APP_HOSTNAME` on a laptop.

The image starts as root only long enough to prepare `/data`, then `runuser` continues as `mantis`. SQLite files live on the container filesystem. Scale-to-zero and a new revision delete them. That is expected for this demo.

```mermaid
flowchart LR
  browser["Browser"] --> ingress["Container Apps HTTPS ingress"]
  ingress --> app["mantis process on 0.0.0.0:8000"]
  app --> sqlite["Ephemeral SQLite under /data"]
```

## Cost, checked on 12 December 2026

Microsoft's Container Apps billing page gives each subscription, each month, 180,000 vCPU-seconds, 360,000 GiB-seconds, and 2 million requests before consumption charges. At 0.5 vCPU and 1 GiB that grant covers about 100 hours of a running replica. With the minimum replica count at 0, idle time is not billed. An always-on replica is a different shape: public UK South examples put one 0.5 vCPU and 1 GiB replica for a full month near $48, which is outside the $10 plan. The demo must be allowed to scale to zero.

There is no free Azure Container Registry SKU in the current registry documentation. Basic registry list price is about $0.1666 per day, about $5 per month, including 10 GiB of storage, and that charge continues while the registry exists. A remote `az acr build` also consumes task compute. That registry is the part of this plan that does not fit a $0–$2 monthly target.

Leaving the registry out requires an image hosted somewhere else. This session cannot push to GitHub Container Registry, and it has no Docker daemon. Those alternatives stay closed until an image can be published without a new paid registry.

Log Analytics, if a workspace is attached, has its own ingestion price after the Azure Monitor free allowance. Demo logs should stay small, but that allowance was not read from this subscription. A budget alert at $5 can send mail. It does not stop spending. Azure for Students uses the subscription spending limit and the remaining credit for that. Do not remove the spending limit and do not convert the subscription to Pay-As-You-Go.

This session could not read the subscription, the remaining credit, or the UK South quota. Azure CLI is not installed here, and a device login was not started.

## What you can check in the portal

1. Sign in at https://portal.azure.com with the student account.
2. Subscriptions. Confirm the offer is Azure for Students, the state is Active, and a spending limit is on.
3. Cost Management + Billing. Read the remaining student credit. Do not add a payment method.
4. The same area, Budgets. A $5 budget can notify you. It is not a cap.
5. Usage + quotas for the subscription, filtered to UK South and Container Apps. The demo needs one consumption environment and one app.

## After an approved deployment

Rollback is a new revision that points at the previous image tag, or deactivating the latest revision in the container app. Cleanup that stops charges is deleting the resource group `rg-mantis-v2`, including the registry if one was created. Deleting the app alone leaves a registry billing.

GitHub Actions for `.github/workflows/v2-demo.yml` is a separate check. It has not run for this Azure change.
