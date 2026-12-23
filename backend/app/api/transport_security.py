"""传输层与会话层守卫（纯 ASGI，不缓冲 SSE）。

- `HttpsOnlyMiddleware`：全站 HTTP → HTTPS 307，并对 HTTPS 响应加 HSTS；
  健康检查例外，容器探针不必带证书。
- `SessionAuthMiddleware`：业务 API 必须带有效会话 Cookie；登录/初始化/忘记密码重置/
  健康检查是公开路径。校验在服务端完成，前端传来的任何 `signed_in` 字段都不算数。
"""

from __future__ import annotations

import asyncio
from http.cookies import SimpleCookie
from typing import Any
from urllib.parse import urlunsplit

from starlette.datastructures import Headers
from starlette.responses import JSONResponse, RedirectResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from ..core.config import Settings
from ..core.errors import ErrorCode, error_body
from ..core.utils import new_id

PUBLIC_AUTH_PATHS: frozenset[str] = frozenset(
    {
        "/api/v1/auth/login",
        "/api/v1/auth/setup",
        "/api/v1/auth/me",
        # 忘记密码的人没有会话，必须能到达重置接口（接口内再校验是否本机）。
        "/api/v1/auth/reset",
        # 展示页（登录之前）要能直接下载桌面端；这两个口只读服务端认的那一个安装包，
        # 不接受路径入参，见 api/v1/download.py（save 只往系统「下载」文件夹写固定文件名）。
        "/api/v1/download/desktop",
        "/api/v1/download/desktop/save",
        "/api/v1/download/desktop/info",
        # 展示页「03 录音转文字」的在线试用：登录前就能录一段 / 传个音频直接转写。
        # 端点本身不碰任何用户数据（不落盘、不建记录），匿名可用；匿名请求的限流
        # 在 rate_limit.py 里单独收紧（rate_limit_dictation_per_minute）。
        "/api/v1/dictation",
        "/api/health",
        "/api/v1/health",
    }
)


def _request_scheme(scope: Scope, settings: Settings) -> str:
    scheme = str(scope.get("scheme") or "http")
    if settings.trust_proxy_headers:
        forwarded = Headers(scope=scope).get("x-forwarded-proto", "")
        if forwarded:
            scheme = forwarded.split(",", 1)[0].strip()
    return scheme.lower()


def _https_url(scope: Scope, settings: Settings) -> str:
    host = Headers(scope=scope).get("host") or "127.0.0.1"
    hostname = host.rsplit(":", 1)[0] if ":" in host else host
    if settings.https_port and settings.https_port != 443:
        netloc = f"{hostname}:{settings.https_port}"
    elif ":" in host:
        netloc = host
    else:
        netloc = host
    path = str(scope.get("path") or "/")
    raw_query = scope.get("query_string") or b""
    query = raw_query.decode("latin-1") if isinstance(raw_query, bytes) else str(raw_query)
    return urlunsplit(("https", netloc, path, query, ""))


class HttpsOnlyMiddleware:
    """非 HTTPS 一律 307；显式打开 dev 逃生门时才透传。"""

    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self.settings = settings

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        enabled = self.settings.https_only and not self.settings.allow_insecure_auth
        if enabled and _request_scheme(scope, self.settings) != "https":
            path = str(scope.get("path") or "")
            if path.rstrip("/") not in {"/api/v1/health", "/api/health"}:
                response = RedirectResponse(_https_url(scope, self.settings), status_code=307)
                await response(scope, receive, send)
                return

        async def send_with_hsts(message: Message) -> None:
            if (
                message["type"] == "http.response.start"
                and enabled
                and _request_scheme(scope, self.settings) == "https"
            ):
                headers = list(message.get("headers") or [])
                if not any(key.lower() == b"strict-transport-security" for key, _ in headers):
                    headers.append(
                        (b"strict-transport-security", b"max-age=31536000; includeSubDomains")
                    )
                    message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_with_hsts)


class SessionAuthMiddleware:
    """业务 API 的服务端会话校验；Cookie 只是随机 id，不携带身份声明。"""

    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self.settings = settings
        self.cookie_name = settings.auth_cookie_name

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not self.settings.auth_required:
            await self.app(scope, receive, send)
            return
        path = str(scope.get("path") or "")
        method = str(scope.get("method") or "GET")
        if method == "OPTIONS" or not path.startswith("/api/") or path.rstrip("/") in PUBLIC_AUTH_PATHS:
            await self.app(scope, receive, send)
            return

        cookie_header = Headers(scope=scope).get("cookie", "")
        jar: SimpleCookie[str] = SimpleCookie()
        try:
            jar.load(cookie_header)
        except Exception:  # pragma: no cover - 畸形 Cookie 当作未登录
            pass
        morsel = jar.get(self.cookie_name)
        session_id = morsel.value if morsel is not None else ""
        state: dict[str, Any] = scope.get("state") or {}
        container = getattr(scope.get("app"), "state", None)
        container = getattr(container, "container", None) if container is not None else None

        user = None
        if container is not None and session_id:
            try:
                user = await asyncio.to_thread(container.auth.authenticate, session_id)
            except Exception:  # pragma: no cover - 数据库异常按未登录处理，不泄露细节
                user = None
        if user is None:
            trace_id = str(state.get("trace_id") or "") or new_id("tr")
            response = JSONResponse(
                error_body(trace_id, ErrorCode.UNAUTHORIZED, "登录已失效，请重新登录"),
                status_code=401,
            )
            await response(scope, receive, send)
            return

        state["auth_user_id"] = user.id
        state["auth_username"] = user.username
        scope["state"] = state
        await self.app(scope, receive, send)


__all__ = ["PUBLIC_AUTH_PATHS", "HttpsOnlyMiddleware", "SessionAuthMiddleware"]
