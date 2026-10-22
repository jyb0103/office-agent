"""四张表的数据模型（计划书 7.1）。

threads   id, title, created_at, updated_at, extra
messages  id, thread_id, role, content, run_id, created_at, extra
approvals id, thread_id, run_id, tool, payload, decision, comment, created_at, decided_at, extra
artifacts id, thread_id, run_id, type, filename, path, size, sha256, content_type, created_at, extra

所有表都有 created_at + JSON 扩展字段（extra / payload），后续加字段不必改表结构。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any


def _loads(value: str | None) -> dict:
    if not value:
        return {}
    try:
        data = json.loads(value)
        return data if isinstance(data, dict) else {"value": data}
    except (TypeError, ValueError):
        return {}


def _dumps(value: Any) -> str:
    return json.dumps(value or {}, ensure_ascii=False)


@dataclass
class Thread:
    id: str
    title: str
    created_at: str
    updated_at: str
    extra: dict = field(default_factory=dict)

    def to_dict(self, message_count: int = 0, artifact_count: int = 0) -> dict:
        return {
            "thread_id": self.id,
            "title": self.title,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "message_count": message_count,
            "artifact_count": artifact_count,
        }


@dataclass
class Message:
    id: str
    thread_id: str
    role: str
    content: str
    run_id: str | None
    created_at: str
    extra: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "message_id": self.id,
            "thread_id": self.thread_id,
            "role": self.role,
            "content": self.content,
            "run_id": self.run_id,
            "created_at": self.created_at,
            "extra": self.extra,
        }


@dataclass
class Approval:
    id: str
    thread_id: str
    run_id: str | None
    tool: str
    payload: dict
    decision: str | None
    comment: str | None
    created_at: str
    decided_at: str | None
    extra: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "approval_id": self.id,
            "thread_id": self.thread_id,
            "run_id": self.run_id,
            "tool": self.tool,
            "payload": self.payload,
            "decision": self.decision,
            "comment": self.comment,
            "created_at": self.created_at,
            "decided_at": self.decided_at,
            "extra": self.extra,
        }


@dataclass
class Artifact:
    id: str
    thread_id: str
    run_id: str | None
    type: str
    filename: str
    path: str
    size: int
    sha256: str
    content_type: str
    created_at: str
    extra: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "artifact_id": self.id,
            "type": self.type,
            "filename": self.filename,
            "size": self.size,
            "sha256": self.sha256,
            "content_type": self.content_type,
            "created_at": self.created_at,
            "thread_id": self.thread_id,
            "run_id": self.run_id,
            "extra": self.extra,
        }
