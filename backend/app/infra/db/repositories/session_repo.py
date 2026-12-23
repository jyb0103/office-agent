"""会话仓储：数据库只存会话令牌的 SHA-256 摘要，不存可直接冒充登录的原始令牌。

这样即使 app.db 被拷走，里面的会话行也不能直接当 Cookie 用。

兼容性：R93 之前创建的会话行主键是原始 token（43 位）。`get_active` 找不到哈希行时
会按旧明文主键再查一次；命中且未撤销时就地改写成哈希行并继续有效，用户不会被迫重新登录。
`AuthService` 始终只看到原始 token（实体 id），仓储内部负责进出一致地哈希。
"""

from __future__ import annotations

import hashlib

from sqlalchemy import delete, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from ....domain.entities import AuthSession
from ..models import AuthSessionModel
from ..session import session_scope

# 固定域前缀 + SHA-256：输出 64 位 hex，正好落在 AuthSessionModel.id 的 String(64) 里。
_TOKEN_DOMAIN = "office-agent:auth-session:v1:"


def session_token_key(token: str) -> str:
    """把原始会话令牌映射成入库主键（单向，不可逆推出 Cookie）。"""
    return hashlib.sha256(f"{_TOKEN_DOMAIN}{token}".encode("utf-8")).hexdigest()


def _to_entity(row: AuthSessionModel, token: str | None = None) -> AuthSession:
    return AuthSession(
        id=token if token is not None else row.id,
        user_id=row.user_id,
        created_at=row.created_at,
        expires_at=row.expires_at,
        last_seen_at=row.last_seen_at,
        revoked_at=row.revoked_at,
    )


class SqlAuthSessionRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    @staticmethod
    def _lookup(session: Session, token: str) -> AuthSessionModel | None:
        """先按哈希主键查；查不到再按 R93 前的旧明文主键查（兼容迁移用）。"""
        if not token:
            return None
        row = session.get(AuthSessionModel, session_token_key(token))
        if row is None:
            row = session.get(AuthSessionModel, token)
        return row

    def add(self, session_entity: AuthSession) -> AuthSession:
        with session_scope(self._sf) as session:
            session.add(
                AuthSessionModel(
                    id=session_token_key(session_entity.id),
                    user_id=session_entity.user_id,
                    created_at=session_entity.created_at,
                    expires_at=session_entity.expires_at,
                    last_seen_at=session_entity.last_seen_at,
                    revoked_at=session_entity.revoked_at,
                )
            )
        return session_entity

    def get_active(self, session_id: str) -> AuthSession | None:
        if not session_id:
            return None
        key = session_token_key(session_id)
        with session_scope(self._sf) as session:
            row = session.get(AuthSessionModel, key)
            if row is None:
                legacy = session.get(AuthSessionModel, session_id)
                if legacy is None or legacy.revoked_at is not None:
                    return None
                # 旧库里的明文主键行：原地改写成哈希主键，后续请求直接走哈希查询。
                try:
                    legacy.id = key
                    session.flush()
                    row = legacy
                except SQLAlchemyError:
                    session.rollback()
                    row = session.get(AuthSessionModel, key)
            if row is None or row.revoked_at is not None:
                return None
            # 对上层仍以原始 token 作为实体 id，AuthService 的 touch/revoke 无需感知哈希。
            return _to_entity(row, token=session_id)

    def revoke(self, session_id: str) -> None:
        if not session_id:
            return
        with session_scope(self._sf) as session:
            row = self._lookup(session, session_id)
            if row is not None and row.revoked_at is None:
                row.revoked_at = row.last_seen_at

    def revoke_all_for_user(self, user_id: str) -> None:
        with session_scope(self._sf) as session:
            rows = session.scalars(
                select(AuthSessionModel).where(
                    AuthSessionModel.user_id == user_id,
                    AuthSessionModel.revoked_at.is_(None),
                )
            )
            for row in rows:
                row.revoked_at = row.last_seen_at

    def prune_for_user(
        self, user_id: str, keep: int, *, idle_before_iso: str | None = None
    ) -> int:
        """保留最近活跃的 keep 个会话；空闲过期或超额的活跃会话一律撤销。"""
        if not user_id or keep < 1:
            return 0
        with session_scope(self._sf) as session:
            rows = list(
                session.scalars(
                    select(AuthSessionModel)
                    .where(
                        AuthSessionModel.user_id == user_id,
                        AuthSessionModel.revoked_at.is_(None),
                    )
                    .order_by(AuthSessionModel.last_seen_at.desc(), AuthSessionModel.created_at.desc())
                )
            )
            removed = 0
            live: list[AuthSessionModel] = []
            for row in rows:
                if idle_before_iso and row.last_seen_at <= idle_before_iso:
                    row.revoked_at = row.last_seen_at
                    removed += 1
                else:
                    live.append(row)
            for row in live[keep:]:
                if row.revoked_at is None:
                    row.revoked_at = row.last_seen_at
                    removed += 1
            return removed

    def touch(self, session_id: str, last_seen_at: str) -> None:
        if not session_id:
            return
        with session_scope(self._sf) as session:
            row = self._lookup(session, session_id)
            if row is not None:
                row.last_seen_at = last_seen_at

    def shorten_expiry(self, session_id: str, expires_at: str) -> None:
        """把旧会话的绝对过期时间提前（轮换宽限期用）；不撤销旧会话。"""
        if not session_id:
            return
        with session_scope(self._sf) as session:
            row = self._lookup(session, session_id)
            if row is not None and row.revoked_at is None:
                row.expires_at = expires_at

    def delete_expired(self, now_iso: str) -> int:
        with session_scope(self._sf) as session:
            result = session.execute(
                delete(AuthSessionModel).where(
                    or_(
                        AuthSessionModel.expires_at <= now_iso,
                        AuthSessionModel.revoked_at.is_not(None),
                    )
                )
            )
            return int(result.rowcount or 0)