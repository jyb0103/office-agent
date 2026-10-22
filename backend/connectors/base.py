"""连接器抽象：外部系统（邮件等）统一接口 + MOCK_MODE 开关。

扩展点 2：接真实 IMAP / 365 / 飞书时新增实现类，main/tools 不改。
第一版 mail.send 只允许 mock 实现（真实外发涉及 OAuth 与合规，明确不做）。
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from ..config import Settings


class Connector(ABC):
    """所有外部连接器的基类。"""

    mode: str = "mock"

    @abstractmethod
    def health(self) -> dict:
        """返回连接器状态，供 /api/health 或排查使用。"""


class MailConnector(Connector, ABC):
    """邮件连接器：当前只要求 send（mock 写入 outbox）。"""

    @abstractmethod
    def send(
        self,
        to: str,
        subject: str,
        body: str,
        attachment: str | None = None,
    ) -> dict:
        """发送邮件，返回结构化结果（必须含 ok 字段）。"""


def build_mail_connector(settings: Settings) -> MailConnector:
    """按配置构造连接器；MOCK_MODE 或未配置真实实现时一律 mock。"""
    if settings.mock_mode:
        from .mail_mock import MockMailConnector

        return MockMailConnector(settings)
    # 真实发信未实现：显式降级到 mock，避免静默外发
    from .mail_mock import MockMailConnector

    return MockMailConnector(settings)
