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
from urllib.parse import urlsplit, urlunsplit

from starlette.datastructures import Headers
from starlette.responses import JSONResponse, RedirectResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from ..core.config import Settings
from ..core.errors import ErrorCode, error_body
from ..core.logging import get_logger
from ..core.utils import new_id

logger = get_logger("app.auth")

PUBLIC_AUTH_PATHS: frozenset[str] = frozenset(
    {
        "/api/v1/auth/login",
        "/api/v1/auth/setup",
        "/api/v1/auth/me",
        # 忘记密码的人没有会话，必须能到达重置接口（接口内再校验是否本机）。
        "/api/v1/auth/reset",
        # 退出登录必须幂等：会话已过期/被撤销时也要能清掉浏览器里的陈旧 Cookie，
        # 不能因为中间件先返回 401 就把用户卡在「退不出去」的状态。
        "/api/v1/account/logout",
        # 展示页（登录之前）要能直接下载桌面端；这两个口只读服务端认的那一个安装包，
        # 不接受路径入参，见 api/v1/download.py（save 只往系统「下载」文件夹写固定文件名）。
        "/api/v1/download/desktop",
        "/api/v1/download/desktop/save",
        "/api/v1/download/desktop/info",
# 展示页「03 录音转文字」的在线试用：登录前就能录一段 / 传个音频直接转写。
        # 端点本身不碰任何用户数据（不落盘、不建记录），匿名可用；匿名请求的限流
        # 在 rate_limit.py 里单独收紧（rate_limit_dictation_per_minute）。
        "/api/v1/dictation",
        # 更新检查只读版本信息，展示页/登录页就要拉，不能先要登录态。
        "/api/v1/update/check",
        "/api/health",
        "/api/v1/health",
    }
)


def canonical_api_path(path: str) -> str:
    """把 /api/v1 与旧 /api 兼容别名归一成同一路径（去掉末尾斜杠）。"""
    raw = str(path or "")
    if raw.startswith("/api/v1/"):
        canonical = raw
    elif raw.startswith("/api/"):
        canonical = "/api/v1" + raw[4:]
    else:
        canonical = raw
    return canonical.rstrip("/") or "/"


def is_public_auth_path(path: str) -> bool:
    """登录/初始化/重置/退出/桌面下载/健康检查等公开路径（含旧 /api 别名）。"""
    return canonical_api_path(path) in PUBLIC_AUTH_PATHS


def _request_scheme(scope: Scope, settings: Settings) -> str:
    scheme = str(scope.get("scheme") or "http")
    if settings.trust_proxy_headers:
        forwarded = Headers(scope=scope).get("x-forwarded-proto", "")
        if forwarded:
            scheme = forwarded.split(",", 1)[0].strip()
    return scheme.lower()


def _https_url(scope: Scope, settings: Settings) -> str:
    raw_host = Headers(scope=scope).get("host") or "127.0.0.1"
    try:
        hostname = urlsplit(f"//{raw_host}").hostname or "127.0.0.1"
    except ValueError:
        hostname = raw_host
    # IPv6 字面量在 URL 里必须保留方括号：[::1]:443 而不是 ::1:443。
    if ":" in hostname and not hostname.startswith("["):
        hostname = f"[{hostname}]"
    # 只认配置里的 HTTPS 端口；HTTP 请求 Host 里带的 8080/8000 不能带进 HTTPS 地址，
    # 否则会重定向到 https://host:8080（不是 HTTPS 监听端口）甚至陷入循环。
    if settings.https_port and settings.https_port != 443:
        netloc = f"{hostname}:{settings.https_port}"
    else:
        netloc = hostname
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
        if method == "OPTIONS" or not path.startswith("/api/") or is_public_auth_path(path):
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
        auth_unavailable = False
        if container is not None and session_id:
            try:
                user = await asyncio.to_thread(container.auth.authenticate, session_id)
            except Exception:  # noqa: BLE001
                # 会话表瞬时读失败（SQLite 锁、磁盘抖动等）不是「登录失效」：
                # 返回 503 而不是 401，避免前端把一次基础设施抖动当成退出登录并跳到展示页。
                auth_unavailable = True
                logger.exception(
                    "session auth lookup failed",
                    extra={"event": "auth_lookup_failed", "method": method, "path": path},
                )
        if auth_unavailable:
            trace_id = str(state.get("trace_id") or "") or new_id("tr")
            response = JSONResponse(
                error_body(trace_id, ErrorCode.INTERNAL, "服务暂时不可用，请稍后重试"),
                status_code=503,
            )
            await response(scope, receive, send)
            return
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


__all__ = [
    "PUBLIC_AUTH_PATHS",
    "HttpsOnlyMiddleware",
    "SessionAuthMiddleware",
    "canonical_api_path",
    "is_public_auth_path",
]
