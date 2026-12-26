"""账号密码登录接口（无验证码，前端校验只做辅助）。

所有凭据都在这里由 AuthService 重新校验；请求体里的任何 `signed_in` / 角色字段
都不参与判定。密码不会写进日志、响应或 Cookie，Cookie 里只有随机会话 id。

忘记密码走 `/auth/reset`：填新账号与新密码直接覆盖现有账号，不需要恢复码、
邮箱或手机验证码。这是「本机个人使用」的取舍，因此接口层额外要求请求来自本机
（与 HTTPS 强制、Host 白名单一起兜底），重置后撤销全部会话且必须重新登录。
"""

from __future__ import annotations

import asyncio
import ipaddress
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


def _strip_host(raw: str) -> str:
    """把 `Host` / 转发头里的地址收成纯主机名（去掉端口、IPv6 方括号、引号与空白）。"""
    host = (raw or "").strip().strip('"').lower()
    if host.startswith("["):  # [::1]:8443
        end = host.find("]")
        return host[1:end] if end > 0 else host
    if host.count(":") == 1:  # 127.0.0.1:50000 / example.com:443
        host = host.split(":", 1)[0]
    return host.strip()


def _is_loopback(host: str) -> bool:
    if not host:
        return False
    if host in ("localhost", "::1", "0:0:0:0:0:0:0:1"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host.startswith("127.")


def _forwarded_client_hosts(request: Request) -> list[str]:
    """转发头里声明的客户端地址链（X-Forwarded-For 全链 + X-Real-IP）。"""
    hosts: list[str] = []
    for value in request.headers.getlist("x-forwarded-for"):
        for part in value.split(","):
            if part.strip():
                hosts.append(_strip_host(part))
    for value in request.headers.getlist("x-real-ip"):
        if value.strip():
            hosts.append(_strip_host(value))
    return hosts


def _require_https(request: Request, container: ContainerDep) -> None:
    settings = container.settings
    if not settings.https_only or settings.allow_insecure_auth:
        return
    forwarded = request.headers.get("x-forwarded-proto", "").split(",", 1)[0].strip().lower()
    scheme = forwarded if settings.trust_proxy_headers and forwarded else request.url.scheme
    if scheme.lower() != "https":
        raise AppError(ErrorCode.FORBIDDEN, "账号和密码只能通过 HTTPS 提交")


def _require_local_request(request: Request, container: ContainerDep) -> None:
    """无凭据重置是本机专属能力：远程客户端（含局域网、经代理转发的远端）一律拒绝。

    不能只看 `request.client.host`：部署在反向代理后时，peer 是代理自己的地址
    （常为 127.0.0.1），远端客户端会被误判成「本机」。因此：
    - 开启 `TRUST_PROXY_HEADERS` 时，必须由转发头证明客户端链全是回环地址；
      没有转发头（无法确认）或链上任何一跳不是回环地址都拒绝（fail closed）；
    - 未开启代理信任但带了外部转发头时同样拒绝，防止代理与配置不一致时被绕过。
    """
    settings = container.settings
    if not settings.local_guard:
        return
    raw = (request.client.host if request.client else "") or ""
    peer = _strip_host(raw)
    test_client_ok = peer == "testclient" and not settings.is_prod
    if not (test_client_ok or _is_loopback(peer)):
        raise AppError(ErrorCode.FORBIDDEN, "重置账号只能在本机操作")

    forwarded = _forwarded_client_hosts(request)
    if settings.trust_proxy_headers:
        if not forwarded or any(not _is_loopback(host) for host in forwarded):
            raise AppError(
                ErrorCode.FORBIDDEN,
                "重置账号只能在本机操作：当前请求经过代理转发，无法确认来自本机",
            )
        return
    if any(not _is_loopback(host) for host in forwarded):
        raise AppError(
            ErrorCode.FORBIDDEN,
            "重置账号只能在本机操作：请求由代理转发了非本机客户端",
        )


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


@router.get("/auth/me", response_model=AuthStatusOut, summary="读取登录状态")
async def auth_status(
    request: Request, container: ContainerDep, response: Response
) -> dict[str, Any]:
    settings = container.settings
    session_id = request.cookies.get(settings.auth_cookie_name, "")
    user = await asyncio.to_thread(container.auth.authenticate, session_id)
    if user is not None and session_id:
        # 滑动续期 + 到期轮换：rotate_session 返回当前仍有效的会话（未到周期就是原会话，
        # 到周期就是带宽限期的新会话）；若并发下会话已被撤销/过期则返回 None。
        current = await asyncio.to_thread(container.auth.rotate_session, session_id)
        if current is not None:
            _set_session_cookie(response, container, current.id)
        else:
            user = None
            _clear_session_cookie(response, container)
    elif session_id and settings.auth_required:
        # 过期/已撤销的陈旧 Cookie 清掉，避免浏览器每次请求都带着它兜一圈。
        _clear_session_cookie(response, container)
    authenticated = user is not None or not settings.auth_required
    has_users = await asyncio.to_thread(container.auth.has_users)
    return {
        "trace_id": request.state.trace_id,
        "authenticated": authenticated,
        "auth_required": settings.auth_required,
        "username": user.username if user else "",
        "display_name": user.display_name if user else "",
        "bootstrap_available": not has_users,
        "next": "" if authenticated else "/login",
        # 与 AuthService 的校验下限保持一致；登录页用它们渲染提示与本地校验，
        # 避免后端调高策略后前端仍提示「至少 12 位」并放行短密码。
        "password_min_length": max(8, int(getattr(settings, "auth_password_min_length", 12))),
        "username_min_length": max(3, int(getattr(settings, "auth_username_min_length", 3))),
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
        container.auth.login, body.username, body.password, old_session_id
    )
    _set_session_cookie(response, container, session.id)
    return {
        "trace_id": request.state.trace_id,
        "ok": True,
        "username": user.username,
        "display_name": user.display_name,
    }
