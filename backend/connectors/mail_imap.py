"""可选：真实 IMAP 只读骨架（第一版不启用，不要求能跑）。

启用方式（后续）：MOCK_MODE=false + 配置 IMAP_HOST/IMAP_USER/IMAP_PASSWORD，
实现 list_recent() 后把本类注册到 connectors.build_mail_connector。发送仍走审核后的
独立 SMTP 连接器，避免"读权限"直接升级为"写权限"。
"""

from __future__ import annotations

from .base import MailConnector


class IMAPMailConnector(MailConnector):
    mode = "imap"

    def __init__(self, host: str = "", user: str = "", password: str = ""):
        self.host = host
        self.user = user
        self._password = password  # 不打印、不写日志

    def health(self) -> dict:
        return {"mode": "imap", "configured": bool(self.host and self.user)}

    def list_recent(self, limit: int = 10) -> list[dict]:
        """只读：列出最近邮件元数据。第一版未实现。"""
        raise NotImplementedError("IMAP 只读能力在 V1.0 实现")

    def send(self, to: str, subject: str, body: str, attachment: str | None = None) -> dict:
        return {
            "ok": False,
            "mode": "imap",
            "error": {
                "code": "TOOL_ERROR",
                "message": "IMAP 连接器为只读，发送请使用 mock/独立 SMTP 连接器",
            },
        }
