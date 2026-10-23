from __future__ import annotations

from sqlalchemy import select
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
        self, include_deleted: bool = False, limit: int = 100, offset: int = 0
    ) -> list[Thread]:
        stmt = select(ThreadModel).order_by(ThreadModel.updated_at.desc())
        if not include_deleted:
            stmt = stmt.where(ThreadModel.deleted_at.is_(None))
        stmt = stmt.limit(limit).offset(offset)
        with session_scope(self._sf) as session:
            return [_to_entity(row) for row in session.scalars(stmt)]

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
