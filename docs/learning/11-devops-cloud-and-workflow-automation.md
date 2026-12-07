# DevOps, cloud, and workflow automation

This note matches the preview published on `main` as [v2.0.0-preview.1](https://github.com/sai-nithin-battu/mantis/releases/tag/v2.0.0-preview.1). The image, Compose, a local PostgreSQL 16 server, n8n 1.76.1, and Terraform validate were executed on the remote Ubuntu builder. GitHub Actions has run on `main`. Azure was not applied.

## Images and containers

An image is a filesystem plus a start command. A container is a running copy of that image. `Dockerfile` starts from `python:3.11-slim`, installs `requirements.lock`, and copies the application. The entrypoint starts as root only to prepare `/data`, then continues as user `mantis` (uid 10001). `HF_HUB_OFFLINE=1` stops a startup download of embedding weights. Those weights have to be mounted at `/models`. A read-only mount is copied to a writable cache inside the container.

`.dockerignore` leaves out `.env`, git metadata, virtual environments, SQLite files, tests, and checkpoint names so they are not copied into the build context.

The image was built locally as `mantis:preview`, 267,744,074 bytes. It was not published.

```mermaid
flowchart LR
  dockerfile["Dockerfile"] --> image["mantis:preview"]
  weights["/models cache"] --> container["Container"]
  image --> container
  volume["/data volume"] --> container
```

## Compose, volumes, and networks

`docker-compose.yml` describes an API service, a worker profile, a PostgreSQL profile, and an n8n profile. Only the API is in the default set. The published port is `127.0.0.1:8000:8000`, so the host loopback is the only published address. Inside the container the process binds `0.0.0.0` because local mode would refuse that bind, and network mode is set for the API service. The token comes from the shell, not from the file.

A named volume `mantis-data` is the SQLite and upload directory. A volume survives `docker compose down` unless the operator removes it. SQLite still allows one writer. The worker profile must stay at one replica, and it should not run beside a second API process on the same file.

Compose was started locally with the API and one worker, and again with n8n on the same network. The published port stayed on loopback.

## Environment variables and secrets

The process reads configuration from the environment. `MANTIS_API_TOKEN`, `GROQ_API_KEY`, and `PINECONE_API_KEY` are secrets. They belong in the environment or in Key Vault, not in git, not in an image layer, and not in an n8n export. The workflow JSON uses `{{$env.MANTIS_API_TOKEN}}`.

Rotation is a new value and a restart. The shared token is one lock for the deployment. It does not name a person.

## CI, delivery, and deployment

Continuous integration builds and tests each change. Continuous delivery keeps a tested artefact ready to release, and a person still approves the release. Continuous deployment releases every green build without that approval.

`.github/workflows/ci.yml` runs on pull requests and on pushes to `main` and `develop/v2.0`. It installs dependencies, runs `pip check`, compiles, checks dataset checksums, runs `app.release_check`, and runs offline pytest. When the FastEmbed cache is absent, embedding pytest is not executed: the step records `INTEGRATION PREREQUISITE UNAVAILABLE` and does not download weights. Gates run on Python 3.11. A separate job builds an image and does not push it. Permissions are `contents: read`. On `main`, run 47737939299 succeeded. A green Actions run is not a hosted-model score.

## Infrastructure as code and Terraform

Infrastructure as code is the description of servers and networks in files, reviewed like application code. Terraform is the tool this repository keeps. A second tool was not added.

`infra/terraform` describes Azure resources behind `enable_resources`, which defaults to false. On the release machine, Terraform 1.9.8 and azurerm 3.117.1 passed `fmt -check`, `init -backend=false`, and `validate`. `apply` was not run. No Azure resources were created.

State can store ids and the sensitive database password. It must not be committed.

## Azure pieces in the sketch

| Piece | What it would do | Tested? |
| --- | --- | --- |
| Container Apps | Run the API, and optionally the worker, as revisions | No |
| Container Registry | Hold the image | No |
| Managed identity | Pull the image without a registry password | No |
| Key Vault | Store the API token | No |
| Storage account | Private container for uploads | No |
| PostgreSQL flexible server | Optional Azure database. It was not created. Local PostgreSQL 16 was tested separately | No |
| Log Analytics | Optional logs | No |

Rollback of the application is a previous image tag. Rollback of a schema is a separate Alembic downgrade and can drop data. Read `docs/AZURE_DEPLOYMENT.md` before treating any of this as a bill of materials that exists.

## Health checks

The image `HEALTHCHECK` and the Compose healthcheck both request `GET /health`. That route returns status, service, and exposure. It does not check the database or the model provider. `/health/operations` adds the circuit and the execution mode. A healthy process can still be in offline mode. That is the intended default.

## Backup and recovery

`test_sqlite_backup_restores_the_amount` copies a temporary database and reads £50.00 back from the copy. Stop writers before copying a live file. PostgreSQL `pg_dump` and `pg_restore` were exercised locally for £50.00. GitHub Actions deselects that backup test.

Interrupted jobs return to the queue after the lease expires. The fence stops an old worker from writing over the new attempt.

## n8n and workflow automation

n8n is a workflow runner. The definition in `automation/n8n/mantis-audit.json` is: submit a synthetic invoice, poll the job, classify, then write either a human-review record or a completion record. There is no email node and no payment node. `meta.executed` is false.

`app/workflow.py` performs those steps with the FastAPI test client. `tests/test_workflow.py` checks the JSON shape, the classification rules, idempotency, and a poll limit. That is the tested path. n8n itself did not run. Node.js is present on the machine and was not used to install n8n. Docker is not present, and no n8n account was created.

Verified findings and unverified findings stay separate. A completed job with any unverified finding is `human_review`. A job that never reaches a terminal state is `interrupted`.

## Trade-offs

| Choice | Why |
| --- | --- |
| SQLite for the tested desk | One file, one writer, no extra server |
| PostgreSQL in Compose and Terraform as optional | The models exist, the server does not |
| In-memory traces | No collector to operate or to leak text to |
| n8n JSON plus a Python runner | The steps can be tested without the product |
| Azure sketch behind a flag | The design can be reviewed without creating resources |
| Unpinned package versions | Avoids an unplanned upgrade of a working set |

## Debugging exercises

1. Read `Dockerfile` and list every path that is writable by `mantis`. Confirm `/data` and `/models` are created before `USER mantis`.
2. Read `docker-compose.yml` and explain why the API sets `MANTIS_BIND=0.0.0.0` while the port is `127.0.0.1:8000:8000`.
3. Run `python -m app.release_check`. It should print that the deployment files passed static checks. It does not build an image.
4. Run the workflow test and find the line that proves n8n did not execute.
5. Open `infra/terraform/variables.tf` and confirm `enable_resources` defaults to false.

## Independent exercises

1. Add a sixth node name to a copy of the n8n JSON and show that a connection to a missing node would fail the assertion in `test_n8n_definition_is_import_shaped_and_has_no_secret`.
2. Draw the difference between CI, continuous delivery, and continuous deployment in three sentences, using this repository's workflow as the CI example.
3. Explain why a managed identity removes a registry password and still does not remove the need for the API token.

## Interview explanations

**Why is a green Compose file not a deployment?** Nothing called the Docker engine. The file can still contain an invalid key that only `docker compose config` would reject.

**Why bind to loopback on the host?** The container can listen on all of its own interfaces while the host publishes only `127.0.0.1`. A public cloud ingress is a separate decision and is switched off in the Terraform sketch.

**What is the difference between a volume and an image layer?** The image is replaced on rebuild. The volume keeps SQLite and uploads. Losing the volume loses the audits unless a backup was taken.

**Why can Terraform state be sensitive?** It stores attribute values, including sensitive variables, so a committed state file can leak a database password even when the `.tf` files do not.

**When would you not add n8n?** When the steps are a few HTTP calls the application already exposes, and the runner would be an untested extra service. The JSON is there for a later import. The tested runner is Python.
