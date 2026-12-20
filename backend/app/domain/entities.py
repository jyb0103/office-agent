"""领域实体（dataclass，与持久化实现解耦）。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Thread:
    id: str
    title: str
    created_at: str
    updated_at: str
    pinned: bool = False
    # 用户拖出来的顺序（越小越前）；None 表示没手动排过，按最近更新排
    sort_index: float | None = None
    deleted_at: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class Message:
    id: str
    thread_id: str
    role: str
    content: str
    created_at: str
    run_id: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class Run:
    id: str
    thread_id: str
    status: str
    mode: str
    engine: str
    provider: str
    model: str
    started_at: str
    tokens: int = 0
    cost_cny: float = 0.0
    finished_at: str | None = None
    error_code: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class RunEventEntity:
    run_id: str
    seq: int
    event: str
    data: dict[str, Any]
    created_at: str
    id: int | None = None


@dataclass
class Approval:
    id: str
    thread_id: str
    run_id: str | None
    tool: str
    payload: dict[str, Any]
    created_at: str
    decision: str | None = None
    comment: str | None = None
    decided_at: str | None = None
    policy_version: str = "v1"
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class Artifact:
    id: str
    thread_id: str
    type: str
    filename: str
    path: str
    size: int
    sha256: str
    created_at: str
    run_id: str | None = None
    content_type: str = ""
    deleted_at: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class SettingItem:
    key: str
    value: Any
    updated_at: str
    scope: str = "global"
    is_secret: bool = False


@dataclass
class ModelConfigEntity:
    id: str
    provider: str
    base_url: str
    model: str
    api_key_ref: str
    priority: int = 100
    enabled: bool = True
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class UserAccount:
    """登录账号：只保存 Argon2 PHC 哈希，永不保存明文密码。"""

    id: str
    username: str
    password_hash: str
    display_name: str
    created_at: str
    last_login_at: str | None = None
    # 历史遗留列（0007 迁移引入）：账号改为直接重置后不再使用，恒为 None。
    recovery_code_hash: str | None = None


@dataclass
class AuthSession:
    """服务端会话：cookie 里只放随机 id，真实状态在数据库。"""

    id: str
    user_id: str
    created_at: str
    expires_at: str
    last_seen_at: str
    revoked_at: str | None = None


@dataclass
class UploadInfo:
    """上传素材的解析结果快照（供工具上下文使用）。"""

    artifact_id: str
    filename: str
    path: str
    ext: str
    chars: int
    text_path: str = ""
    parsed: bool = True
    #: 素材状态：ready 可用 / processing 识别中（OCR、转写）/ failed 识别失败
    status: str = "ready"


@dataclass
class LoginThrottle:
    """按账号记录的登录失败状态（落库共享，多 worker 下同样生效）。"""

    username: str
    failed_count: int = 0
    first_failed_ts: float = 0.0
    last_failed_ts: float = 0.0
    locked_until_ts: float | None = None
