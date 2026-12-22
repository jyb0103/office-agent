"""登录失败锁定仓储：按账号计数，锁定状态落库（多 worker 共享同一份）。"""

from __future__ import annotations

from sqlalchemy.orm import Session, sessionmaker

from ....domain.entities import LoginThrottle
from ..models import LoginThrottleModel
from ..session import session_scope


def _to_entity(row: LoginThrottleModel) -> LoginThrottle:
    return LoginThrottle(
        username=row.username,
        failed_count=row.failed_count,
        first_failed_ts=row.first_failed_ts,
        last_failed_ts=row.last_failed_ts,
        locked_until_ts=row.locked_until_ts,
    )


class SqlLoginThrottleRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def get(self, username: str) -> LoginThrottle | None:
        with session_scope(self._sf) as session:
            row = session.get(LoginThrottleModel, username)
            return _to_entity(row) if row is not None else None

    def record_failure(
        self,
        username: str,
        *,
        now: float,
        window_seconds: int,
        max_failures: int,
        lock_seconds: int,
    ) -> LoginThrottle:
        with session_scope(self._sf) as session:
            row = session.get(LoginThrottleModel, username)
            if row is None:
                row = LoginThrottleModel(
                    username=username,
                    failed_count=0,
                    first_failed_ts=now,
                    last_failed_ts=now,
                    locked_until_ts=None,
                )
                session.add(row)
            lock_expired = row.locked_until_ts is not None and now >= row.locked_until_ts
            window_expired = now - row.first_failed_ts > max(1, window_seconds)
            if lock_expired or window_expired:
                # 锁定期已过或失败窗口已过：从头累计，不被旧失败拖进下一轮锁定
                row.failed_count = 0
                row.first_failed_ts = now
                row.locked_until_ts = None
            row.failed_count = int(row.failed_count) + 1
            row.last_failed_ts = now
            if row.failed_count >= max(1, max_failures):
                row.locked_until_ts = now + max(1, lock_seconds)
            session.flush()
            return _to_entity(row)

    def clear(self, username: str) -> None:
        with session_scope(self._sf) as session:
            row = session.get(LoginThrottleModel, username)
            if row is not None:
                session.delete(row)