"""连接器注册表：MOCK_MODE / 配置决定使用哪个实现；新增连接器只加一个类 + 一行注册。"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ..core.config import Settings
from ..domain.ports import MailConnector
from .mail_mock import MockMailConnector

MailFactory = Callable[[Settings], MailConnector]

_MAIL_FACTORIES: dict[str, MailFactory] = {
    "mock": lambda settings: MockMailConnector(settings),
}


def register_mail_connector(name: str, factory: MailFactory) -> None:
    """扩展点：第三方插件可注册真实邮件连接器。"""
    _MAIL_FACTORIES[name] = factory


def build_mail_connector(settings: Settings) -> MailConnector:
    # 第一版只允许 mock 外发：真实发信涉及 OAuth/合规，明确不做
    factory = _MAIL_FACTORIES.get("mock")
    if factory is None:  # pragma: no cover - 注册表被清空才会发生
        raise RuntimeError("mock 邮件连接器未注册")
    return factory(settings)


def connector_health(connector: MailConnector) -> dict[str, Any]:
    return connector.health()
