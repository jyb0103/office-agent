"""Remotion 视频项目句柄与内置 motion-kit 注入（R118）。

职责只保留两块：
- 会话级项目存取：把多文件 TSX 工程按 thread_id 隔离保存到产物目录下的
  `.video_projects/`，支持只传 project 复用、`files_mode="merge"` 增量改单场，
  以及把 `assets` 素材映射随项目一起存档；
- 内置 `motion-kit` 注入：`motion-kit.tsx` 入口 + `motion-kit/*` 按职责拆分的
  共享组件库（theme/motion/icons/backdrop/chrome/primitives/visuals/charts），
  通过 `kit=True` 自动注入到 Root.tsx 所在目录，也允许用户传同名文件覆盖。

渲染前静态预检已拆到 `video_preflight.py`，这里仅做兼容性再导出。
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from ..core.security import ensure_within
from ..core.utils import now_iso
from .video_preflight import preflight_files

MOTION_KIT_FILENAME = "motion-kit.tsx"
MOTION_KIT_DIRNAME = "motion-kit"
PROJECTS_DIRNAME = ".video_projects"
MAX_PROJECT_BYTES = 6 * 1024 * 1024
_PROJECT_NAME_BAD = re.compile(r"[^0-9A-Za-z_\-\u4e00-\u9fff]+")
_THREAD_BAD = re.compile(r"[^0-9A-Za-z_\-\u4e00-\u9fff]+")
_WINDOWS_RESERVED = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}
_KIT_ENTRY = Path(__file__).resolve().parents[1] / "templates" / "video" / "motion-kit.tsx"
_KIT_DIR = Path(__file__).resolve().parents[1] / "templates" / "video" / "motion-kit"
_KIT_SUFFIXES = {".ts", ".tsx", ".json", ".css"}


# ---------------------------------------------------------------------------
# 项目名与存储
# ---------------------------------------------------------------------------


def normalize_project_name(raw: Any) -> str:
    """把用户/agent 给的项目名收敛为安全文件名；保留中文与常见连接符。"""
    name = _PROJECT_NAME_BAD.sub("-", str(raw or "").strip()).strip("-.")
    if len(name) > 40:
        name = name[:40].rstrip("-.")
    if name and name.upper() in _WINDOWS_RESERVED:
        name = f"video-{name}"
    return name


def _thread_slug(ctx: Any) -> str:
    raw = str(getattr(ctx, "thread_id", "") or "default")
    slug = _THREAD_BAD.sub("-", raw).strip("-")[:64]
    return slug or "default"


def _projects_root(ctx: Any) -> Path:
    root = getattr(ctx.storage, "artifacts_root", None)
    if root is None:
        root = getattr(getattr(ctx, "settings", None), "artifacts_path", None)
    base = Path(root or ".") / PROJECTS_DIRNAME
    base.mkdir(parents=True, exist_ok=True)
    return base


def _project_path(ctx: Any, project: str) -> Path:
    base = _projects_root(ctx)
    directory = ensure_within(base / _thread_slug(ctx), base)
    directory.mkdir(parents=True, exist_ok=True)
    return ensure_within(directory / f"{project}.json", base)


def _read_payload(ctx: Any, name: str) -> dict[str, Any] | None:
    path = _project_path(ctx, name)
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return raw if isinstance(raw, dict) else None


def load_project(ctx: Any, project: str) -> list[dict[str, str]] | None:
    """读取当前会话下的项目源码；不存在或损坏返回 None。"""
    name = normalize_project_name(project)
    if not name:
        return None
    payload = _read_payload(ctx, name)
    files = payload.get("files") if payload else None
    if not isinstance(files, list):
        return None
    cleaned: list[dict[str, str]] = []
    for item in files:
        if not isinstance(item, dict):
            continue
        rel = str(item.get("path") or "").strip()
        content = str(item.get("content") or "")
        if rel and content.strip():
            cleaned.append({"path": rel, "content": content})
    return cleaned or None


def _clean_assets(raw: Any) -> list[dict[str, str]]:
    cleaned: list[dict[str, str]] = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        rel = str(item.get("path") or "").strip()
        source = str(item.get("source") or "").strip()
        if rel and source:
            cleaned.append({"path": rel, "source": source})
    return cleaned


def load_project_assets(ctx: Any, project: str) -> list[dict[str, str]]:
    """读取项目保存的素材映射（public 相对路径 → 源文件路径）；没有则返回空列表。"""
    name = normalize_project_name(project)
    if not name:
        return []
    payload = _read_payload(ctx, name)
    return _clean_assets(payload.get("assets") if payload else None)


def save_project(
    ctx: Any,
    project: str,
    files: list[dict[str, str]],
    assets: list[dict[str, str]] | None = None,
) -> str:
    """把项目源码（及可选素材映射）写入会话项目区；返回规范化后的项目名。"""
    name = normalize_project_name(project)
    if not name:
        raise ValueError("project 名为空或只含非法字符")
    if assets is None:
        assets = load_project_assets(ctx, name)
    payload = {
        "version": 1,
        "project": name,
        "thread_id": str(getattr(ctx, "thread_id", "") or ""),
        "updated_at": now_iso(),
        "files": [{"path": str(item.get("path") or ""), "content": str(item.get("content") or "")} for item in files],
        "assets": _clean_assets(assets),
    }
    text = json.dumps(payload, ensure_ascii=False)
    if len(text.encode("utf-8")) > MAX_PROJECT_BYTES:
        raise ValueError("项目源码超过 6MB，请精简或拆分项目")
    path = _project_path(ctx, name)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)
    return name


def list_project_names(ctx: Any) -> list[str]:
    base = _projects_root(ctx)
    directory = ensure_within(base / _thread_slug(ctx), base)
    if not directory.is_dir():
        return []
    names = sorted(path.stem for path in directory.glob("*.json") if path.is_file())
    return names[:20]


def merge_project_files(
    existing: list[dict[str, str]] | None,
    updates: list[dict[str, str]],
    mode: str = "merge",
) -> list[dict[str, str]]:
    """合并项目源码：merge 按 path 覆盖/追加，replace 整包替换。"""
    cleaned_updates = [
        {"path": str(item.get("path") or "").strip(), "content": str(item.get("content") or "")}
        for item in updates
        if str(item.get("path") or "").strip()
    ]
    if not existing or mode == "replace":
        return cleaned_updates
    merged: list[dict[str, str]] = []
    index: dict[str, int] = {}
    for item in existing:
        path = str(item.get("path") or "").strip()
        if not path:
            continue
        index[path] = len(merged)
        merged.append({"path": path, "content": str(item.get("content") or "")})
    for item in cleaned_updates:
        path = item["path"]
        if path in index:
            merged[index[path]] = item
        else:
            index[path] = len(merged)
            merged.append(item)
    return merged


# ---------------------------------------------------------------------------
# 内置动态图形组件（入口 + 分模块）
# ---------------------------------------------------------------------------


def _norm_rel(path: str) -> str:
    return str(path or "").replace("\\", "/").lstrip("./")


def _kit_template_files(root_dir: Path) -> list[dict[str, str]]:
    entry_rel = (root_dir / MOTION_KIT_FILENAME).as_posix()
    files: list[dict[str, str]] = [{"path": entry_rel, "content": _KIT_ENTRY.read_text(encoding="utf-8")}]
    for path in sorted(_KIT_DIR.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in _KIT_SUFFIXES:
            continue
        rel = path.relative_to(_KIT_DIR).as_posix()
        target = (root_dir / MOTION_KIT_DIRNAME / rel).as_posix()
        files.append({"path": target, "content": path.read_text(encoding="utf-8")})
    return files


def apply_builtin_kit(files: list[dict[str, str]], enabled: bool) -> tuple[list[dict[str, str]], str]:
    """按需注入内置 motion-kit；返回 (文件列表, 入口相对路径)。

    - 已经自带入口 `motion-kit.tsx` 或 `motion-kit/index.tsx` 时不覆盖；
    - 注入位置跟随 Root.tsx 所在目录，入口文件 `motion-kit.tsx` 再导出
      `./motion-kit/index`，保证 `from './motion-kit'` 能解析。
    """
    if not enabled:
        return files, ""
    existing = [_norm_rel(str(item.get("path") or "")) for item in files]
    if any(Path(rel).name.lower() == MOTION_KIT_FILENAME.lower() for rel in existing) or any(
        rel.endswith(f"{MOTION_KIT_DIRNAME}/index.tsx") for rel in existing
    ):
        return files, ""
    if not _KIT_ENTRY.is_file() or not _KIT_DIR.is_dir():
        raise FileNotFoundError(f"内置组件库不存在：{_KIT_ENTRY} / {_KIT_DIR}")
    root = next((item for item in files if Path(str(item.get("path") or "")).name == "Root.tsx"), None)
    root_dir = Path(str(root.get("path") or "Root.tsx")).parent if root else Path(".")
    kit_files = _kit_template_files(root_dir)
    entry_rel = kit_files[0]["path"]
    return [*kit_files, *files], entry_rel


__all__ = [
    "MOTION_KIT_DIRNAME",
    "MOTION_KIT_FILENAME",
    "apply_builtin_kit",
    "list_project_names",
    "load_project",
    "load_project_assets",
    "merge_project_files",
    "normalize_project_name",
    "preflight_files",
    "save_project",
]