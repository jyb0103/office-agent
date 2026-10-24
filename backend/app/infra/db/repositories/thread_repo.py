from __future__ import annotations

from typing import Any

from sqlalchemy import Select, func, or_, select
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
