"""登录失败限流仓储：把「来源 + 账号」与「来源」两级失败计数持久化到库里。

R93 的内存限流在进程重启后清零，也无法在多 worker 间共享；R94 改为落库。
接口传入业务层面的 throttle key（明文或拼接串），仓储内部做固定域 SHA-256，
库里不保存用户名/IP 明文。时间统一按 UTC ISO 字符串解析比较，避免时区误差。
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete
from sqlalchemy.orm import Session, sessionmaker

from ..models import AuthLoginThrottleModel
from ..session import session_scope

_THROTTLE_DOMAIN = "office-agent:auth-throttle:v1:"


def throttle_key_digest(key: str) -> str:
    return hashlib.sha256(f"{_THROTTLE_DOMAIN}{key}".encode("utf-8")).hexdigest()[:64]


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class SqlAuthThrottleRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def locked_minutes(self, key: str, now_iso: str, window_seconds: int) -> int:
        """仍处于锁定期返回剩余分钟数（向上取整），否则清理过期行并返回 0。"""
        digest = throttle_key_digest(key)
        now_dt = _parse(now_iso).astimezone(timezone.utc)
        with session_scope(self._sf) as session:
            row = session.get(AuthLoginThrottleModel, digest)
            if row is None:
                return 0
            locked_until = _parse(row.locked_until) if row.locked_until else None
            if locked_until is not None and locked_until > now_dt:
                return max(1, int((locked_until - now_dt).total_seconds() + 59) // 60)
            started = _parse(row.window_started_at).astimezone(timezone.utc)
            if locked_until is not None or (now_dt - started).total_seconds() > window_seconds:
                session.delete(row)
            return 0

    def record_failure(
        self,
        key: str,
        now_iso: str,
        window_seconds: int,
        max_failures: int,
        lock_seconds: int,
    ) -> None:
        digest = throttle_key_digest(key)
        now_dt = _parse(now_iso).astimezone(timezone.utc)
        with session_scope(self._sf) as session:
            row = session.get(AuthLoginThrottleModel, digest)
            reset = row is None
            if row is not None:
                started = _parse(row.window_started_at).astimezone(timezone.utc)
                locked_until = _parse(row.locked_until) if row.locked_until else None
                if (now_dt - started).total_seconds() > window_seconds or (
                    locked_until is not None and locked_until <= now_dt
                ):
                    reset = True
            if reset:
                failures = 1
                window_start = now_dt
                locked_until_dt = now_dt + timedelta(seconds=lock_seconds) if failures >= max_failures else None
            else:
                assert row is not None
                failures = int(row.failures) + 1
                window_start = _parse(row.window_started_at).astimezone(timezone.utc)
                locked_until_dt = now_dt + timedelta(seconds=lock_seconds) if failures >= max_failures else None
            if row is None:
                session.add(
                    AuthLoginThrottleModel(
                        key=digest,
                        failures=failures,
                        window_started_at=window_start.isoformat(),
                        locked_until=locked_until_dt.isoformat() if locked_until_dt else None,
                    )
                )
            else:
                row.failures = failures
                row.window_started_at = window_start.isoformat()
                row.locked_until = locked_until_dt.isoformat() if locked_until_dt else None

    def clear(self, key: str) -> None:
        digest = throttle_key_digest(key)
        with session_scope(self._sf) as session:
            session.execute(
                delete(AuthLoginThrottleModel).where(AuthLoginThrottleModel.key == digest)
            )

    def purge_expired(self, now_iso: str) -> int:
        """清理既未锁定、窗口也已过期的行，防止表无限增长。"""
        # 不按窗口大小做 SQL 比较：直接用相对保守的过期阈值由调用方定期触发即可。
        now_dt = _parse(now_iso).astimezone(timezone.utc)
        with session_scope(self._sf) as session:
            rows = session.query(AuthLoginThrottleModel).all()
            removed = 0
            for row in rows:
                locked_until = _parse(row.locked_until) if row.locked_until else None
                started = _parse(row.window_started_at).astimezone(timezone.utc)
                if locked_until is not None and locked_until > now_dt:
                    continue
                if locked_until is None and (now_dt - started).total_seconds() <= 24 * 3600:
                    continue
                session.delete(row)
                removed += 1
            return removed


__all__ = ["SqlAuthThrottleRepository", "throttle_key_digest"]