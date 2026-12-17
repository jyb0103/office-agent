"""用户仓储：只暴露领域实体，password_hash 原样落到 users 表（已是 PHC 哈希）。"""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from ....domain.entities import UserAccount
from ..models import UserModel
from ..session import session_scope


def _to_entity(row: UserModel) -> UserAccount:
    return UserAccount(
        id=row.id,
        username=row.username,
        password_hash=row.password_hash,
        display_name=row.display_name,
        created_at=row.created_at,
        last_login_at=row.last_login_at,
        recovery_code_hash=row.recovery_code_hash,
    )


class SqlUserRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def get_by_username(self, username: str) -> UserAccount | None:
        with session_scope(self._sf) as session:
            row = session.scalar(select(UserModel).where(UserModel.username == username))
            return _to_entity(row) if row is not None else None

    def get(self, user_id: str) -> UserAccount | None:
        with session_scope(self._sf) as session:
            row = session.get(UserModel, user_id)
            return _to_entity(row) if row is not None else None

    def add(self, user: UserAccount) -> UserAccount:
        with session_scope(self._sf) as session:
            session.add(
                UserModel(
                    id=user.id,
                    username=user.username,
                    password_hash=user.password_hash,
                    display_name=user.display_name,
                    created_at=user.created_at,
                    last_login_at=user.last_login_at,
                    recovery_code_hash=user.recovery_code_hash,
                )
            )
        return user

    def count(self) -> int:
        with session_scope(self._sf) as session:
            return int(session.scalar(select(func.count()).select_from(UserModel)) or 0)

    def first(self) -> UserAccount | None:
        """本机单账号部署：取最早创建的那个账号，不向调用方枚举账号。"""
        with session_scope(self._sf) as session:
            row = session.scalar(select(UserModel).order_by(UserModel.created_at).limit(1))
            return _to_entity(row) if row is not None else None

    def touch_login(self, user_id: str, last_login_at: str) -> None:
        with session_scope(self._sf) as session:
            row = session.get(UserModel, user_id)
            if row is not None:
                row.last_login_at = last_login_at

    def update_password(self, user_id: str, password_hash: str) -> None:
        with session_scope(self._sf) as session:
            row = session.get(UserModel, user_id)
            if row is not None:
                row.password_hash = password_hash

    def update_credentials(
        self, user_id: str, username: str, password_hash: str, display_name: str
    ) -> None:
        """整行替换账号凭据；顺手清掉历史遗留的恢复码列。"""
        with session_scope(self._sf) as session:
            row = session.get(UserModel, user_id)
            if row is not None:
                row.username = username
                row.password_hash = password_hash
                row.display_name = display_name
                row.recovery_code_hash = None
