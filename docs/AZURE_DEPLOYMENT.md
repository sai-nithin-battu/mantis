# Azure deployment option

The desk runs on one machine with SQLite. The restricted public demo is deployed separately on Azure Container Apps. The live shape, digest, and checks are in [AZURE.md](AZURE.md). This page remains the earlier private design. That private design was not applied: ingress on the live demo is external HTTPS, and there is no registry, storage account, or Key Vault. Local PostgreSQL 16 was tested for the job store and is not Azure Database for PostgreSQL.

## What would be required

| Service | Role | Charge |
| --- | --- | --- |
| Resource group | Naming boundary for one environment | No charge by itself |
| Container Registry | Store the image | Basic SKU is billed |
| Container Apps environment and API app | Run the API | vCPU and memory are billed while a replica is running |
| User-assigned managed identity | Pull the image and read Key Vault | No separate licence |
| Storage account | Uploads, private container | Capacity and operations are billed |
| Key Vault | Hold the API token | Operations are billed |

A free allowance on a new subscription is a discount, not a statement that the service is free. Prices change and this repository does not quote them.

## What is optional

| Service | Why it is optional |
| --- | --- |
| Worker container app | The API can run an audit in the request. A separate Azure worker was not deployed. |
| Azure Database for PostgreSQL | Not created. SQLite is the default. Local PostgreSQL 16 was tested and is not this service. |
| Log Analytics | Useful once more than one replica exists. Ingestion is billed. |
| Application Insights | Not declared. The process already logs JSON to stderr. A collector can read that later. |
| pgvector | Not part of this design. The adapter refuses to connect. |
| Langfuse | Not added. |

## How the pieces would connect

```mermaid
flowchart LR
  caller["Caller on a private network"] --> api["Container App API"]
  api --> identity["Managed identity"]
  identity --> vault["Key Vault"]
  identity --> registry["Container Registry"]
  api --> data["Private blob container"]
  worker["Worker app, optional"] --> data
```

The API token is a Key Vault secret reference on the container app. The value is not in Terraform. Ingress is `external_enabled = false`, so the app is not on the public internet in this sketch. HTTPS would terminate at the Container Apps ingress or at a private front door in front of it. The application still expects `MANTIS_EXPOSURE=network`, `MANTIS_BIND=0.0.0.0` inside the container, a host allow-list, and an origin that matches the host.

Rollback is a return to the previous container image tag and a new revision. `revision_mode` is `Single`, so one revision takes traffic. Schema changes are not reversed by an image rollback. Alembic downgrade was exercised on an empty synthetic file in the test suite, not on a production database.

## What this design does not do

It does not create accounts, networks, or databases. It does not make the shared secret into employee identity. It does not claim a tenant boundary or a GDPR assessment. Real client documents need a reviewed access model, encryption decisions, a retention schedule, and a tested backup of the database that is actually in use.
