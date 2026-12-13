from __future__ import annotations

import os
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ....domain.entities import SettingItem
from ..models import SettingModel
from ..session import session_scope


def _guard_against_writing_production(session_factory: sessionmaker[Session]) -> None:
    """测试进程不许写生产库。

    `PYTEST_CURRENT_TEST` 只在 pytest 跑的时候存在。这时候如果 session 绑的是
    仓库里的 `data/app.db`，一次 `skills.set_enabled` 就能把用户的技能开关整体
    冲掉——实际发生过：一轮全量测试把 21 项停用写成 36 项，20 个启用技能只剩 5 个，
    而且没有任何报错，直到重启后才看出来。

    隔离本该由 conftest 的临时数据库保证，这个守卫是最后一道：宁可让测试红，
    也不让生产数据被悄悄改。
    """
    if not os.environ.get("PYTEST_CURRENT_TEST"):
        return
    engine = getattr(session_factory, "kw", {}).get("bind")
    url = getattr(getattr(engine, "url", None), "database", None) or str(engine)
    if "data/app.db" in str(url).replace("\\", "/"):
        raise RuntimeError(
            f"测试进程试图写生产库：{url}。"
            "请把 Settings.database_url 指到 tmp_path，或检查是不是直接构造了默认 Settings()。"
        )


def _to_entity(row: SettingModel) -> SettingItem:
    return SettingItem(
        key=row.key,
        scope=row.scope,
        value=row.value_json,
        is_secret=bool(row.is_secret),
        updated_at=row.updated_at,
    )


class SqlSettingsRepository:
    def __init__(self, session_factory: sessionmaker[Session]):
        self._sf = session_factory

    def list_all(self) -> list[SettingItem]:
        stmt = select(SettingModel).order_by(SettingModel.key.asc())
        with session_scope(self._sf) as session:
            return [_to_entity(row) for row in session.scalars(stmt)]

    def get(self, key: str) -> SettingItem | None:
        with session_scope(self._sf) as session:
            row = session.get(SettingModel, key)
            return _to_entity(row) if row is not None else None

    def upsert(self, item: SettingItem) -> SettingItem:
        _guard_against_writing_production(self._sf)
        with session_scope(self._sf) as session:
            row = session.get(SettingModel, item.key)
            if row is None:
                session.add(
                    SettingModel(
                        key=item.key,
                        scope=item.scope,
                        value_json=item.value,
                        is_secret=item.is_secret,
                        updated_at=item.updated_at,
                    )
                )
            else:
                row.scope = item.scope
                row.value_json = item.value
                row.is_secret = item.is_secret
                row.updated_at = item.updated_at
        return item

    def as_dict(self) -> dict[str, Any]:
        return {item.key: item.value for item in self.list_all()}
