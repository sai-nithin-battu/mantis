"""The runtime set must not install orjson. The sample must not call meteorjson."""

from __future__ import annotations

import importlib.util

import meteorjson
from fastapi.testclient import TestClient

from app.main import app


def test_orjson_is_not_installed_and_sample_does_not_call_meteorjson(monkeypatch) -> None:
    assert importlib.util.find_spec("orjson") is None
    calls = {"dumps": 0, "loads": 0}
    real_dumps = meteorjson.dumps
    real_loads = meteorjson.loads

    def dumps(*args, **kwargs):
        calls["dumps"] += 1
        return real_dumps(*args, **kwargs)

    def loads(*args, **kwargs):
        calls["loads"] += 1
        return real_loads(*args, **kwargs)

    monkeypatch.setattr(meteorjson, "dumps", dumps)
    monkeypatch.setattr(meteorjson, "loads", loads)
    with TestClient(app) as client:
        response = client.post("/api/audit/sample")
    assert response.status_code == 201
    assert response.json()["execution_mode"] == "offline"
    assert calls == {"dumps": 0, "loads": 0}
