"""邮件 mock 连接器：把邮件写成 .eml 文件落到 data/outbox/，**绝不真实外发**。"""

from __future__ import annotations

import smtplib
from email.message import EmailMessage
from pathlib import Path

from ..config import Settings
from ..utils import now_dt, safe_filename
from .base import MailConnector


class MockMailConnector(MailConnector):
    mode = "mock"

    def __init__(self, settings: Settings):
        self.settings = settings
        self.outbox = settings.outbox_path
        self.outbox.mkdir(parents=True, exist_ok=True)

    def health(self) -> dict:
        return {"mode": "mock", "outbox": str(self.outbox), "writable": self.outbox.exists()}

    def send(
        self,
        to: str,
        subject: str,
        body: str,
        attachment: str | None = None,
    ) -> dict:
        msg = EmailMessage()
        msg["From"] = "assistant@office-agent.local"
        msg["To"] = to
        msg["Subject"] = subject
        msg.set_content(body)

        if attachment:
            path = Path(attachment)
            if path.exists():
                data = path.read_bytes()
                msg.add_attachment(
                    data,
                    maintype="application",
                    subtype="vnd.openxmlformats-officedocument.wordprocessingml.document",
                    filename=safe_filename(path.name),
                )

        stamp = now_dt().strftime("%Y%m%d_%H%M%S")
        filename = safe_filename(f"{stamp}_{subject}_{to}")[:80] + ".eml"
        path = self.outbox / filename
        try:
            path.write_bytes(bytes(msg))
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


# 预留真实发信（SMTP）实现位：明确不做，避免演示环境误发邮件。
SMTP_IMPLEMENTED = False
SMTP_PLACEHOLDER = smtplib.SMTP  # noqa: F841 - 仅表明后续接入点
