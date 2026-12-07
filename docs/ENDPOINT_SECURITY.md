# Endpoint security

One process. Local mode is the default and does not authenticate callers. Bind it to `127.0.0.1`. Network mode requires `Authorization: Bearer` and a token from `secrets.token_urlsafe(32)`. The token is a shared secret, not a user and not a role.

| Route | Local mode | Network mode | Notes |
| --- | --- | --- | --- |
| `GET /health` | Public | Public | Status, service name, and exposure only. |
| `GET /` | Public | Public | The desk. It does not contain the token. |
| `GET /static/*` | Public | Public | Styles and the desk script. No secret is written here. |
| `GET /favicon.ico` | Public | Public | Icon only. |
| `GET /docs`, `GET /redoc`, `GET /openapi.json` | Public | Disabled | Network mode returns 404. |
| `POST /api/audit` | No token. Origin checked. | Bearer required | Upload. Size and PDF checks run before the pipeline. |
| `POST /api/audit/sample` | No token. Origin checked. | Bearer required | Starts an audit. |
| `GET /api/audits` | No token. Origin checked. | Bearer required | History and financial results. |
| `GET /api/metrics` | No token. Origin checked. | Bearer required | Monitoring averages. |

There is no administrative route. `review_confirmed` has no endpoint. A shared secret must not be treated as the identity of a reviewer.

In-memory rate limits and `MANTIS_MAX_AUDITS` apply to this process only. They do not guarantee a provider free-tier quota.

## Startup

Use `python -m app.serve`. Local mode binds to loopback and refuses `0.0.0.0`. Network mode also requires a token from `secrets.token_urlsafe(32)`. A 43-character placeholder is refused. Length is not entropy.

`uvicorn app.main:app` does not run that check. This process cannot inspect an ASGI server it did not launch. Lifespan still refuses a bad token, and requests whose `Host` is not loopback, `testserver`, or `MANTIS_ALLOWED_HOSTS` receive 400.

## Reverse proxy

By default `X-Forwarded-Proto`, `X-Forwarded-Host`, and `Forwarded` are ignored. Set `MANTIS_TRUSTED_PROXIES` to the immediate proxy address, and `MANTIS_ALLOWED_HOSTS` to the public name, before those headers can change the scheme or host. The proxy must forward `Authorization` and must not write it to its own logs. Client-supplied forwarding headers from any other address are not authentication and are not HTTPS.

## Request size

`Content-Length` above 16 MB plus a small multipart allowance is rejected before the route. Each PDF read stops at 8 MB. The batch stops at 16 MB. More than 40 pages is rejected before page text is extracted. A page or batch over the text budget, and a policy over 80 estimated chunks, is rejected before embedding. Retrieval reads at most 2,000 query characters and 5 clauses. The Groq client timeout does not cancel PDF parsing or an embedding that has already started. There is no audit-wide cancellation timeout.
