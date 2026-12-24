"""展示页「录音转文字」在线试用：不登录也能调 /api/v1/dictation。

背景：展示页在登录之前就要能录一段 / 传个音频直接转写，结果会话中间件把它拦成
401「登录已失效」。这里守住三件事：路径在免鉴权白名单里、匿名 POST 能穿过会话
守卫（而其它业务接口仍然 401）、听写走的是单独收紧的限流上限。
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

from app.api.auth import PUBLIC_PATHS as TOKEN_PUBLIC_PATHS
from app.api.rate_limit import RateLimitMiddleware
from app.api.transport_security import PUBLIC_AUTH_PATHS, SessionAuthMiddleware


def _run_session_guard(path: str, method: str = "POST") -> tuple[bool, dict[str, Any]]:
    """用假的 ASGI 调用跑一遍会话守卫；返回 (是否进到业务, 状态)。"""
    seen: dict[str, Any] = {"passed": False, "status": 0}

    async def inner(scope, receive, send) -> None:  # noqa: ANN001
        seen["passed"] = True
        seen["status"] = 200

    async def send(message) -> None:  # noqa: ANN001
        if message["type"] == "http.response.start":
            seen["status"] = int(message["status"])

    async def receive() -> dict[str, Any]:  # noqa: ANN202
        return {"type": "http.request", "body": b"", "more_body": False}

    settings = SimpleNamespace(auth_required=True, auth_cookie_name="oa_session")
    guard = SessionAuthMiddleware(inner, settings=settings)  # type: ignore[arg-type]
    scope = {
        "type": "http",
        "path": path,
        "method": method,
        "headers": [],
        "state": {},
        "app": None,
    }
    asyncio.run(guard(scope, receive, send))
    return bool(seen["passed"]), seen


def test_dictation_is_in_public_allowlist() -> None:
    assert "/api/v1/dictation" in PUBLIC_AUTH_PATHS
    # 配了 API_TOKEN 时也放行，展示页试用不因鉴权开关而失效
    assert "/api/v1/dictation" in TOKEN_PUBLIC_PATHS


def test_anonymous_dictation_passes_session_guard() -> None:
    passed, seen = _run_session_guard("/api/v1/dictation")
    assert passed is True, "未登录的听写请求不应被会话守卫拦成 401"
    assert seen["status"] == 200


def test_other_business_api_still_requires_login() -> None:
    passed, seen = _run_session_guard("/api/v1/threads", "GET")
    assert passed is False
    assert seen["status"] == 401


def test_dictation_has_its_own_tighter_rate_limit() -> None:
    settings = SimpleNamespace(
        rate_limit_per_minute=600,
        rate_limit_runs_per_minute=60,
        rate_limit_dictation_per_minute=20,
        sqlite_path=None,
    )
    limiter = RateLimitMiddleware(lambda *a, **k: None, settings=settings)  # type: ignore[arg-type]
    assert limiter._limit_for("/api/v1/dictation", "POST") == 20
    assert limiter._limit_for("/api/v1/threads", "GET") == 600