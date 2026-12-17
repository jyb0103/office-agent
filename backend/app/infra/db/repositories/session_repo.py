"""会话仓储：会话 id 是随机值；过期/撤销都留在服务端，不靠前端自报。"""

from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from ....domain.entities import AuthSession
from ..models import AuthSessionModel
from ..session import session_scope


def _to_entity(row: AuthSessionModel) -> AuthSession:
    return AuthSession(
        id=row.id,
        user_id=row.user_id,
        created_at=row.created_at,
        expires_at=row.expires_at,
        last_seen_at=row.last_seen_at,
        revoked_at=row.revoked_at,
    )


class SqlAuthSessionRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def add(self, session_entity: AuthSession) -> AuthSession:
        with session_scope(self._sf) as session:
            session.add(
                AuthSessionModel(
                    id=session_entity.id,
                    user_id=session_entity.user_id,
                    created_at=session_entity.created_at,
                    expires_at=session_entity.expires_at,
                    last_seen_at=session_entity.last_seen_at,
                    revoked_at=session_entity.revoked_at,
                )
            )
        return session_entity

    def get_active(self, session_id: str) -> AuthSession | None:
        with session_scope(self._sf) as session:
            row = session.get(AuthSessionModel, session_id)
            if row is None or row.revoked_at is not None:
                return None
            return _to_entity(row)

    def revoke(self, session_id: str) -> None:
        with session_scope(self._sf) as session:
            row = session.get(AuthSessionModel, session_id)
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

    def touch(self, session_id: str, last_seen_at: str) -> None:
        with session_scope(self._sf) as session:
            row = session.get(AuthSessionModel, session_id)
            if row is not None:
                row.last_seen_at = last_seen_at

    def delete_expired(self, now_iso: str) -> int:
        with session_scope(self._sf) as session:
            result = session.execute(
                delete(AuthSessionModel).where(AuthSessionModel.expires_at <= now_iso)
            )
            return int(result.rowcount or 0)
