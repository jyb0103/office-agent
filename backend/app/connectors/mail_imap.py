"""可选：真实 IMAP 只读骨架（V1.0 实现，不参与当前演示）。"""

from __future__ import annotations

from typing import Any


class IMAPMailConnector:
    mode = "imap"

    def __init__(self, host: str = "", user: str = "", password: str = ""):
        self.host = host
        self.user = user
        self._password = password  # 不打印、不写日志

    def health(self) -> dict[str, Any]:
        return {"mode": "imap", "configured": bool(self.host and self.user)}

    def list_recent(self, limit: int = 10) -> list[dict[str, Any]]:
        raise NotImplementedError("IMAP 只读能力在 V1.0 实现")

    def send(
        self, to: str, subject: str, body: str, attachment: str | None = None
    ) -> dict[str, Any]:
        return {
            "ok": False,
            "mode": "imap",
            "error": {
                "code": "TOOL_ERROR",
                "message": "IMAP 连接器为只读，发送请使用 mock/独立 SMTP 连接器",
            },
        }
