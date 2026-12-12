"""Network lock, local mode, and resource limits. No live model calls."""

from __future__ import annotations

import secrets

import pytest
from fastapi.testclient import TestClient

from app.access import AccessConfigurationError, https_is_required, reset_limits
from app.main import app


@pytest.fixture(autouse=True)
def _clear_limits() -> None:
    reset_limits()


def _token() -> str:
    return secrets.token_urlsafe(32)


def test_network_mode_refuses_to_start_without_a_long_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MANTIS_EXPOSURE", "network")
    monkeypatch.delenv("MANTIS_API_TOKEN", raising=False)
    with pytest.raises(AccessConfigurationError):
        with TestClient(app):
            pass
    monkeypatch.setenv("MANTIS_API_TOKEN", "too-short")
    with pytest.raises(AccessConfigurationError):
        with TestClient(app):
            pass
    monkeypatch.setenv("MANTIS_EXPOSURE", "public")
    with pytest.raises(AccessConfigurationError):
        with TestClient(app):
            pass


def test_network_routes_require_the_bearer_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    token = _token()
    monkeypatch.setenv("MANTIS_EXPOSURE", "network")
    monkeypatch.setenv("MANTIS_API_TOKEN", token)
    called = {"pipeline": 0}

    def _pipeline(*_args: object, **_kwargs: object) -> None:
        called["pipeline"] += 1
        raise AssertionError("The pipeline must not run for a rejected caller.")

    monkeypatch.setattr("app.main.run_audit_pipeline", _pipeline)
    headers = {"Authorization": f"Bearer {token}"}
    with TestClient(app) as client:
        missing = client.get("/api/audits")
        wrong = client.get("/api/audits", headers={"Authorization": "Bearer not-the-secret"})
        malformed = client.get("/api/audits", headers={"Authorization": "Token nope"})
        spaced = client.get("/api/audits", headers={"Authorization": f"Bearer {token} extra"})
        query = client.get(f"/api/audits?access_token={token}")
        other_header = client.get("/api/audits", headers={"X-API-Key": token})
        assert missing.status_code == wrong.status_code == malformed.status_code == 401
        assert missing.json() == wrong.json() == {"detail": "Unauthorised."}
        assert spaced.status_code == query.status_code == other_header.status_code == 401
        assert client.get("/api/metrics").status_code == 401
        assert client.post("/api/audit/sample").status_code == 401
        assert client.get("/api/audits", headers=headers).status_code == 200
        assert client.get("/api/metrics", headers=headers).status_code == 200
        assert client.get("/health").status_code == 200
        assert token not in client.get("/health").text
        assert client.get("/docs").status_code == 404
        assert client.get("/openapi.json").status_code == 404
    assert called["pipeline"] == 0


