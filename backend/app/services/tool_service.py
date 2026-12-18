"""工具（插件）启停服务：把「哪些工具这一轮可用」做成可持久化的设置。

插件页的「启用 / 停用」开关写的就是 `tools.disabled`（工具名列表），停用立刻生效：
`ToolRegistry` 不再把它导出给模型，也解析不到它——等于从这一轮的能力清单里拿掉，
而不是「还在清单里、调用时才报错」。重启后由 `apply_persisted()` 重新应用。
"""

from __future__ import annotations

from typing import Any

from ..core.errors import AppError, ErrorCode
from ..core.utils import now_iso
from ..domain.entities import SettingItem
from ..domain.ports import SettingsRepository
from ..tools.spec import ToolRegistry

_SETTINGS_KEY = "tools.disabled"
# 一次性迁移标记：把老的「默认全开」翻成「默认全关」，只翻一次，
# 之后用户自己开的开关都写在 `tools.disabled` 里，重启不会被再翻回去。
_DEFAULT_OFF_KEY = "tools.default_off_migrated"
# 第二次迁移标记：把「默认全关」改成「只关真正危险的三件」。
_DEFAULT_OPEN_KEY = "tools.default_open_migrated"

#: 无论风险等级怎么标，默认都不打开的：能删文件、能跑任意代码、能调外部 MCP。
#: 这三件都是「一次调用就可能动到已有数据」且后果不可逆，必须由用户自己开。
_ALWAYS_OFF_TOOLS: frozenset[str] = frozenset({"file.delete", "code.run_python", "mcp.call"})

#: 被标成 high、但只往产物目录写新文件的：生成文档、改写论文格式、出图出片。
#: 它们是他这一轮本来就要的结果，跟着门控（要求明确授权）走就够了，
#: 默认关掉会让「帮我写个周报」直接变成「我没有生成文档的能力」。
_DEFAULT_OPEN_HIGH_TOOLS: frozenset[str] = frozenset(
    {
        "doc.generate_report",
        "doc.format_thesis",
        "media.auto_edit_video",
        "media.edit_image",
        "media.edit_image_ai",
        "media.edit_image_nl",
        "media.edit_video",
        "media.create_video",
        "media.render_video",
    }
)


class ToolService:
    def __init__(self, repo: SettingsRepository, registry: ToolRegistry) -> None:
        self.repo = repo
        self.registry = registry

    # ---------- 读取 ----------
    def _all_names(self) -> set[str]:
        return set(self.registry.names())

    def _default_disabled(self) -> set[str]:
        """出厂默认：只读的全开，产物类写工具照开，危险的三件关。

        上一版是「全部未启用」，起因是担心模型手里工具太多会乱调；结果连
        「今天天气」都答不了，生成周报也找不到 `doc.generate_report`。
        能力清单长不长是**上下文**的问题（引擎按意图筛 only），不是默认值的
        问题。真正需要用户点头的只有「会删、会执行、会连外部」这三类。
        """
        disabled: set[str] = set()
        for item in self.registry.snapshot():
            name = str(item["name"])
            if name in _ALWAYS_OFF_TOOLS:
                disabled.add(name)
            elif item["risk"] == "high" and name not in _DEFAULT_OPEN_HIGH_TOOLS:
                disabled.add(name)
        return disabled

    def _disabled(self) -> set[str]:
        item = self.repo.get(_SETTINGS_KEY)
        if item is None or not isinstance(item.value, list):
            # 没有设置项 = 新装环境：按出厂默认来（只关危险的三件）。
            # 用户手动改过之后这里会落一条列表，空列表照样走下面，不会被误判成默认。
            return self._default_disabled()
        return {str(name) for name in item.value}

    def list_tools(self) -> list[dict[str, Any]]:
        """全部工具 + 各自的启用状态（停用的也在列表里，界面要显示成灰色开关）。"""
        return self.registry.snapshot()

    def disabled_names(self) -> list[str]:
        return sorted(self._disabled())

    # ---------- 启停 ----------
    def set_enabled(self, name: str, enabled: bool) -> dict[str, Any]:
        # 停用的工具 `get()` 会返回 None，所以存在性按「注册表里有没有这个名字」判
        if name not in self.registry.names():
            raise AppError(ErrorCode.NOT_FOUND, f"工具不存在：{name}")
        disabled = self._disabled()
        if enabled:
            disabled.discard(name)
        else:
            disabled.add(name)
        self.repo.upsert(
            SettingItem(
                key=_SETTINGS_KEY,
                value=sorted(disabled),
                updated_at=now_iso(),
                scope="global",
                is_secret=False,
            )
        )
        self.registry.set_disabled(disabled)
        return {
            "name": name,
            "enabled": enabled,
            "disabled": self.registry.disabled_names(),
        }

    # ---------- 应用 ----------
    def apply_persisted(self) -> None:
        self._migrate_default_off()
        self._migrate_default_open()
        self.registry.set_disabled(self._disabled())

    def _migrate_default_open(self) -> None:
        """第二次迁移：把「默认全关」改写成「只关危险的三件」。

        老库在 `_migrate_default_off` 里被写成「41 个全关」。这里重算一次出厂
        默认，让升级后的插件页直接是「只读与产物类开着、危险的三件关着」。
        只跑一次：用户之后自己关掉的工具，重启不会被重新打开。
        """
        if self.repo.get(_DEFAULT_OPEN_KEY) is not None:
            return
        disabled = self._default_disabled()
        stamp = now_iso()
        self.repo.upsert(
            SettingItem(
                key=_SETTINGS_KEY,
                value=sorted(disabled),
                updated_at=stamp,
                scope="global",
                is_secret=False,
            )
        )
        self.repo.upsert(
            SettingItem(
                key=_DEFAULT_OPEN_KEY,
                value={
                    "at": stamp,
                    "enabled": len(self._all_names()) - len(disabled),
                    "disabled": sorted(disabled),
                },
                updated_at=stamp,
                scope="global",
                is_secret=False,
            )
        )

    def _migrate_default_off(self) -> None:
        """老库升级：把「从没动过的默认全开」一次性翻成「默认全关」。

        只在第一次跑，写标记；用户之后自己开开关都写 `tools.disabled`，不会被再翻一次。
        老库里只关过个别工具的（比如只关了 file.delete），迁移后也是全关——
        这正是「插件默认全部未启用，用哪个开哪个」的起点。
        """
        if self.repo.get(_DEFAULT_OFF_KEY) is not None:
            return
        names = self._all_names()
        stamp = now_iso()
        self.repo.upsert(
            SettingItem(
                key=_SETTINGS_KEY,
                value=sorted(names),
                updated_at=stamp,
                scope="global",
                is_secret=False,
            )
        )
        self.repo.upsert(
            SettingItem(
                key=_DEFAULT_OFF_KEY,
                value={"at": stamp, "count": len(names)},
                updated_at=stamp,
                scope="global",
                is_secret=False,
            )
        )
