"""技能服务：启停（持久化到 settings 表）并重建运行时提示词，启停立即生效。"""

from __future__ import annotations

from typing import Any

from ..core.config import Settings
from ..core.errors import AppError, ErrorCode
from ..core.utils import now_iso
from ..domain.entities import SettingItem
from ..domain.ports import SettingsRepository

_SETTINGS_KEY = "skills.disabled"


class SkillService:
    def __init__(self, repo: SettingsRepository, settings: Settings):
        self.repo = repo
        self.settings = settings
        self.runtime: Any = None
        self._base_prompt = ""

    # ---------- 装配 ----------
    def bind_runtime(self, runtime: Any) -> None:
        self.runtime = runtime
        self._base_prompt = runtime.prompt
        self.apply_persisted()

    # ---------- 读取 ----------
    def _disabled(self) -> set[str]:
        item = self.repo.get(_SETTINGS_KEY)
        if item is None or not isinstance(item.value, list):
            return set()
        return {str(name) for name in item.value}

    def list_skills(self) -> list[dict[str, Any]]:
        if self.runtime is None:
            return []
        disabled = self._disabled()
        skills: list[dict[str, Any]] = []
        for name, info in sorted(self.runtime.skills.items()):
            enabled = bool(info.enabled) and name not in disabled
            skills.append(
                {
                    "name": name,
                    "description": info.description,
                    "triggers": list(info.triggers),
                    "enabled": enabled,
                    "content_chars": len(info.content),
                }
            )
        return skills

    def prompt_chars(self) -> int:
        return len(self.runtime.prompt) if self.runtime is not None else 0

    # ---------- 启停 ----------
    def set_enabled(self, skill_id: str, enabled: bool) -> dict[str, Any]:
        if self.runtime is None:
            raise AppError(ErrorCode.INTERNAL, "运行时未装配")
        info = self.runtime.skills.get(skill_id)
        if info is None:
            raise AppError(ErrorCode.NOT_FOUND, f"技能不存在：{skill_id}")
        disabled = self._disabled()
        if enabled:
            disabled.discard(skill_id)
        else:
            disabled.add(skill_id)
        self.repo.upsert(
            SettingItem(
                key=_SETTINGS_KEY,
                value=sorted(disabled),
                updated_at=now_iso(),
                scope="global",
                is_secret=False,
            )
        )
        info.enabled = enabled
        self._rebuild_prompt()
        return {
            "name": skill_id,
            "enabled": enabled,
            "prompt_chars": self.prompt_chars(),
        }

    # ---------- 应用 ----------
    def apply_persisted(self) -> None:
        if self.runtime is None:
            return
        disabled = self._disabled()
        for name, info in self.runtime.skills.items():
            info.enabled = name not in disabled
        self._rebuild_prompt()

    def _rebuild_prompt(self) -> None:
        if self.runtime is None:
            return
        parts = [self._base_prompt]
        enabled_skills = [info for info in self.runtime.skills.values() if info.enabled]
        if enabled_skills:
            parts.append("# 可用技能（按需参考）")
            for info in enabled_skills:
                parts.append(f"## {info.name}\n{info.content}")
        self.runtime.prompt = "\n\n".join(part for part in parts if part)