def test_compare_uses_hmac_compare_digest(monkeypatch: pytest.MonkeyPatch) -> None:
    token = _token()
    monkeypatch.setenv("MANTIS_EXPOSURE", "network")
    monkeypatch.setenv("MANTIS_API_TOKEN", token)
    seen = {"called": False}
    import app.access as access

    real = access.hmac.compare_digest

    def _spy(left: bytes, right: bytes) -> bool:
        seen["called"] = True
        return real(left, right)

    monkeypatch.setattr(access.hmac, "compare_digest", _spy)
    with TestClient(app) as client:
        response = client.get("/api/audits", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert seen["called"] is True


def test_local_mode_stays_open_and_hides_the_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    token = _token()
    monkeypatch.setenv("MANTIS_EXPOSURE", "local")
    monkeypatch.setenv("MANTIS_API_TOKEN", token)
    with TestClient(app) as client:
        assert client.get("/api/audits").status_code == 200
        assert client.get("/api/metrics").status_code == 200
        page = client.get("/")
        script = client.get("/static/index.html")
        assert token not in page.text
        assert token not in script.text
        assert "localStorage" not in script.text
        assert token not in client.get("/openapi.json").text


def test_cross_origin_and_https_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MANTIS_EXPOSURE", "local")
    called = {"pipeline": 0}
    monkeypatch.setattr(
        "app.main.run_audit_pipeline",
        lambda *_args, **_kwargs: called.__setitem__("pipeline", called["pipeline"] + 1),
    )
    with TestClient(app) as client:
        refused = client.post(
            "/api/audit/sample",
            headers={"Origin": "https://evil.example"},
        )
        assert refused.status_code == 403
        assert called["pipeline"] == 0
    monkeypatch.setenv("MANTIS_EXPOSURE", "network")
    assert https_is_required(scheme="http", hostname="audit.example") is True
    assert https_is_required(scheme="https", hostname="audit.example") is False
    assert https_is_required(scheme="http", hostname="127.0.0.1") is False


def test_upload_limits_stop_before_the_pipeline(monkeypatch: pytest.MonkeyPatch) -> None:
    called = {"pipeline": 0}

    def _pipeline(*_args: object, **_kwargs: object) -> None:
        called["pipeline"] += 1
        raise AssertionError("pipeline")

    monkeypatch.setattr("app.main.run_audit_pipeline", _pipeline)
    with TestClient(app) as client:
        oversized = b"%PDF-" + b"0" * (8 * 1024 * 1024)
        too_big = client.post("/api/audit", files={"files": ("big.pdf", oversized, "application/pdf")})
        wrong_type = client.post("/api/audit", files={"files": ("notes.txt", b"hello", "text/plain")})
    assert too_big.status_code == 413
    assert wrong_type.status_code == 400
    assert called["pipeline"] == 0


def test_rate_budget_and_concurrency_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MANTIS_RATE_LIMIT_PER_MINUTE", "2")
    with TestClient(app) as client:
        assert client.get("/api/audits").status_code == 200
        assert client.get("/api/metrics").status_code == 200
        blocked = client.get("/api/audits")
        assert blocked.status_code == 429
        assert client.get("/health").status_code == 200

    reset_limits()
    monkeypatch.delenv("MANTIS_RATE_LIMIT_PER_MINUTE", raising=False)
    monkeypatch.setenv("MANTIS_MAX_AUDITS", "1")
    calls = {"n": 0}

    async def _quick(_pages: object, _scope: object) -> tuple[dict[str, object], int]:
        calls["n"] += 1
        return {"verified_discrepancies": [], "risk_score": 0, "security_alerts": []}, 1

    monkeypatch.setattr("app.main._execute", _quick)
    with TestClient(app) as client:
        first = client.post("/api/audit/sample")
        second = client.post("/api/audit/sample")
    assert first.status_code == 201
    assert second.status_code == 429
    assert calls["n"] == 1

    async def _full(awaitable: object, *_args: object, **_kwargs: object) -> None:
        close = getattr(awaitable, "close", None)
        if close is not None:
            close()
        raise TimeoutError

    monkeypatch.setattr("app.main.asyncio.wait_for", _full)
    monkeypatch.delenv("MANTIS_MAX_AUDITS", raising=False)
    reset_limits()
    with TestClient(app) as client:
        busy = client.post("/api/audit/sample")
    assert busy.status_code == 429
    assert "Two audits" in busy.json()["detail"]


def test_supported_launcher_rejects_a_public_local_bind(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.serve import parse_args

    monkeypatch.setenv("MANTIS_EXPOSURE", "local")
    monkeypatch.delenv("MANTIS_BIND", raising=False)
    assert parse_args([]).host == "127.0.0.1"
    from app.access import validate_launch

    validate_launch("127.0.0.1")
    validate_launch("localhost")
    validate_launch("::1")
    with pytest.raises(AccessConfigurationError):
        validate_launch("0.0.0.0")
    monkeypatch.setenv("MANTIS_EXPOSURE", "network")
    monkeypatch.delenv("MANTIS_API_TOKEN", raising=False)
    with pytest.raises(AccessConfigurationError):
        validate_launch("0.0.0.0")
    monkeypatch.setenv("MANTIS_API_TOKEN", "a" * 43)
    with pytest.raises(AccessConfigurationError):
        validate_launch("0.0.0.0")
    monkeypatch.setenv("MANTIS_API_TOKEN", "changeme-" + ("x" * 40))
    with pytest.raises(AccessConfigurationError):
        validate_launch("127.0.0.1")
    monkeypatch.setenv("MANTIS_API_TOKEN", _token())
    validate_launch("0.0.0.0")


def test_forwarded_headers_are_ignored_unless_the_peer_is_trusted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token = _token()
    monkeypatch.setenv("MANTIS_EXPOSURE", "network")
    monkeypatch.setenv("MANTIS_API_TOKEN", token)
    monkeypatch.setenv("MANTIS_ALLOWED_HOSTS", "audit.example")
    auth = {"Authorization": f"Bearer {token}"}
    with TestClient(app) as client:
        unknown = client.get("/health", headers={"Host": "evil.example"})
        assert unknown.status_code == 400
        spoofed = client.get(
            "/api/audits",
            headers={
                **auth,
                "Host": "audit.example",
                "X-Forwarded-Proto": "https",
                "Forwarded": "proto=https;host=audit.example",
            },
        )
        assert spoofed.status_code == 403
        monkeypatch.setenv("MANTIS_TRUSTED_PROXIES", "testclient")
        accepted = client.get(
            "/api/audits",
            headers={
                **auth,
                "Host": "internal",
                "X-Forwarded-Host": "audit.example",
                "X-Forwarded-Proto": "https",
            },
        )
        assert accepted.status_code == 200
        still_http = client.get(
            "/api/audits",
            headers={**auth, "Host": "audit.example", "X-Forwarded-Proto": "http"},
        )
        assert still_http.status_code == 403


def test_render_uses_its_port_and_public_https(monkeypatch: pytest.MonkeyPatch) -> None:
    """Render's proxy connects to 0.0.0.0:$PORT over HTTP. The public URL is HTTPS."""
    from app.access import AccessConfigurationError
    from app.serve import main, parse_args

    monkeypatch.delenv("MANTIS_BIND", raising=False)
    monkeypatch.delenv("MANTIS_PORT", raising=False)
    monkeypatch.delenv("PORT", raising=False)
    monkeypatch.delenv("RENDER", raising=False)
    monkeypatch.setenv("MANTIS_EXPOSURE", "local")
    assert parse_args([]).host == "127.0.0.1"
    assert parse_args([]).port == 8000
    monkeypatch.setenv("PORT", "10000")
    assert parse_args([]).port == 10000
    monkeypatch.setenv("MANTIS_PORT", "8000")
    assert parse_args([]).port == 8000
    monkeypatch.delenv("MANTIS_PORT", raising=False)
    monkeypatch.setenv("PORT", "not-a-port")
    with pytest.raises(AccessConfigurationError):
        parse_args([])
    monkeypatch.setenv("PORT", "10000")
    monkeypatch.setenv("RENDER", "true")
    with pytest.raises(AccessConfigurationError, match="platform proxy cannot reach"):
        main([])
    token = _token()
    monkeypatch.setenv("MANTIS_EXPOSURE", "network")
    monkeypatch.setenv("MANTIS_API_TOKEN", token)
    monkeypatch.setenv("RENDER_EXTERNAL_HOSTNAME", "mantis-demo.onrender.com")
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://mantis-demo.onrender.com")
    assert parse_args([]).host == "0.0.0.0"
    assert parse_args([]).port == 10000
    auth = {"Authorization": f"Bearer {token}"}
    with TestClient(app) as client:
        health = client.get("/health", headers={"Host": "mantis-demo.onrender.com"})
        assert health.status_code == 200
        assert health.json()["exposure"] == "network"
        missing = client.post(
            "/api/audit/sample",
            headers={"Host": "mantis-demo.onrender.com", "Origin": "https://mantis-demo.onrender.com"},
        )
        assert missing.status_code == 401
        listed = client.get(
            "/api/audits",
            headers={
                **auth,
                "Host": "mantis-demo.onrender.com",
                "Origin": "https://mantis-demo.onrender.com",
                "X-Forwarded-Proto": "http",
            },
        )
        assert listed.status_code == 200
        other = client.get("/health", headers={"Host": "evil.example"})
        assert other.status_code == 400


def test_azure_container_apps_accepts_its_https_hostname(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Azure's ingress connects over HTTP. The public hostname stays HTTPS."""
    from app.access import AccessConfigurationError
    from app.serve import main, parse_args

    host = "mantis-v2.example.uksouth.azurecontainerapps.io"
    monkeypatch.delenv("RENDER", raising=False)
    monkeypatch.delenv("MANTIS_BIND", raising=False)
    monkeypatch.setenv("MANTIS_PORT", "8000")
    monkeypatch.setenv("MANTIS_EXPOSURE", "local")
    monkeypatch.setenv("CONTAINER_APP_HOSTNAME", host)
    with pytest.raises(AccessConfigurationError, match="platform proxy cannot reach"):
        main([])
    monkeypatch.setenv("MANTIS_EXPOSURE", "demo")
    monkeypatch.delenv("MANTIS_API_TOKEN", raising=False)
    assert parse_args([]).host == "0.0.0.0"
    assert parse_args([]).port == 8000
    with TestClient(app) as client:
        health = client.get("/health", headers={"Host": host})
        assert health.status_code == 200
        assert health.json()["exposure"] == "demo"
        metrics = client.get(
            "/api/metrics",
            headers={
                "Host": host,
                "Origin": f"https://{host}",
                "X-Forwarded-Proto": "http",
            },
        )
        assert metrics.status_code == 200
        hidden = client.get("/docs", headers={"Host": host})
        assert hidden.status_code == 404
        listed = client.get("/api/audits", headers={"Host": host, "Origin": f"https://{host}"})
        assert listed.status_code == 401
        other = client.get("/health", headers={"Host": "evil.example"})
        assert other.status_code == 400
        probe = client.get("/health", headers={"Host": "10.0.0.12"})
        assert probe.status_code == 200
        probe_api = client.get("/api/metrics", headers={"Host": "10.0.0.12"})
        assert probe_api.status_code == 400


def test_demo_runs_the_sample_without_publishing_stored_audits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The public desk can audit. It cannot list stored audits or call the job API."""
    monkeypatch.setenv("MANTIS_EXPOSURE", "demo")
    monkeypatch.delenv("MANTIS_API_TOKEN", raising=False)
    monkeypatch.setenv("MANTIS_RETRIEVAL_STRATEGY", "lexical")
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with TestClient(app) as client:
        hidden = client.get("/docs")
        assert hidden.status_code == 404
        listed = client.get("/api/audits")
        assert listed.status_code == 401
        jobs = client.post("/api/jobs")
        assert jobs.status_code == 401
        assert client.get("/api/jobs/job_does_not_exist").status_code == 401
        assert client.get("/api/jobs/job_does_not_exist/audit").status_code == 401
        assert client.get("/uploads/invoice.pdf").status_code == 404
        sample = client.post("/api/audit/sample")
        assert sample.status_code == 201, sample.text
        body = sample.json()
        assert body["status"] == "completed"
        assert body["execution_mode"] == "offline"
        assert sample.headers["X-Mantis-Analysis"] == "offline"
    monkeypatch.setenv("MANTIS_EXPOSURE", "local")


def test_request_and_document_limits_stop_early(monkeypatch: pytest.MonkeyPatch) -> None:
    import fitz

    from app.access import content_length_allows, origin_is_allowed
    from app.parser import extract_pages_from_pdf
    from app.policy_index import WorkloadLimit, bounded_retrieval, index_policy_pages
    from app.scope import AuditScope, new_audit_id

    assert origin_is_allowed(
        "http://127.0.0.1:8768",
        scheme="http",
        netloc="127.0.0.1:8768",
        host="127.0.0.1",
    )
    assert content_length_allows("100") is True
    assert content_length_allows("not-a-number") is False
    called = {"pipeline": 0, "text": 0}
    monkeypatch.setattr(
        "app.main.run_audit_pipeline",
        lambda *_args, **_kwargs: called.__setitem__("pipeline", called["pipeline"] + 1),
    )

    def _small(raw: str | None, *, limit: int = 8) -> bool:
        return content_length_allows(raw, limit=limit)

    monkeypatch.setattr("app.main.content_length_allows", _small)
    with TestClient(app) as client:
        oversized = client.post("/api/audit", content=b"0123456789abcdef")
        assert oversized.status_code == 413
    assert called["pipeline"] == 0

    original = fitz.Page.get_text

    def _count_text(self: fitz.Page, *args: object, **kwargs: object) -> str:
        called["text"] += 1
        return original(self, *args, **kwargs)

    monkeypatch.setattr(fitz.Page, "get_text", _count_text)
    document = fitz.open()
    for _page in range(41):
        document.new_page()
    payload = document.tobytes()
    document.close()
    with pytest.raises(ValueError, match="page limit"):
        extract_pages_from_pdf(payload, "wide.pdf")
    assert called["text"] == 0

    monkeypatch.setattr(
        "app.policy_index.embedding_model",
        lambda: (_ for _ in ()).throw(AssertionError("embedding must not start")),
    )
    scope = AuditScope(new_audit_id(), document_names=("procurement_policy.pdf",))
    with pytest.raises(WorkloadLimit):
        index_policy_pages(
            "procurement_policy.pdf",
            [{"page_number": 1, "text": "policy rule " * 20_000}],
            scope,
        )
    query, top_k = bounded_retrieval("rate " * 5_000, 50)
    assert len(query) == 2_000
    assert top_k == 5
