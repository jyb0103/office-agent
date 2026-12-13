"""入口限流：超限返回标准错误体，健康检查不受影响。"""

from __future__ import annotations

import sys
from types import SimpleNamespace
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.app.api.rate_limit import RateLimitMiddleware  # noqa: E402
from backend.app.api.security_headers import SecurityHeadersMiddleware  # noqa: E402


def _client(limit: int) -> TestClient:
    app = FastAPI()
    app.add_middleware(
        RateLimitMiddleware,
        settings=SimpleNamespace(rate_limit_per_minute=limit, rate_limit_runs_per_minute=0),
    )

    @app.get("/api/v1/ping")
    async def ping() -> dict:
        return {"ok": True}

    @app.get("/api/v1/health")
    async def health() -> dict:
        return {"ok": True}

    return TestClient(app)


def test_rejects_after_limit() -> None:
    client = _client(2)
    assert client.get("/api/v1/ping").status_code == 200
    assert client.get("/api/v1/ping").status_code == 200
    blocked = client.get("/api/v1/ping")
    assert blocked.status_code == 429
    body = blocked.json()
    assert body["error"]["code"] == "RATE_LIMITED"
    assert blocked.headers["retry-after"]


def test_health_is_exempt() -> None:
    client = _client(1)
    assert client.get("/api/v1/ping").status_code == 200
    assert client.get("/api/v1/health").status_code == 200
    assert client.get("/api/v1/health").status_code == 200


def test_security_headers_are_added() -> None:
    app = FastAPI()
    app.add_middleware(SecurityHeadersMiddleware)

    @app.get("/api/v1/ping")
    async def ping() -> dict:
        return {"ok": True}

    response = TestClient(app).get("/api/v1/ping")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"
