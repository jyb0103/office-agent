"""连接器包：邮件 mock + IMAP 只读骨架 + 注册表。"""

from .base import ConnectorError, MailConnector
from .mail_mock import MockMailConnector
from .registry import build_mail_connector, register_mail_connector

__all__ = [
    "ConnectorError",
    "MailConnector",
    "MockMailConnector",
    "build_mail_connector",
    "register_mail_connector",
]
