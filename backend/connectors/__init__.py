"""连接器包：mail.send 的 mock 实现 + 真实 IMAP 只读骨架。"""

from .base import Connector, MailConnector, build_mail_connector
from .mail_mock import MockMailConnector

__all__ = ["Connector", "MailConnector", "MockMailConnector", "build_mail_connector"]
