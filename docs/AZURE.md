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
| Image | `ghcr.io/sai-nithin-battu/mantis@sha256:6ded82c18bdd285a0b8260c5bf3c001817cdcc376c21eec10c4efc50915aa033` |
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

`GROQ_API_KEY`, `PINECONE_API_KEY`, and `MANTIS_API_TOKEN` are unset. The public hostname is allowed explicitly because the live app rejected that host before those two values were set. HTTPS terminates at the ingress and then connects to the container with HTTP. A caller-supplied `X-Forwarded-Proto` is still ignored unless `MANTIS_TRUSTED_PROXIES` names the immediate peer.

The image starts as root only long enough to prepare `/data`, then `runuser` continues as `mantis`. SQLite files live on the container filesystem. Scale-to-zero and a new revision delete them. That is expected for this demo.

```mermaid
flowchart LR
  browser["Browser"] --> ingress["Container Apps HTTPS ingress"]
  ingress --> app["mantis process on 0.0.0.0:8000"]
  app --> sqlite["Ephemeral SQLite under /data"]
```

## Smoke checks on 12 December 2026

These results were measured against the live URL after the Germany West Central deployment.

- `/health` returned HTTP 200, `status=ok`, and `exposure=demo`.
- The running revision image is the digest above. The revision later reported `Healthy`, and the container started with restart count 0.
- HTTP `/health` returned 301 to the HTTPS URL.
- `scripts/v2_demo_smoke.py` against the public URL printed `v2 demo smoke passed`.
- The sample audit and the three-document upload each returned HTTP 201, status `completed`, `execution_mode=offline`, and citation verification rate 1.0.
- Confirmed Decimal amounts were `4500.00` from `(145.00 - 120.00) * 180`, `1800.00` from `6800.00 - 5000.00`, and `7900.00` from `32900.00 - 25000.00`.
- `4500.00` and `1800.00` were confirmed discrepancies. `7900.00` was a confirmed calculation with effect `information` and `impact_confirmed=false`. The audit total stayed `review`, and `confirmed_financial_total` was null because the losses may overlap.
- Sample and upload audit ids differed.
- A malformed PDF returned HTTP 400. A file over 8 MB returned HTTP 413. Nine files returned HTTP 400.
- `/api/audits` and `POST /api/jobs` returned HTTP 401. `/docs`, `/redoc`, and `/openapi.json` returned HTTP 404.
- The demo smoke test received HTTP 429 from the rate limit.
- `/health/operations` reported `execution_mode=offline`, `live_inference=false`, `hosted_inference=disabled`, and `process_model_calls=0`. Container logs contained lexical retrieval and offline review, and did not contain Groq, Pinecone, or OpenAI.
- After the checks, `/data/desk.sqlite` was 40960 bytes and `/data/jobs.sqlite` was 90112 bytes. The desk cap is 33554432 bytes. The cap itself was not filled to the point of rejection.
- After the idle period, the revision reported 0 replicas and `ScaledToZero`.
- The browser desk loaded, and the one-click sample audit completed with 100% of citations found on the named page.

`scripts/v2_azure_smoke.py` is written for a local simulated host and sets probe `Host` headers. Against the public ingress, the probe IP host check returned HTTP 404, so that script did not pass on the live URL.

## Cost, checked on 12 December 2026

Germany West Central retail prices read for this deployment are $0.000024 per vCPU-second of active usage, $0.000003 per GiB-second of active memory, and $0.40 per million requests. At 0.5 vCPU and 1 GiB, one running replica is about $0.054 per hour. The monthly grant of 180,000 vCPU-seconds, 360,000 GiB-seconds, and 2 million requests covers about 100 hours of this replica size. Idle time is not billed while the replica count is zero. An always-on replica for a 730-hour month would be about $39.42, which is outside the $10 alert plan.

The budget `mantis-v2-10` reported current spend £0.00. A month-to-date Cost Management query returned no rows earlier in this deployment, and a later retry was refused with HTTP 429. Those figures are not an invoice. The Azure for Students spending limit remained On. Do not remove the spending limit and do not convert the subscription to Pay-As-You-Go.

GHCR adds no Azure registry charge. A Basic Azure registry, PostgreSQL, a storage account, Key Vault, a worker, and Log Analytics were not created.

## Known limitations

- The resource group remains in UK South. Child Container Apps resources run in Germany West Central.
- Azure returned `minReplicas` as null after deployment. Terraform state stores minimum replicas 0, and the idle revision scaled to zero.
- Demo mode is one shared SQLite file. It is not tenant isolation.
- Stored audits disappear when the replica scales to zero or a new revision starts.
- The $10 budget sends mail. It does not stop spending.
- The desk labels an information-effect calculation as calculated VAT. The API classifies the £7900.00 approval-threshold figure as `spending_limit` with effect `information`, and it is not a confirmed loss.
- Prompt-injection checks report detection and containment separately. Phrase detection is not a complete injection defence.
- The 47 documented HIGH image findings remain accepted only for this restricted public demo until 11 January 2027.

## Rollback

1. In Container Apps, open `mantis-v2` and activate the previous revision. That revision still points at the previous digest.
2. Or deploy a new revision whose image is the last known-good `ghcr.io/sai-nithin-battu/mantis@sha256:…`.
3. To stop all demo charges, delete the resource group `rg-mantis-v2`. With the registry, database, and workspace left off, that group is the app and its environment.

## Cleanup

Deleting the resource group removes the app. There is no registry charge because no Azure registry is created.
