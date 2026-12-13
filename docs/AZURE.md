# Azure Container Apps public demo

The restricted Mantis V2 public demo is running on Azure Container Apps.

Public URL: https://mantis-v2.nicesea-55858031.germanywestcentral.azurecontainerapps.io

The V1 site at https://mantis-laoq.onrender.com/ is a different host and was left unchanged.

`infra/terraform/` creates the consumption demo when `enable_resources` is true. That flag still defaults to false. The app image is `ghcr.io/sai-nithin-battu/mantis` pinned by digest. Registry, storage, Key Vault, PostgreSQL, the worker, and monitoring stay off unless their own flags are set. A $10 budget alert is included and does not stop spending.

## Deployed configuration

| Piece | Value |
| --- | --- |
| Resource group | `rg-mantis-v2`, still in UK South, where it was created |
| Container Apps region | Germany West Central |
| Environment | `mantis-v2-env`, Consumption workload profile |
| Container app | `mantis-v2` |
| Image | `ghcr.io/sai-nithin-battu/mantis@sha256:dfc88cdc5ce1faff15c92ae89f26d116f1cc8d5f85fea1cb07d199c2e63145cc` |
| Ingress | External HTTPS, insecure connections off, target port 8000 |
| Scale | Minimum replicas 0, maximum replicas 1, HTTP scale rule `http-scaler` |
| Size | 0.5 vCPU, 1 GiB |
| Registry | Not created |
| Budget | `mantis-v2-10`, amount 10, filtered to resource group `rg-mantis-v2` |

The subscription policy `sys.regionrestriction` allows Austria East, Germany West Central, Norway East, Denmark East, and Spain Central. UK South is outside that list, so the environment cannot be created there. Germany West Central is permitted and lists a Consumption profile. The resource group location cannot be changed in place, so the group stays in UK South and the environment runs in Germany West Central.

Environment for the app:

```text
MANTIS_EXPOSURE=demo
MANTIS_BIND=0.0.0.0
MANTIS_PORT=8000
MANTIS_RETRIEVAL_STRATEGY=lexical
MANTIS_LIVE_INFERENCE=0
HF_HUB_OFFLINE=1
MANTIS_MAX_DESK_BYTES=33554432
LANGSMITH_TRACING=false
LANGCHAIN_TRACING_V2=false
MANTIS_ALLOWED_HOSTS=<public container app hostname>
CONTAINER_APP_HOSTNAME=<public container app hostname>
```

`GROQ_API_KEY`, `PINECONE_API_KEY`, and `MANTIS_API_TOKEN` are unset. The public hostname is allowed explicitly. HTTPS terminates at the ingress and then connects to the container with HTTP. A caller-supplied `X-Forwarded-Proto` is still ignored unless `MANTIS_TRUSTED_PROXIES` names the immediate peer.

The image starts as root only long enough to prepare `/data`, then `runuser` continues as `mantis`. SQLite files live on the container filesystem. Scale-to-zero and a new revision delete them. That is expected for this demo.

```mermaid
flowchart LR
  browser["Browser"] --> ingress["Container Apps HTTPS ingress"]
  ingress --> app["mantis process on 0.0.0.0:8000"]
  app --> sqlite["Ephemeral SQLite under /data"]
```

## Smoke checks

`scripts/v2_azure_smoke.py` is the local proxy simulation. It accepts only an HTTP loopback URL and still checks probe hosts `10.0.0.12` and `127.0.0.1`, rejects `evil.example`, and rejects an IP host on the API. GitHub Actions run 49043399857 printed `v2 azure smoke passed` for that simulated container.

`scripts/v2_azure_public_smoke.py` is the public HTTPS check. It uses the URL hostname, does not send probe IP Host headers, and still refuses an unknown host.

On 13 December 2026, after the corrected digest was deployed:

