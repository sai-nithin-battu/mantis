# API security for one deployment

## Authentication and authorisation

Authentication answers "which caller is this?". Authorisation answers "what may that caller do?". Mantis network mode only answers the first question, and only for one shared secret. Everyone who has the secret can upload, read every audit, and spend the model quota. There is no second permission.

`review_confirmed` is reserved and has no action. Confirming a financial finding needs a person who can be named later. A deployment token cannot be that person, because rotation and sharing would make the record unaccountable. Individual authentication, then authorisation, would be required before a human review changes a score.

## API keys, JWTs, and OAuth

The bearer token is an API key: a high-entropy string compared on the server. A JWT is a signed set of claims, such as a user id and an expiry. OAuth is a protocol for obtaining those claims from an identity service. Mantis does not need those, and it does not pretend the shared secret is either of them. Generate the secret with `secrets.token_urlsafe(32)`. Store it in the environment. Rotate it by changing the variable and restarting every process. Old tokens stop working only after that restart. There is no per-person revocation.

## Constant-time comparison

`==` can return faster when the first differing character is early. `hmac.compare_digest` compares the SHA-256 of the presented token with the SHA-256 of the expected token, so the comparison does not follow the guess. The secret is not taken from the query string, not written into the HTML, and not stored in `localStorage` or `sessionStorage`. The desk field is a masked text input, not a password field, so the page does not ask the browser to save it. A browser can still remember whatever the operator types. That is outside this process.

## Environment variables

`MANTIS_EXPOSURE` is `local` or `network`. Anything else refuses to start. Network mode also refuses to start when `MANTIS_API_TOKEN` is missing or shorter than 43 characters. That is fail closed. Fail open would be serving the API with no token because the variable was unset.

## CORS and the browser

CORS is a browser rule about reading a response. It is not authentication. A page on another site can still cause the browser to send a request. Mantis refuses an `Origin` that is not this host, so that request does not run an audit. Curl on the same machine sends no `Origin`. On loopback, that curl is unauthenticated in local mode. Binding to `127.0.0.1` limits who can open the socket. It does not prove who the caller is.

## Rate limits and exhaustion

The process counts API calls in memory, caps concurrent audits at two, rejects uploads over 8 MB before parsing, and can stop after `MANTIS_MAX_AUDITS`. Those controls die with the process. A second machine does not see them. They do not measure Groq tokens. HTTPS matters because a bearer token on plain HTTP can be copied off the network. Network mode therefore rejects a non-local host that is not using HTTPS.

## Startup and proxies

`python -m app.serve` is the supported start. Local mode will not bind to `0.0.0.0`. Network mode will not start on a placeholder token. `secrets.token_urlsafe(32)` is the generator to use. A long string of the same character is still a bad secret.

Uvicorn started on its own skips the bind check. The app cannot reach into that process and change the socket.

A reverse proxy's `X-Forwarded-Proto` is trusted only when the TCP peer is listed in `MANTIS_TRUSTED_PROXIES`. Otherwise a client can claim to be HTTPS. The proxy has to forward `Authorization` and keep it out of its logs.

## How to test it

```bash
PYTHONPATH=. python3 -m pytest tests/test_access.py -q
```

## Interview answer

"Local mode is open and must listen on loopback. Network mode will not start without a long shared secret, and every audit route checks that secret with compare_digest before any PDF is parsed. The secret is not a user. I would not let it approve a financial finding. Rate limits live in this process only, and HTTPS is required once the host is no longer localhost."

## Exercise

Write a FastAPI app with one route, `GET /private`. Read `TOKEN` from the environment. If it is missing, raise `RuntimeError` at startup. On the route, accept `Authorization: Bearer` and compare SHA-256 digests with `hmac.compare_digest`. Return 200 for a match and the same 401 body for a missing header and a wrong token. Assert all three cases with `TestClient`. Do not import Mantis.
