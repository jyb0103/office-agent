"""会话服务：创建/列表/详情/重命名/置顶/软删 + 首条消息回填标题。"""

from __future__ import annotations

from typing import Any

from ..core.errors import AppError, ErrorCode
from ..core.utils import (
    derive_thread_title,
    is_default_thread_title,
    new_id,
    now_iso,
)
from ..domain.entities import Thread
from ..domain.ports import ArtifactRepository, MessageRepository, ThreadRepository


class ThreadService:
    def __init__(
        self,
        threads: ThreadRepository,
        messages: MessageRepository,
        artifacts: ArtifactRepository,
    ):
        self.threads = threads
        self.messages = messages
        self.artifacts = artifacts

    def create(self, title: str | None = None) -> Thread:
        now = now_iso()
        thread = Thread(
            id=new_id("th"),
            title=(title or "新会话").strip()[:100] or "新会话",
            created_at=now,
            updated_at=now,
        )
        return self.threads.add(thread)

    def list(
        self,
        q: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> dict[str, Any]:
        """会话列表：搜索（标题/ID）+ 分页 + 置顶优先、最近更新优先。"""
        page = max(1, page)
        page_size = max(1, min(page_size, 100))
        threads = self.threads.list(limit=1000)
        keyword = (q or "").strip().lower()
        if keyword:
            threads = [
                thread
                for thread in threads
                if keyword in thread.title.lower() or keyword in thread.id.lower()
            ]
        threads.sort(key=lambda item: item.updated_at, reverse=True)
        threads.sort(key=lambda item: item.pinned, reverse=True)
        total = len(threads)
        start = (page - 1) * page_size
        selected = threads[start : start + page_size]
        return {
            "threads": [self._summary(thread) for thread in selected],
            "total": total,
            "page": page,
            "page_size": page_size,
        }

    def _summary(self, thread: Thread) -> dict[str, Any]:
        return {
            "thread_id": thread.id,
            "title": thread.title,
            "created_at": thread.created_at,
            "updated_at": thread.updated_at,
            "pinned": thread.pinned,
            "message_count": self.messages.count_by_thread(thread.id),
            "artifact_count": self.artifacts.count_by_thread(thread.id),
        }

    def get(self, thread_id: str, include_deleted: bool = False) -> Thread:
        thread = self.threads.get(thread_id, include_deleted=include_deleted)
        if thread is None:
            raise AppError(ErrorCode.NOT_FOUND, f"会话不存在：{thread_id}")
        return thread

    def detail(self, thread_id: str) -> dict[str, Any]:
        thread = self.get(thread_id)
        messages = [
            self._message_dict(message)
            for message in self.messages.list_by_thread(thread_id, include_run_summary=False)
        ]
        artifacts = [self._artifact_dict(artifact) for artifact in self.artifacts.list(thread_id)]
        return {
            **self._summary(thread),
            "messages": messages,
            "artifacts": artifacts,
        }

    def update(
        self,
        thread_id: str,
        *,
        title: str | None = None,
        pinned: bool | None = None,
    ) -> Thread:
        thread = self.get(thread_id)
        if title is not None:
            cleaned = title.strip()
            if not cleaned:
                raise AppError(ErrorCode.BAD_REQUEST, "标题不能为空")
            thread.title = cleaned[:100]
        if pinned is not None:
            thread.pinned = bool(pinned)
        thread.updated_at = now_iso()
        return self.threads.update(thread)

    def soft_delete(self, thread_id: str) -> None:
        self.get(thread_id)
        self.threads.soft_delete(thread_id, now_iso())

    def ensure_title(self, thread_id: str, message: str) -> None:
        """默认标题时用首条消息回填（不覆盖用户自定义标题）。"""
        thread = self.get(thread_id)
        if not is_default_thread_title(thread.title):
            return
        derived = derive_thread_title(message)
        if derived and derived != thread.title:
            thread.title = derived
            thread.updated_at = now_iso()
            self.threads.update(thread)

    def touch(self, thread_id: str) -> None:
        thread = self.threads.get(thread_id)
        if thread is None:
            return
        thread.updated_at = now_iso()
        self.threads.update(thread)

    @staticmethod
    def _message_dict(message: Any) -> dict[str, Any]:
        return {
            "message_id": message.id,
            "thread_id": message.thread_id,
            "role": message.role,
            "content": message.content,
            "run_id": message.run_id,
            "created_at": message.created_at,
            "extra": message.extra,
        }

    @staticmethod
    def _artifact_dict(artifact: Any) -> dict[str, Any]:
        return {
            "artifact_id": artifact.id,
            "type": artifact.type,
            "filename": artifact.filename,
            "size": artifact.size,
            "sha256": artifact.sha256,
            "created_at": artifact.created_at,
            "thread_id": artifact.thread_id,
            "run_id": artifact.run_id,
            "download_url": f"/api/v1/artifacts/{artifact.id}/download",
            "preview_url": f"/api/v1/artifacts/{artifact.id}/preview",
        }