- `/health` returned HTTP 200, `status=ok`, and `exposure=demo`.
- The running revision image is the digest above. The revision reported `Healthy`.
- `scripts/v2_demo_smoke.py` against the public URL printed `v2 demo smoke passed`.
- The first public smoke attempt, immediately after that demo smoke, stopped because the forwarded-header check received HTTP 429 from the per-minute rate limit.
- The next public smoke attempt reached the rate-limit loop and then failed with `Connection reset by peer`. Health remained HTTP 200 afterwards.
- After the rate-limit window, `scripts/v2_azure_public_smoke.py` printed `v2 azure public smoke passed`.
- `scripts/v2_azure_smoke.py` refused the public HTTPS URL and named the public script.
- The browser sample audit completed. The £4,500.00 rate difference and the £1,800.00 travel excess were shown as confirmed discrepancies. The £7,900.00 amount was shown as `Approval threshold exceedance: £7900.00. This is a spending-limit exception, not a confirmed financial loss.` The page text did not contain `Calculated VAT`. The confirmed total stayed withheld.
- The 32 MiB cap was measured locally. It was not filled on the public deployment.

Earlier checks on 12 December 2026, against digest `sha256:6ded82c18bdd285a0b8260c5bf3c001817cdcc376c21eec10c4efc50915aa033`, recorded sample and upload HTTP 201, offline execution, citation verification rate 1.0, malformed PDF HTTP 400, oversized upload HTTP 413, nine files HTTP 400, closed audit and job routes HTTP 401, and documentation paths HTTP 404. Those earlier checks also observed the previous revision at 0 replicas and `ScaledToZero` after idle time. `scripts/v2_azure_smoke.py` then failed against the public URL with `probe ip host 404`, which is why the public check is a separate script.

## Cost

Germany West Central retail prices read for this deployment are $0.000024 per vCPU-second of active usage, $0.000003 per GiB-second of active memory, and $0.40 per million requests. At 0.5 vCPU and 1 GiB, one running replica is about $0.054 per hour. The monthly grant of 180,000 vCPU-seconds, 360,000 GiB-seconds, and 2 million requests covers about 100 hours of this replica size. Idle time is not billed while the replica count is zero. An always-on replica for a 730-hour month would be about $39.42, which is outside the $10 alert plan.

On 13 December 2026 the budget `mantis-v2-10` reported current spend £0.00. That figure is the budget reading, not an invoice. The Azure for Students spending limit remained On. Do not remove the spending limit and do not convert the subscription to Pay-As-You-Go.

GHCR adds no Azure registry charge. A Basic Azure registry, PostgreSQL, a storage account, Key Vault, a worker, and Log Analytics were not created.

## Known limitations

- The resource group remains in UK South. Child Container Apps resources run in Germany West Central.
- Azure returned `minReplicas` as null after deployment. Terraform state stores minimum replicas 0.
- A plan after the digest deploy still proposes ingress `traffic_weight` and probe `transport = "HTTP"`. That plan is 0 to add, 1 to change, and 0 to destroy. It does not change the hostname or the digest.
- Demo mode is one shared SQLite file. It is not tenant isolation.
- Stored audits disappear when the replica scales to zero or a new revision starts.
- The $10 budget sends mail. It does not stop spending.
- Prompt-injection checks report detection and containment separately. Phrase detection is not a complete injection defence.
- The 47 documented HIGH image findings remain accepted only for this restricted public demo until 11 January 2027.
- This deployment is a restricted public demo. It is not enterprise production readiness.

## Rollback

1. In Container Apps, open `mantis-v2` and activate the previous revision. That revision still points at the previous digest.
2. Or deploy a new revision whose image is the last known-good `ghcr.io/sai-nithin-battu/mantis@sha256:…`.
3. To stop all demo charges, delete the resource group `rg-mantis-v2`. With the registry, database, and workspace left off, that group is the app and its environment.

## Cleanup

Deleting the resource group removes the app. There is no registry charge because no Azure registry is created.
