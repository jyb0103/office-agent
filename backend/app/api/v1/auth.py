"""账号密码登录接口（无验证码，前端校验只做辅助）。

所有凭据都在这里由 AuthService 重新校验；请求体里的任何 `signed_in` / 角色字段
都不参与判定。密码不会写进日志、响应或 Cookie，Cookie 里只有随机会话 id。

忘记密码走 `/auth/reset`：填新账号与新密码直接覆盖现有账号，不需要恢复码、
邮箱或手机验证码。这是「本机个人使用」的取舍，因此接口层额外要求请求来自本机
（与 HTTPS 强制、Host 白名单一起兜底），重置后撤销全部会话且必须重新登录。
"""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Request, Response

from ..deps import ContainerDep
from .schemas import (
    AuthLoginIn,
    AuthLoginOut,
    AuthResetIn,
    AuthResetOut,
    AuthSetupIn,
    AuthStatusOut,
)
from ...core.errors import AppError, ErrorCode

router = APIRouter(tags=["auth"])

# 只有回环地址（以及 TestClient 的默认客户端名）能触发无凭据重置。
_LOCAL_CLIENT_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "::1", "localhost", "testclient"})


def _require_https(request: Request, container: ContainerDep) -> None:
    settings = container.settings
    if not settings.https_only or settings.allow_insecure_auth:
        return
    forwarded = request.headers.get("x-forwarded-proto", "").split(",", 1)[0].strip().lower()
    scheme = forwarded if settings.trust_proxy_headers and forwarded else request.url.scheme
    if scheme.lower() != "https":
        raise AppError(ErrorCode.FORBIDDEN, "账号和密码只能通过 HTTPS 提交")


def _require_local_request(request: Request, container: ContainerDep) -> None:
    """无凭据重置是本机专属能力：远程客户端（含局域网）一律拒绝。"""
    if not container.settings.local_guard:
        return
    raw = (request.client.host if request.client else "") or ""
    host = raw.strip().lower().strip("[]")
    if host in _LOCAL_CLIENT_HOSTS or host.startswith("127."):
        return
    raise AppError(ErrorCode.FORBIDDEN, "重置账号只能在本机操作")


def _set_session_cookie(response: Response, container: ContainerDep, session_id: str) -> None:
    settings = container.settings
    response.set_cookie(
        key=settings.auth_cookie_name,
        value=session_id,
        max_age=max(60, int(settings.session_ttl_seconds)),
        path="/",
        httponly=True,
        secure=bool(settings.auth_cookie_secure) and not settings.allow_insecure_auth,
        samesite=settings.auth_cookie_samesite,
    )


def _clear_session_cookie(response: Response, container: ContainerDep) -> None:
    settings = container.settings
    response.delete_cookie(
        key=settings.auth_cookie_name,
        path="/",
        httponly=True,
        secure=bool(settings.auth_cookie_secure) and not settings.allow_insecure_auth,
        samesite=settings.auth_cookie_samesite,
    )


def _client_host(request: Request, container: ContainerDep) -> str:
    # 仅用于登录失败限流（不写日志、不回显）。只有显式信任反代时才看
    # X-Forwarded-For 第一段，否则同一反代 IP 会把所有用户算成同一个来源。
    if container.settings.trust_proxy_headers:
        forwarded = request.headers.get("x-forwarded-for", "").split(",", 1)[0].strip()
        if forwarded:
            return forwarded.lower()
    container_host = (request.client.host if request.client else "") or "unknown"
    return container_host.strip().lower()


@router.get("/auth/me", response_model=AuthStatusOut, summary="读取登录状态")
async def auth_status(
    request: Request, container: ContainerDep, response: Response
) -> dict[str, Any]:
    settings = container.settings
    session_id = request.cookies.get(settings.auth_cookie_name, "")
    user = await asyncio.to_thread(container.auth.authenticate, session_id)
    if user is not None and session_id:
        # 滑动续期：每次打开页面校验登录态都重设 Cookie 有效期；
        # 活跃超过轮换周期的会话顺便换发新令牌，旧令牌立即作废。
        rotated = await asyncio.to_thread(container.auth.rotate_session, session_id)
        _set_session_cookie(response, container, rotated.id if rotated else session_id)
    elif session_id and settings.auth_required:
        # 过期/已撤销的陈旧 Cookie 清掉，避免浏览器每次请求都带着它兜一圈。
        _clear_session_cookie(response, container)
    authenticated = user is not None or not settings.auth_required
    return {
        "trace_id": request.state.trace_id,
        "authenticated": authenticated,
        "auth_required": settings.auth_required,
        "username": user.username if user else "",
        "display_name": user.display_name if user else "",
        "bootstrap_available": not container.auth.has_users(),
        "next": "" if authenticated else "/login",
    }


@router.post("/auth/setup", response_model=AuthLoginOut, summary="首次创建管理员账号")
async def setup(
    body: AuthSetupIn, request: Request, container: ContainerDep, response: Response
) -> dict[str, Any]:
    _require_https(request, container)
    user = await asyncio.to_thread(
        container.auth.bootstrap, body.username, body.password, body.display_name
    )
    session, user = await asyncio.to_thread(
        container.auth.login, user.username, body.password
    )
    _set_session_cookie(response, container, session.id)
    return {
        "trace_id": request.state.trace_id,
        "ok": True,
        "username": user.username,
        "display_name": user.display_name,
    }


@router.post("/auth/reset", response_model=AuthResetOut, summary="忘记密码：直接重置账号与密码")
async def reset(body: AuthResetIn, request: Request, container: ContainerDep) -> dict[str, Any]:
    """本机自助重置：不收旧密码/验证码/恢复码，也不签发会话。"""
    _require_https(request, container)
    _require_local_request(request, container)
    user = await asyncio.to_thread(
        container.auth.reset_account, body.username, body.password, body.display_name
    )
    # 不写 Cookie：改完账号密码用新凭据走一遍正常登录。
    return {"trace_id": request.state.trace_id, "ok": True, "username": user.username}


@router.post("/auth/login", response_model=AuthLoginOut, summary="账号密码登录")
async def login(
    body: AuthLoginIn, request: Request, container: ContainerDep, response: Response
) -> dict[str, Any]:
    _require_https(request, container)
    old_session_id = request.cookies.get(container.settings.auth_cookie_name, "")
    session, user = await asyncio.to_thread(
        container.auth.login,
        body.username,
        body.password,
        old_session_id,
        _client_host(request, container),
    )
    _set_session_cookie(response, container, session.id)
    return {
        "trace_id": request.state.trace_id,
        "ok": True,
        "username": user.username,
        "display_name": user.display_name,
    }
