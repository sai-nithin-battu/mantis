# Azure deployment guide

No Azure resource has been created. This work spent $0. `enable_resources` is still false. Do not apply `infra/terraform/` until that plan is approved. The container must keep `MANTIS_LIVE_INFERENCE` unset.

## Shape, after a separate approval

- Resource group `rg-mantis-v2` in UK South.
- Container Apps consumption environment, app `mantis-v2`.
- External HTTPS ingress, target port 8000, probe `/health`.
- 0.5 vCPU, 1 GiB, minimum replicas 0, maximum 1.
- Environment: `MANTIS_EXPOSURE=demo`, `MANTIS_BIND=0.0.0.0`, `MANTIS_PORT=8000`, `MANTIS_RETRIEVAL_STRATEGY=lexical`, `MANTIS_LIVE_INFERENCE=0`, `HF_HUB_OFFLINE=1`, `MANTIS_MAX_DESK_BYTES=33554432`.
- Leave `GROQ_API_KEY`, `PINECONE_API_KEY`, and `MANTIS_API_TOKEN` unset.

Azure sets `CONTAINER_APP_HOSTNAME`. The process allows that host and treats the public scheme as HTTPS because the ingress terminates TLS. A caller-supplied `X-Forwarded-Proto` is ignored unless `MANTIS_TRUSTED_PROXIES` names the peer. Do not set `CONTAINER_APP_HOSTNAME` on a laptop. Local exposure on Azure refuses to start.

## Image

Azure pulls `ghcr.io/sai-nithin-battu/mantis@sha256:…`. The digest is the output of the `publish` job. Do not put a moving tag in `container_digest`. GHCR is free for a public image. Do not set `enable_registry`.

## Cost, checked on 12 December 2026

The consumption grant is 180,000 vCPU-seconds, 360,000 GiB-seconds, and 2 million requests per subscription per month. At 0.5 vCPU and 1 GiB that is about 100 hours of a running replica. Idle time is not billed when the minimum is 0, so a quiet demo stays inside the $10 ceiling. An always-on replica for a month is about $48 in public UK South examples and is outside that ceiling.

GHCR adds $0. A Basic Azure registry is about $0.17 per day and is not in the plan. PostgreSQL B1ms, a storage account, Key Vault, a worker, and Log Analytics are not in the plan. Those flags stay false.

The Terraform budget is $10 per month in the subscription's billing currency. It sends mail at 50% actual, 90% actual, and 100% forecast. That mail is not a spending cap. Azure continues to charge after the mail is sent. The student subscription spending limit is the control that stops charges. Do not remove it and do not convert the subscription to Pay-As-You-Go. The balance was not read because Azure CLI is not installed here.

## Rollback

1. In Container Apps, open `mantis-v2` and activate the previous revision. That revision still points at the previous digest.
2. Or deploy a new revision whose image is the last known-good `ghcr.io/sai-nithin-battu/mantis@sha256:…`.
3. To stop all demo charges, delete the resource group `rg-mantis-v2`. With the registry, database, and workspace left off, that group is the app and its environment.

## Cleanup

Deleting the resource group removes the app. There is no registry charge because no Azure registry is created.
