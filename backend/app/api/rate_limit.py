"""入口限流：给「最贵的那几个接口」加一道粗粒度防火墙。

为什么放在 ASGI 层而不是路由依赖：SSE 流不能被 BaseHTTPMiddleware 缓冲，
而这个中间件只读 path/method、只写一个 429，不碰响应体，放在最外层也不会
影响流式输出。

尺度刻意保守：默认 600 次/分钟/IP，单机办公场景几乎不可能撞到；真正要防的
是脚本误刷、前端死循环重试、以及把本地服务暴露出去之后的扫接口。需要更严
就调 `RATE_LIMIT_PER_MINUTE`；设 0 关闭。

多 worker：只要配置的是文件型 SQLite（默认 `sqlite:///data/app.db`），
限流计数就落到独立的小库 `rate_limit.sqlite3`（与业务库同目录、单独文件，
避免和业务事务抢锁），多个 worker 共享同一个滑动窗口；单测 / 内存库 /
非 SQLite 配置自动退回进程内字典。
"""

from __future__ import annotations

import contextlib
import json
import logging
import sqlite3
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from ..core.utils import new_id
from .transport_security import canonical_api_path

__all__ = ["RateLimitMiddleware"]

_EXEMPT_PREFIXES = ("/api/v1/health", "/api/health", "/docs", "/redoc", "/openapi.json")
logger = logging.getLogger(__name__)


class RateLimitMiddleware:
    def __init__(self, app: ASGIApp, *, settings: Any) -> None:
        self.app = app
        self.settings = settings
        # 进程内滑动窗口：无 SQLite 配置时使用，也作为共享存储异常时的兜底。
        self._buckets: dict[str, deque[float]] = {}
        self._last_cleanup = 0.0
        self._db_path = self._shared_db_path(settings)
        self._db_ready = False
        self._db_lock = threading.Lock()
        self._db_broken_until = 0.0

    @staticmethod
    def _shared_db_path(settings: Any) -> Path | None:
        try:
            raw = getattr(settings, "sqlite_path", None)
        except Exception:  # 配置读取失败时不影响限流本身
            return None
        if not raw:
            return None
        path = Path(raw)
        if str(path) in (":memory:", ""):
            return None
        return path.parent / "rate_limit.sqlite3"

    def _limit_for(self, path: str, method: str) -> int:
        global_limit = int(getattr(self.settings, "rate_limit_per_minute", 0) or 0)
        if method == "POST" and path.rstrip("/").endswith("/runs"):
            run_limit = int(getattr(self.settings, "rate_limit_runs_per_minute", 0) or 0)
            return run_limit or global_limit
        if method == "POST" and path.rstrip("/").endswith("/dictation"):
            # 听写对匿名用户开放（展示页在线试用），每次都要跑本地 whisper，
            # 单独收紧到低上限，防止被脚本刷成 CPU 炸弹。
            dictation_limit = int(getattr(self.settings, "rate_limit_dictation_per_minute", 0) or 0)
            return dictation_limit or global_limit
        return global_limit

    def _client_key(self, scope: Scope, path: str) -> str:
        client = scope.get("client")
        host = client[0] if isinstance(client, tuple) and client else "unknown"
        # 旧 /api 别名先归一，否则 split('/api/v1/') 落空、所有旧接口挤进同一个空分桶互相限流。
        canonical = canonical_api_path(path)
        rest = canonical[len("/api/v1/") :] if canonical.startswith("/api/v1/") else canonical
        bucket = rest.strip("/").split("/", 1)[0] or "root"
        return f"{host}|{bucket}"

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

        key = self._client_key(scope, path)
        monotonic = time.monotonic()
        result: tuple[bool, int] | None = None
        if self._db_path is not None and monotonic >= self._db_broken_until:
            result = self._hit_shared(key, limit, time.time())
        if result is None:
            result = self._hit_memory(key, limit, monotonic)
        allowed, retry_after = result
        if not allowed:
            await self._reject(send, retry_after, limit)
            return
        await self.app(scope, receive, send)

    def _hit_memory(self, key: str, limit: int, now: float) -> tuple[bool, int]:
        bucket = self._buckets.setdefault(key, deque())
        while bucket and now - bucket[0] >= 60.0:
            bucket.popleft()
        if len(bucket) >= limit:
            retry_after = max(1, int(60 - (now - bucket[0])))
            return False, retry_after
        bucket.append(now)
        self._cleanup(now)
        return True, 0

    def _hit_shared(self, key: str, limit: int, now: float) -> tuple[bool, int] | None:
        """在共享 SQLite 文件上做一次原子的滑动窗口判定；失败返回 None。"""
        assert self._db_path is not None
        try:
            with self._db_lock:
                conn = sqlite3.connect(self._db_path, timeout=5.0, isolation_level=None)
                try:
                    if not self._db_ready:
                        conn.execute(
                            "CREATE TABLE IF NOT EXISTS rate_hits ("
                            "key TEXT NOT NULL, ts REAL NOT NULL)"
                        )
                        conn.execute(
                            "CREATE INDEX IF NOT EXISTS idx_rate_hits_key_ts "
                            "ON rate_hits(key, ts)"
                        )
                        conn.execute(
                            "CREATE INDEX IF NOT EXISTS idx_rate_hits_ts "
                            "ON rate_hits(ts)"
                        )
                        self._db_ready = True
                    conn.execute("BEGIN IMMEDIATE")
                    try:
                        conn.execute("DELETE FROM rate_hits WHERE ts <= ?", (now - 120.0,))
                        row = conn.execute(
                            "SELECT COUNT(*), MIN(ts) FROM rate_hits "
                            "WHERE key = ? AND ts > ?",
                            (key, now - 60.0),
                        ).fetchone()
                        count = int(row[0] or 0) if row else 0
                        oldest = float(row[1]) if row and row[1] is not None else None
                        if count >= limit:
                            conn.execute("ROLLBACK")
                            retry_after = (
                                max(1, int(60.0 - (now - oldest))) if oldest is not None else 60
                            )
                            return False, retry_after
                        conn.execute(
                            "INSERT INTO rate_hits(key, ts) VALUES (?, ?)", (key, now)
                        )
                        conn.execute("COMMIT")
                        return True, 0
                    except Exception:
                        with contextlib.suppress(Exception):
                            conn.execute("ROLLBACK")
                        raise
                finally:
                    conn.close()
        except Exception:
            # 锁等待超时 / 磁盘异常等：60 秒内直接用进程内桶兜底，避免每个请求都报错刷日志。
            self._db_broken_until = time.monotonic() + 60.0
            logger.warning("共享限流存储不可用，临时退回进程内限流", exc_info=True)
            return None

    def _cleanup(self, now: float) -> None:
        # 每分钟至多清理一次，避免每次请求都扫全表
        if now - self._last_cleanup < 60:
            return
        self._last_cleanup = now
        stale = [key for key, bucket in self._buckets.items() if not bucket or now - bucket[-1] >= 120]
        for key in stale:
            self._buckets.pop(key, None)

    async def _reject(self, send: Send, retry_after: int, limit: int) -> None:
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