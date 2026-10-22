"""运行配置：全部走环境变量（配置驱动，改配置不改代码）。

与计划书表 4-3 对应：
MODEL_PROVIDER / MODEL_NAME / MOCK_MODE / MOCK_MODEL_SPEED /
DATABASE_URL / APPROVAL_RULES / UPLOAD_DIR / ARTIFACT_DIR / PORT / ALLOWED_ORIGINS
真实模型另需 OPENAI_BASE_URL / OPENAI_API_KEY / MODEL_NAME。
"""

from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/config.py -> 项目根目录
PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ---- 应用 ----
    app_name: str = "office-agent-mvp"
    version: str = "0.1.0"
    port: int = 8000

    # ---- 模型 ----
    model_provider: str = "mock"  # mock | openai（OpenAI 兼容接口）
    model_name: str = "mock-scripted"
    mock_mode: bool = True
    mock_model_speed: float = 0.05  # mock 流式每片间隔（秒）
    openai_base_url: str = "https://api.openai.com/v1"
    openai_api_key: str = ""
    model_timeout_seconds: float = 20.0

    # ---- 存储 ----
    database_url: str = "sqlite:///data/app.db"
    upload_dir: str = "./data/uploads"
    artifact_dir: str = "./data/artifacts"
    outbox_dir: str = "./data/outbox"

    # ---- 审批 ----
    approval_rules: str = "mail.send"
    approval_timeout_seconds: int = 180
    # mock 邮件收件人（占位地址，不写死真实个人信息）
    mail_to: str = "me@example.com"

    # ---- HTTP ----
    allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    max_upload_mb: int = 20

    # ---------- 派生属性 ----------
    @property
    def approval_tools(self) -> set[str]:
        return {t.strip() for t in self.approval_rules.split(",") if t.strip()}

    @property
    def cors_origins(self) -> list[str]:
        origins = [o.strip() for o in self.allowed_origins.split(",") if o.strip()]
        return origins or ["http://localhost:5173", "http://127.0.0.1:5173"]

    def resolve_path(self, value: str) -> Path:
        """相对路径一律相对项目根目录，避免受启动 cwd 影响。"""
        p = Path(value)
        return p if p.is_absolute() else (PROJECT_ROOT / p)

    @property
    def uploads_path(self) -> Path:
        return self.resolve_path(self.upload_dir)

    @property
    def artifacts_path(self) -> Path:
        return self.resolve_path(self.artifact_dir)

    @property
    def outbox_path(self) -> Path:
        return self.resolve_path(self.outbox_dir)

    @property
    def sqlite_path(self) -> Path | None:
        """解析 DATABASE_URL，仅支持 sqlite:/// 形式（PG 走 repo 的迁移脚本）。"""
        url = self.database_url
        if not url.startswith("sqlite"):
            return None
        if url in ("sqlite://", "sqlite:///:memory:"):
            return Path(":memory:")
        raw = url.split("sqlite:///", 1)[-1]
        p = Path(raw)
        return p if p.is_absolute() else PROJECT_ROOT / p

    @property
    def real_model_configured(self) -> bool:
        return (
            not self.mock_mode
            and self.model_provider.lower() == "openai"
            and bool(self.openai_api_key.strip())
        )

    @property
    def mode(self) -> str:
        """health 里展示的当前模式；实际是否降级由运行时探测决定。"""
        return "real" if self.real_model_configured else "mock"

    def ensure_dirs(self) -> None:
        for p in (self.uploads_path, self.artifacts_path, self.outbox_path):
            p.mkdir(parents=True, exist_ok=True)
        db = self.sqlite_path
        if db and db.name != ":memory:":
            db.parent.mkdir(parents=True, exist_ok=True)


settings = Settings()
