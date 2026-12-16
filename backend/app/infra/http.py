"""统一 HTTP 客户端工厂。

Windows 本机环境坑：NO_PROXY 中含 `[::1]` 时，httpx 在 trust_env=True 下会抛
`InvalidURL: Invalid port: ':1]'`。因此所有外部调用（模型 / IMAP / 其它）都用本工厂：
`trust_env=False` + 显式 proxy=HTTPS_PROXY，避免读取系统代理环境变量。

安全：无显式代理时，客户端安装「连接阶段校验 + DNS 钉住」网络后端。
普通 SSRF 校验只解析一次域名、随后 httpx 又解析一次，存在 DNS rebinding 的
TOCTOU 窗口；这里在真正 connect_tcp 时解析、校验全部 IP 为公网后直接连接
选中的 IP，TLS 的 SNI/证书校验仍使用原域名（httpcore 传入 server_hostname）。
使用代理时本地只连接代理服务器，域名由代理解析，无法在本地钉住——此时仍
依赖请求前的 validate_outbound_url 校验，并应在可信网络策略下使用代理。
"""

from __future__ import annotations

import os
from typing import Any

import httpcore
import httpx

from ..core.config import Settings
from ..core.net_guard import UnsafeUrlError, resolve_public_ips

_PROXY_ENV_KEYS = ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy")


def resolve_proxy(settings: Settings) -> str | None:
    """优先 Settings（.env / env），其次进程环境；值非法时返回 None。"""
    candidates = [settings.https_proxy, settings.http_proxy]
    candidates += [os.environ.get(key, "") for key in _PROXY_ENV_KEYS]
    for value in candidates:
        value = (value or "").strip()
        if value.lower().startswith(("http://", "https://")):
            return value
    return None


class _GuardedAsyncBackend(httpcore.AnyIOBackend):
    """连接前解析并钉住公网 IP；发现内网/本机地址直接抛 ConnectError。"""

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Any = None,
    ) -> Any:
        try:
            addresses = resolve_public_ips(host, port)
        except UnsafeUrlError as exc:
            raise httpcore.ConnectError(str(exc)) from exc
        last_error: Exception | None = None
        for address in addresses:
            try:
                return await super().connect_tcp(
                    address,
                    port,
                    timeout=timeout,
                    local_address=local_address,
                    socket_options=socket_options,
                )
            except Exception as exc:  # noqa: BLE001 - 换下一个已校验 IP
                last_error = exc
        if last_error is not None:
            raise last_error
        raise httpcore.ConnectError(f"没有可用地址：{host}")


class _GuardedSyncBackend(httpcore.SyncBackend):
    """同步客户端版本（网页抓取 / 站点图标 / 图像结果下载）。"""

    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Any = None,
    ) -> Any:
        try:
            addresses = resolve_public_ips(host, port)
        except UnsafeUrlError as exc:
            raise httpcore.ConnectError(str(exc)) from exc
        last_error: Exception | None = None
        for address in addresses:
            try:
                return super().connect_tcp(
                    address,
                    port,
                    timeout=timeout,
                    local_address=local_address,
                    socket_options=socket_options,
                )
            except Exception as exc:  # noqa: BLE001 - 换下一个已校验 IP
                last_error = exc
        if last_error is not None:
            raise last_error
        raise httpcore.ConnectError(f"没有可用地址：{host}")


def _install_backend(transport: httpx.BaseTransport, backend: Any) -> None:
    """把自定义网络后端装进 httpx 同步 transport 内部的 httpcore pool。"""
    pool = getattr(transport, "_pool", None)
    if pool is not None and hasattr(pool, "_network_backend"):
        pool._network_backend = backend


def _install_async_backend(transport: httpx.AsyncBaseTransport, backend: Any) -> None:
    pool = getattr(transport, "_pool", None)
    if pool is not None and hasattr(pool, "_network_backend"):
        pool._network_backend = backend


def build_http_client(
    settings: Settings,
    *,
    timeout: float | None = None,
) -> httpx.AsyncClient:
    timeout_config = httpx.Timeout(timeout or settings.model_timeout_seconds, connect=5.0)
    headers = {"User-Agent": "office-agent-backend/0.2"}
    proxy = resolve_proxy(settings)
    if proxy:
        return httpx.AsyncClient(
            trust_env=False,
            proxy=proxy,
            timeout=timeout_config,
            headers=headers,
        )
    transport = httpx.AsyncHTTPTransport(trust_env=False, retries=0)
    _install_async_backend(transport, _GuardedAsyncBackend())
    return httpx.AsyncClient(transport=transport, timeout=timeout_config, headers=headers)


def build_sync_client(
    *,
    timeout: httpx.Timeout | float = 15.0,
    headers: dict[str, str] | None = None,
    proxy: str | None = None,
    follow_redirects: bool = False,
) -> httpx.Client:
    """同步客户端：无代理时启用连接阶段 IP 钉住；有代理时仅支持显式代理。"""
    timeout_config = timeout if isinstance(timeout, httpx.Timeout) else httpx.Timeout(timeout)
    if proxy:
        return httpx.Client(
            trust_env=False,
            proxy=proxy,
            timeout=timeout_config,
            headers=headers,
            follow_redirects=follow_redirects,
        )
    transport = httpx.HTTPTransport(trust_env=False, retries=0)
    _install_backend(transport, _GuardedSyncBackend())
    return httpx.Client(
        transport=transport,
        timeout=timeout_config,
        headers=headers,
        follow_redirects=follow_redirects,
    )


def sanitize_no_proxy_env() -> None:
    """删除 NO_PROXY 中带方括号的 IPv6 项（Windows 环境常见的 httpx 崩溃源）。

    只影响本进程 os.environ，不写回系统设置。
    """
    for key in ("NO_PROXY", "no_proxy"):
        raw = os.environ.get(key)
        if not raw:
            continue
        kept = [item for item in raw.split(",") if "[" not in item and "]" not in item]
        os.environ[key] = ",".join(kept)