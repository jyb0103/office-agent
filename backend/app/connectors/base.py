"""连接器基类与异常。"""

from __future__ import annotations

from ..domain.ports import MailConnector

__all__ = ["MailConnector"]


class ConnectorError(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message
