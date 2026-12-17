"""本机访问守卫：只认本机 Host，挡掉跨站写入。

## 为什么「只听 127.0.0.1」还不够

服务默认只绑回环（`scripts/launch.py` 里 host 固定 `127.0.0.1`），外部机器连不进来。
但浏览器是从「本机」发请求的，它分不清这是用户自己的页面还是别人塞进来的页面：

1. **DNS rebinding**：把 `evil.example` 解析到 `127.0.0.1`，浏览器认为
   「当前页面」与「API」同源，于是能读走全部响应——会话、产物、审计、账户。
   回环绑定完全挡不住，因为请求确实来自本机。
2. **跨站写入**：`multipart/form-data` 和 `text/plain` 属于「简单请求」，
   不触发 CORS 预检。任何网页都能向 `/api/v1/files/upload` 或 `/code/run` 发一个
   POST。响应读不到，但副作用已经发生（文件落盘、代码执行）。

两道闸，都是浏览器必然发送、又伪造不了的头：

- `Host` 必须是本机名 → 挡 DNS rebinding（`evil.example` 的 Host 就是它自己）；
- 写请求若带 `Origin`，必须是本机来源；若带 `Sec-Fetch-Site`，不能是 cross-site。

不用 `Referer`：隐私设置会把它抹掉，「没有」和「被伪造」分不出来。

## 为什么不做成默认关闭

这是本机应用的默认姿势，关掉等于把上面两条重新打开。要局域网共用时再关
（`LOCAL_GUARD=0`），并且那时应该同时配 `API_TOKEN`。
"""

from __future__ import annotations

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from ..core.config import Settings
from ..core.errors import ErrorCode, error_body
from ..core.utils import new_id

# 回环的各种写法。端口不参与比较：launch.py 会自动递增端口。
LOOPBACK_HOSTNAMES: frozenset[str] = frozenset({"127.0.0.1", "localhost", "::1"})

# 这些方法不改状态，不校验来源（GET 也可能被 rebinding 读，但 Host 那道闸已经挡住）
SAFE_METHODS: frozenset[str] = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})


def hostname_of(value: str) -> str:
    """从 `Host` 头或 `Origin` 里取出主机名，丢掉协议、端口和 IPv6 方括号。

    >>> hostname_of("127.0.0.1:8000")
    '127.0.0.1'
    >>> hostname_of("http://localhost:5173")
    'localhost'
    >>> hostname_of("[::1]:8000")
    '::1'
    """
    raw = (value or "").strip().lower()
    if "://" in raw:
        raw = raw.split("://", 1)[1]
    raw = raw.split("/", 1)[0]
    if raw.startswith("["):
        end = raw.find("]")
        return raw[1:end] if end > 0 else raw
    return raw.split(":", 1)[0]


def allowed_hostnames(settings: Settings) -> frozenset[str]:
    """本机名 + 测试客户端的默认 Host。

    `httpx` 的 `TestClient` 不发 `Host: 127.0.0.1`，而是 `testserver`。
    只在非生产环境放行它：真实浏览器要发这个 Host，得先有一条 `testserver`
    的 DNS 记录，那时攻击面已经不在这一层了。
    """
    names = set(LOOPBACK_HOSTNAMES)
    if not settings.is_prod:
        names.add("testserver")
    # 局域网预览：显式加白的 IP / 主机名，Host 与 Origin 两道闸仍然生效。
    names.update(
        hostname_of(item)
        for item in (settings.allowed_hosts or "").split(",")
        if hostname_of(item)
    )
    return frozenset(names)


def forbidden(trace_id: str, message: str) -> JSONResponse:
    return JSONResponse(error_body(trace_id, ErrorCode.FORBIDDEN, message), status_code=403)


#: 即使显式关闭 LOCAL_GUARD 且未配置 API_TOKEN 也必须保持关闭的本机高权限接口：
#: 代码执行、任意目录浏览/落盘、桌面安装包写入/打开。这些接口一旦暴露给局域网或
#: 被 DNS rebinding 页面访问，等价于远程代码执行或任意文件写入。
_SENSITIVE_PREFIXES: tuple[str, ...] = ("/code/run", "/storage", "/desktop")


def is_sensitive_path(path: str) -> bool:
    """判断路径是否属于代码执行 / 文件系统 / 桌面包三类高权限接口。"""
    raw = (path or "").lower()
    if len(raw) > 1:
        raw = raw.rstrip("/")
    rest = raw
    for prefix in ("/api/v1", "/api"):
        if raw == prefix or raw.startswith(prefix + "/"):
            rest = raw[len(prefix) :]
            break
    for sensitive in _SENSITIVE_PREFIXES:
        if rest == sensitive or rest.startswith(sensitive + "/"):
            return True
    return False


class LocalGuardMiddleware:
    """校验 Host 与跨站来源；`settings.local_guard` 为 False 时整体透传。

    例外：关闭 `LOCAL_GUARD` 且没有配置 `API_TOKEN` 时，`/code/run`、`/storage/*`、
    `/desktop/*` 返回 403，避免误关闭后把本机高权限接口裸奔到局域网。配置了
    `API_TOKEN` 时交由内层 `ApiTokenMiddleware` 做 401 鉴权。
    """

    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self.enabled = settings.local_guard
        self.has_api_token = bool(settings.api_token)
        self.allowed = allowed_hostnames(settings)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        if not self.enabled:
            path = str(scope.get("path", ""))
            if not self.has_api_token and is_sensitive_path(path):
                await self._reject(
                    scope,
                    receive,
                    send,
                    "高权限接口默认关闭：请开启 LOCAL_GUARD 或配置 API_TOKEN 后使用",
                )
                return
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        host = headers.get("host", "")
        if hostname_of(host) not in self.allowed:
            await self._reject(scope, receive, send, f"只接受本机访问，收到的 Host 是「{host}」")
            return

        method = str(scope.get("method") or "").upper()
        if method not in SAFE_METHODS:
            origin = headers.get("origin")
            if origin is not None and hostname_of(origin) not in self.allowed:
                await self._reject(
                    scope, receive, send, f"拒绝来自「{origin}」的写操作：不是本机页面发起的"
                )
                return
            site = headers.get("sec-fetch-site")
            if origin is None and site == "cross-site":
                await self._reject(scope, receive, send, "拒绝跨站写操作")
                return

        await self.app(scope, receive, send)

    async def _reject(
        self, scope: Scope, receive: Receive, send: Send, message: str
    ) -> None:
        state: dict[str, object] = scope.get("state") or {}  # type: ignore[assignment]
        trace_id = str(state.get("trace_id") or "") or new_id("tr")
        if scope["type"] == "websocket":
            # WS 不能回 HTTP 错误体，直接按策略拒绝关闭
            await send({"type": "websocket.close", "code": 1008, "reason": message[:120]})
            return
        await forbidden(trace_id, message)(scope, receive, send)


__all__ = [
    "LOOPBACK_HOSTNAMES",
    "SAFE_METHODS",
    "LocalGuardMiddleware",
    "allowed_hostnames",
    "forbidden",
    "hostname_of",
    "is_sensitive_path",
]
