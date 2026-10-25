from __future__ import annotations

from typing import Any

from sqlalchemy import Select, func, or_, select, update
from sqlalchemy.orm import Session, sessionmaker

from ....domain.entities import Thread
from ..models import ThreadModel
from ..session import session_scope


def _to_entity(row: ThreadModel) -> Thread:
    return Thread(
        id=row.id,
        title=row.title,
        pinned=bool(row.pinned),
        deleted_at=row.deleted_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
        extra=dict(row.extra or {}),
    )


class SqlThreadRepository:
    def __init__(self, session_factory: sessionmaker[Session]):
        self._sf = session_factory

    def add(self, thread: Thread) -> Thread:
        with session_scope(self._sf) as session:
            session.add(
                ThreadModel(
                    id=thread.id,
                    title=thread.title,
                    pinned=thread.pinned,
                    deleted_at=thread.deleted_at,
                    created_at=thread.created_at,
                    updated_at=thread.updated_at,
                    extra=dict(thread.extra),
                )
            )
        return thread

    def get(self, thread_id: str, include_deleted: bool = False) -> Thread | None:
        with session_scope(self._sf) as session:
            row = session.get(ThreadModel, thread_id)
            if row is None or (row.deleted_at and not include_deleted):
                return None
            return _to_entity(row)

    def list(
        self,
        include_deleted: bool = False,
        limit: int = 100,
        offset: int = 0,
        q: str | None = None,
    ) -> list[Thread]:
        """置顶优先 + 最近更新优先；关键词过滤与分页都下推到 SQL。"""
        stmt = self._filtered(include_deleted, q)
        stmt = (
            stmt.order_by(
                ThreadModel.pinned.desc(),
                ThreadModel.updated_at.desc(),
                ThreadModel.id.desc(),
            )
            .limit(limit)
            .offset(max(0, offset))
        )
        with session_scope(self._sf) as session:
            return [_to_entity(row) for row in session.scalars(stmt)]

    def count(self, include_deleted: bool = False, q: str | None = None) -> int:
        stmt = select(func.count()).select_from(self._filtered(include_deleted, q).subquery())
        with session_scope(self._sf) as session:
            return int(session.scalar(stmt) or 0)

    def _filtered(self, include_deleted: bool, q: str | None) -> Select[Any]:
        stmt = select(ThreadModel)
        if not include_deleted:
            stmt = stmt.where(ThreadModel.deleted_at.is_(None))
        keyword = (q or "").strip()
        if keyword:
            pattern = f"%{keyword}%"
            stmt = stmt.where(or_(ThreadModel.title.like(pattern), ThreadModel.id.like(pattern)))
        return stmt

    def update(self, thread: Thread) -> Thread:
        with session_scope(self._sf) as session:
            row = session.get(ThreadModel, thread.id)
            if row is None:
                raise ValueError(f"thread not found: {thread.id}")
            row.title = thread.title
            row.pinned = thread.pinned
            row.deleted_at = thread.deleted_at
            row.updated_at = thread.updated_at
            row.extra = dict(thread.extra)
        return thread

    def soft_delete(self, thread_id: str, deleted_at: str) -> None:
        with session_scope(self._sf) as session:
            row = session.get(ThreadModel, thread_id)
            if row is not None:
                row.deleted_at = deleted_at
                row.updated_at = deleted_at

    def soft_delete_many(self, thread_ids: list[str], deleted_at: str) -> int:
        """批量软删：一条 UPDATE 搞定，返回真正被改到的行数。

        不逐条 `get` + 抛 404：批量清理要的是「点一次少一批」，某个会话已经被别人删掉
        不该让整批失败（前端拿 deleted 数对账就够了）。
        """
        ids = [thread_id for thread_id in dict.fromkeys(thread_ids) if thread_id]
        if not ids:
            return 0
        stmt = (
            update(ThreadModel)
            .where(ThreadModel.id.in_(ids), ThreadModel.deleted_at.is_(None))
            .values(deleted_at=deleted_at, updated_at=deleted_at)
        )
        with session_scope(self._sf) as session:
            result = session.execute(stmt)
            return int(result.rowcount or 0)
