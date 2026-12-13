"""检查更新：本机部署没有中心更新服务器，「更新」= `frontend/dist` 被重新构建。

判断依据是 `dist/index.html` 里引用的 `assets/index-<hash>.js`：
- 前端启动时把自己的 hash 一起报上来（`?current_build=...`）；
- 后端读当前 dist 的 hash 做比较；
- 不同 → 说明服务端已经换成新构建，已打开的页面仍是旧 JS，提示「刷新」即可。

为什么不直接查 GitHub Release：本机部署的版本由用户自己控制（拉代码 → build），
外部版本号与本地构建经常对不上；先保证「代码换了 → 页面能自己发现」这条最常用的路径。
将来要接远端更新源，只需在 `check()` 里追加一次 manifest 比对，返回字段不用变。

版本号取自 `backend/app/__init__.py`（与 `/health` 同一来源），不另立一处。
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Any

from .. import __version__
from ..core.config import Settings
from ..core.utils import now_iso

# dist 里的主包名形如 assets/index-Bj6wFuD-.js；Vite 的 hash 可能带 - 与 _
_ASSET_RE = re.compile(r"assets/index-([A-Za-z0-9_-]+)\.js")
# 构建 id 只取前 8 位：够区分构建，也不会把整串 hash 塞进界面
_BUILD_ID_LEN = 8


def _short(build: str) -> str:
    return build[:_BUILD_ID_LEN] if build else ""


class UpdateService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def _index(self) -> Path | None:
        dist = self.settings.frontend_dist_path
        if dist is None:
            return None
        index = dist / "index.html"
        return index if index.is_file() else None

    def _latest(self) -> tuple[str, str]:
        """当前 dist 的 (完整 hash, 构建时间)。没构建过返回 ("", "")。"""
        index = self._index()
        if index is None:
            return "", ""
        try:
            html = index.read_text(encoding="utf-8", errors="ignore")
            match = _ASSET_RE.search(html)
            build = match.group(1) if match else ""
            built_at = datetime.fromtimestamp(index.stat().st_mtime).astimezone().isoformat(
                timespec="seconds"
            )
        except OSError:
            return "", ""
        return build, built_at

    def check(self, current_build: str = "") -> dict[str, Any]:
        latest, built_at = self._latest()
        current = (current_build or "").strip()
        # 只有「两边都拿得到」才敢报有更新：开发态（vite）没有 index-*.js，
        # 报「有新版本」只会把每次改代码都说成更新。
        has_update = bool(current and latest and current != latest)
        if has_update:
            notes = "服务端已换成新的前端构建，当前页面还在跑旧构建"
            reload_hint = "新版本已就绪，刷新页面即可加载"
        elif latest:
            notes = "已是最新构建"
            reload_hint = ""
        else:
            notes = "frontend/dist 还没有构建，无法检查更新"
            reload_hint = ""
        return {
            "current_version": __version__,
            "latest_version": __version__,
            "current_build": _short(current),
            "latest_build": _short(latest),
            "has_update": has_update,
            "checked_at": now_iso(),
            "built_at": built_at,
            "notes": notes,
            "reload_hint": reload_hint,
        }
