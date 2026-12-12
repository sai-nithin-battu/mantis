# Public demo on Render

This is the free public demo. It is one web service. The engineering preview in `docker-compose.yml` is a separate profile and is not what Render runs.

The published tags `v2.0.0-preview.1` and `v2.0.0-preview.2` are unchanged. This page does not deploy them.

## What the demo runs

- One container from the `Dockerfile`. The command is `python -m app.serve`.
- FastAPI and two SQLite files under `/data`.
- The offline rules reviewer. Leave `GROQ_API_KEY` unset and leave `MANTIS_LIVE_INFERENCE` unset or `0`.
- Lexical retrieval (`MANTIS_RETRIEVAL_STRATEGY=lexical`). That path does not load FastEmbed and does not download weights.
- The bundled sample audit at `POST /api/audit/sample`, and a synchronous PDF upload at `POST /api/audit`. No shared secret is placed in the page.

## What the demo does not run

PostgreSQL, the background worker, MCP, n8n, Pinecone, pgvector, dense or hybrid retrieval, and hosted Groq stay in the engineering preview. Do not add those services to the free web service. A second process writing the same SQLite file is not supported.

## Why preview.2 did not become reachable

Compared with the last image that binds a public interface (`d22cd4c`, `uvicorn` on `0.0.0.0:8000`), `v2.0.0-preview.2` (`5e54d25`) does three things Render cannot use:

1. `python -m app.serve` listens on `127.0.0.1` unless `MANTIS_BIND` is set. Render's proxy connects to the container address, not to loopback.
2. The listen port was `MANTIS_PORT` or `8000`. Render sets `PORT`, and the default value is `10000`.
3. Local mode refuses a public bind. Network mode requires a token on every API route, allows only listed hosts, and treats the container's plain HTTP as not HTTPS. Render terminates TLS and forwards HTTP. A browser `Origin` of `https://…onrender.com` then fails the origin check, so the desk can load while `POST /api/audit/sample` is refused. The public profile uses `demo` instead, which keeps the token off the page and still closes the stored-audit and job routes.

The four Render failure lines were not in this repository. If a deploy still fails after the settings below, copy the deploy log. Do not infer the line from the symptom.

The launcher now reads `PORT` when `MANTIS_PORT` is unset. When Render sets `RENDER=true` and exposure is `network`, the default bind is `0.0.0.0`. `RENDER_EXTERNAL_HOSTNAME` is an allowed host. When `RENDER_EXTERNAL_URL` starts with `https://`, the public scheme is HTTPS even though the proxy connection is HTTP. A caller-supplied `X-Forwarded-Proto` is still ignored unless `MANTIS_TRUSTED_PROXIES` names that peer. Local mode on Render refuses to start.

## Render settings

Use the blueprint in `render.yaml`, or set the same values by hand.

| Setting | Value |
| --- | --- |
| Runtime | Docker |
| Plan | Free. Additional cost £0. |
| Health check path | `/health` |
| Start command | Leave empty. The image entrypoint is the start command. |
| Disk | None. A persistent disk is a paid add-on. |

Do not put a secret in the image or the page. A token is optional and is only for the stored-audit and job routes:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

| Variable | Required | Value |
| --- | --- | --- |
| `MANTIS_EXPOSURE` | Yes | `demo`. This is not `network`. Network mode still requires a token on every API route. |
| `MANTIS_BIND` | Yes on this profile | `0.0.0.0` |
| `MANTIS_API_TOKEN` | No | Leave unset on the public demo. If you set one, it protects `GET /api/audits` and `/api/jobs` only. Do not put it in the page. |
| `MANTIS_RETRIEVAL_STRATEGY` | Yes for the free demo | `lexical` |
| `MANTIS_LIVE_INFERENCE` | Yes | `0` |
| `HF_HUB_OFFLINE` | Yes | `1` |
| `PORT` | Set by Render | Do not override it. |
| `GROQ_API_KEY` | No | Leave unset. |
| `PINECONE_API_KEY` | No | Leave unset. |
| `MANTIS_DATABASE_URL` | No | The image default `sqlite:////data/jobs.sqlite` is the job store. |
| `MANTIS_DB_PATH` | No | The image default `/data/desk.sqlite` is the desk store. |

`RENDER`, `RENDER_EXTERNAL_HOSTNAME`, and `RENDER_EXTERNAL_URL` are set by Render. Do not copy them into a local shell to skip the HTTPS check.

Open the site and run the sample audit. The button calls the synchronous audit route. The worker is not running, so queued `POST /api/jobs` is not part of this demo. `GET /api/audits` and the job routes stay closed unless a token is configured outside the page.

## Storage

`/data` is the container filesystem. On the free plan that disk is ephemeral. A restart, a new deploy, or the free-plan spin-down deletes the SQLite files and any queued PDFs. The demo does not promise that an audit is still there later. The engineering preview uses a Compose volume for the same files, and that volume is still local to the machine that runs Compose.

Demo mode also caps the desk file at 32 MiB (`MANTIS_MAX_DESK_BYTES`, default `33554432`). When a new audit would pass that cap, the oldest other desk rows are removed. One audit that cannot fit on its own is not stored, and the API returns HTTP 429. Local and network modes stay unbounded unless the variable is set. The job database is not on the public route. Queued uploads are deleted when a job completes or fails, and that path still requires the shared secret.

## Limits that stay in force

- Eight PDFs, 8 MB each, 16 MB together.
- The in-process rate limit defaults to 30 API calls a minute. It is not shared across instances and it does not cover a provider quota.
- Network mode hides `/docs`.
- Demo mode does not publish `/docs` or the stored-audit list. Network mode is unchanged and still requires the shared secret on every API route. That secret is not a user account, and it is not written into the browser script.

## Free-tier hours

Render's free-instance documentation, checked on 12 December 2026, gives each workspace 750 free instance hours per calendar month. Hours are consumed only while a free web service is running. A service with no inbound HTTP or WebSocket traffic for 15 minutes spins down, and the next request takes about a minute to wake. The filesystem is lost on spin-down, restart, and redeploy. Free web services cannot attach a persistent disk, scale past one instance, or open a shell. Outbound bandwidth and build minutes have their own included amounts. Past the bandwidth allowance, Render bills a workspace that has a payment method and otherwise suspends free services for the rest of the month. Past the build allowance, new builds stop. A free Postgres database expires after 30 days, stores 1 GB, and is limited to one per workspace. This demo does not create one.

One service that stayed awake for all of December would use 744 of the 750 hours. Two awake services cannot both stay inside the allowance. `mantis-laoq` is already the V1 demo. Do not create the second service until that hour balance is checked on the billing page and the V2 deploy is approved. This file does not provision anything.

## Engineering preview

Local Compose is unchanged:

```bash
export MANTIS_API_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
docker compose --profile worker up --build
```

That profile can mount a FastEmbed cache and can start PostgreSQL or n8n with the matching Compose profile. Those processes are not part of the free Render service.
