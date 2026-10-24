"""邮件 mock 连接器：写入 data/outbox/*.eml，绝不真实外发。"""

from __future__ import annotations

from email.message import EmailMessage
from pathlib import Path
from typing import Any

from ..core.config import Settings
from ..core.security import safe_filename
from ..core.utils import now_dt


class MockMailConnector:
    mode = "mock"

    def __init__(self, settings: Settings):
        self.settings = settings
        self.outbox = settings.outbox_path
        self.outbox.mkdir(parents=True, exist_ok=True)

    def health(self) -> dict[str, Any]:
        return {"mode": "mock", "outbox": str(self.outbox), "writable": self.outbox.exists()}

    def send(
        self,
        to: str,
        subject: str,
        body: str,
        attachment: str | None = None,
    ) -> dict[str, Any]:
        message = EmailMessage()
        message["From"] = "assistant@office-agent.local"
        message["To"] = to
        message["Subject"] = subject
        message.set_content(body)

        if attachment:
            path = Path(attachment)
            if path.exists():
                message.add_attachment(
                    path.read_bytes(),
                    maintype="application",
                    subtype="vnd.openxmlformats-officedocument.wordprocessingml.document",
                    filename=safe_filename(path.name),
                )

        stamp = now_dt().strftime("%Y%m%d_%H%M%S")
        base = safe_filename(f"{stamp}_{subject}_{to}")[:80]
        # 同秒内发两封同主题邮件时，按秒级时间戳会互相覆盖（历史邮件被静默替换），
        # 这里追加序号保证唯一，便于审计逐封追溯。
        path = self.outbox / f"{base}.eml"
        counter = 2
        while path.exists():
            path = self.outbox / f"{base}-{counter}.eml"
            counter += 1
        try:
            path.write_bytes(bytes(message))
        except OSError as exc:
            return {
                "ok": False,
                "error": {"code": "TOOL_ERROR", "message": f"写入 mock 发件箱失败：{exc}"},
                "mode": "mock",
            }
        return {
            "ok": True,
            "mode": "mock",
            "outbox_path": str(path),
            "outbox_file": path.name,
            "size": path.stat().st_size,
            "external_send": False,
        }
