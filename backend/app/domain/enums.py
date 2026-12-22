"""领域枚举（与接口错误码、事件名、状态机一致）。"""

from __future__ import annotations

from enum import StrEnum


class Risk(StrEnum):
    LOW = "low"
    HIGH = "high"


class RunStatus(StrEnum):
    RUNNING = "running"
    COMPLETED = "completed"
    REJECTED = "rejected"
    FAILED = "failed"
    CANCELLED = "cancelled"


class Decision(StrEnum):
    APPROVED = "approved"
    REJECTED = "rejected"


class MessageRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"
    RUN_SUMMARY = "run_summary"
    SYSTEM = "system"


class ArtifactType(StrEnum):
    DOCX = "docx"
    PDF = "pdf"
    TXT = "txt"
    XLSX = "xlsx"
    PPTX = "pptx"
    UPLOAD = "upload"
    # 图片 / 视频产物：不是「文档」，但同样要能在产物卡里预览与下载。
    IMAGE = "image"
    VIDEO = "video"


class EngineKind(StrEnum):
    MOCK = "mock"
    REAL = "real"


class EventName(StrEnum):
    """SSE 事件名（单一事实来源：与 core/events.py 的 EVENT_NAMES 必须完全一致）。"""

    RUN_STARTED = "run.started"
    MESSAGE_DELTA = "message.delta"
    MESSAGE_COMPLETED = "message.completed"
    THINKING_DELTA = "thinking.delta"
    THINKING_COMPLETED = "thinking.completed"
    PLAN_UPDATED = "plan.updated"
    TOOL_STARTED = "tool.started"
    TOOL_FINISHED = "tool.finished"
    APPROVAL_REQUIRED = "approval.required"
    ARTIFACT_READY = "artifact.ready"
    RUN_COMPLETED = "run.completed"
    RUN_FAILED = "run.failed"
    RUN_CANCELLED = "run.cancelled"
    HEARTBEAT = "heartbeat"
    CONTEXT_COMPACTED = "context.compacted"


class ErrorCode(StrEnum):
    """统一错误码（单一事实来源；core/errors.py 直接复用本枚举，不再另维护一份）。"""

    BAD_REQUEST = "BAD_REQUEST"
    NOT_FOUND = "NOT_FOUND"
    CONFLICT = "CONFLICT"
    APPROVAL_ALREADY_DECIDED = "APPROVAL_ALREADY_DECIDED"
    UNSUPPORTED_FILE_TYPE = "UNSUPPORTED_FILE_TYPE"
    FILE_PARSE_ERROR = "FILE_PARSE_ERROR"
    PAYLOAD_TOO_LARGE = "PAYLOAD_TOO_LARGE"
    MODEL_TIMEOUT = "MODEL_TIMEOUT"
    MODEL_RATE_LIMIT = "MODEL_RATE_LIMIT"
    TOOL_ERROR = "TOOL_ERROR"
    APPROVAL_TIMEOUT = "APPROVAL_TIMEOUT"
    UNAUTHORIZED = "UNAUTHORIZED"
    FORBIDDEN = "FORBIDDEN"
    RATE_LIMITED = "RATE_LIMITED"
    INTERNAL = "INTERNAL"
