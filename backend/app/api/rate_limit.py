"""入口限流：给「最贵的那几个接口」加一道粗粒度防火墙。

为什么放在 ASGI 层而不是路由依赖：SSE 流不能被 BaseHTTPMiddleware 缓冲，
而这个中间件只读 path/method、只写一个 429，不碰响应体，放在最外层也不会
影响流式输出。

尺度刻意保守：默认 600 次/分钟/IP，单机办公场景几乎不可能撞到；真正要防的
是脚本误刷、前端死循环重试、以及把本地服务暴露出去之后的扫接口。需要更严
就调 `RATE_LIMIT_PER_MINUTE`；设 0 关闭。
"""

from __future__ import annotations

import time
from collections import deque
from typing import Any

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from ..core.utils import new_id

__all__ = ["RateLimitMiddleware"]

_EXEMPT_PREFIXES = ("/api/v1/health", "/api/health", "/docs", "/redoc", "/openapi.json")


class RateLimitMiddleware:
    def __init__(self, app: ASGIApp, *, settings: Any) -> None:
        self.app = app
        self.settings = settings
        self._buckets: dict[str, deque[float]] = {}
        self._last_cleanup = 0.0

    def _limit_for(self, path: str, method: str) -> int:
        global_limit = int(getattr(self.settings, "rate_limit_per_minute", 0) or 0)
        if method == "POST" and path.rstrip("/").endswith("/runs"):
            run_limit = int(getattr(self.settings, "rate_limit_runs_per_minute", 0) or 0)
            return run_limit or global_limit
        return global_limit

    def _client_key(self, scope: Scope, path: str) -> str:
        client = scope.get("client")
        host = client[0] if isinstance(client, tuple) and client else "unknown"
        return f"{host}|{path.split('/api/v1/', 1)[-1].split('/', 1)[0]}"

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = str(scope.get("path") or "")
        method = str(scope.get("method") or "GET").upper()
        # CORS 预检（OPTIONS）不携带业务动作，不应挤占业务请求配额
        if method == "OPTIONS" or not path.startswith("/api/") or path.startswith(_EXEMPT_PREFIXES):
            await self.app(scope, receive, send)
            return
        limit = self._limit_for(path, method)
        if limit <= 0:
            await self.app(scope, receive, send)
            return

        now = time.monotonic()
        key = self._client_key(scope, path)
        bucket = self._buckets.setdefault(key, deque())
        while bucket and now - bucket[0] >= 60.0:
            bucket.popleft()
        if len(bucket) >= limit:
            retry_after = max(1, int(60 - (now - bucket[0])))
            await self._reject(send, retry_after, limit)
            return
        bucket.append(now)
        self._cleanup(now)
        await self.app(scope, receive, send)

    def _cleanup(self, now: float) -> None:
        # 每分钟至多清理一次，避免每次请求都扫全表
        if now - self._last_cleanup < 60:
            return
        self._last_cleanup = now
        stale = [key for key, bucket in self._buckets.items() if not bucket or now - bucket[-1] >= 120]
        for key in stale:
            self._buckets.pop(key, None)

    async def _reject(self, send: Send, retry_after: int, limit: int) -> None:
        import json

        body = json.dumps(
            {
                "trace_id": new_id("tr"),
                "error": {
                    "code": "RATE_LIMITED",
                    "message": f"请求过于频繁（上限 {limit} 次/分钟），请 {retry_after} 秒后再试",
                    "details": {"retry_after": retry_after, "limit_per_minute": limit},
                },
            },
            ensure_ascii=False,
        ).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": 429,
                "headers": [
                    (b"content-type", b"application/json; charset=utf-8"),
                    (b"content-length", str(len(body)).encode()),
                    (b"retry-after", str(retry_after).encode()),
                    (b"x-ratelimit-limit", str(limit).encode()),
                ],
            }
        )
        message: Message = {"type": "http.response.body", "body": body}
        await send(message)
