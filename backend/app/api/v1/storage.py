"""本机存储目录：给设置页返回绝对路径，并支持在系统文件管理器里打开。

为什么需要「打开目录」这个接口：
设置页原本只把 `./data/uploads` 这种相对路径当字符串显示，用户点了没反应、也不知道文件到底
落在哪。这里把服务端真实解析出来的绝对路径返回给前端，并提供一次性打开动作（只允许
uploads / artifacts 两个固定目录，不接受任意路径，避免变成任意文件系统访问入口）。
"""

from __future__ import annotations

import os
import platform
import subprocess
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field

from ...core.config import Settings
from ..deps import ContainerDep

router = APIRouter(tags=["storage"])

StorageKind = Literal["uploads", "artifacts"]


class StorageRevealIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: StorageKind = Field(description="uploads | artifacts")


def _dir_for(settings: Settings, kind: StorageKind) -> Path:
    return settings.uploads_path if kind == "uploads" else settings.artifacts_path


def _count_files(path: Path) -> int:
    try:
        return sum(1 for item in path.rglob("*") if item.is_file())
    except OSError:
        return 0


def _open_in_file_manager(path: Path) -> tuple[bool, str | None]:
    """在系统文件管理器里打开目录；打不开就返回原因，交给前端提示。"""
    try:
        if platform.system() == "Windows":
            startfile = getattr(os, "startfile", None)
            if startfile is None:  # 非 Windows 解释器上没有这个绑定
                return False, "当前平台不支持打开目录"
            startfile(str(path))
        elif platform.system() == "Darwin":
            subprocess.Popen(["open", str(path)])  # noqa: S603, S607 - 固定命令 + 已校验路径
        else:
            subprocess.Popen(["xdg-open", str(path)])  # noqa: S603, S607
    except Exception as exc:  # 任何失败都回给界面
        return False, str(exc)
    return True, None


@router.get(
    "/storage/paths",
    summary="本机存储目录（绝对路径 / 是否存在 / 文件数）",
)
async def get_storage_paths(request: Request, container: ContainerDep) -> dict[str, Any]:
    settings = container.settings_service.settings
    result: dict[str, Any] = {"trace_id": request.state.trace_id}
    for kind in ("uploads", "artifacts"):
        path = _dir_for(settings, kind)  # type: ignore[arg-type]
        result[kind] = {
            "path": str(path),
            "exists": path.exists(),
            "files": _count_files(path) if path.exists() else 0,
        }
    return result


@router.post(
    "/storage/reveal",
    summary="在系统文件管理器中打开存储目录",
    responses={200: {"description": "opened=true 表示已唤起文件管理器"}},
)
async def reveal_storage(
    request: Request, body: StorageRevealIn, container: ContainerDep
) -> dict[str, Any]:
    path = _dir_for(container.settings_service.settings, body.kind)
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return {
            "trace_id": request.state.trace_id,
            "kind": body.kind,
            "path": str(path),
            "opened": False,
            "error": f"目录创建失败：{exc}",
        }
    opened, error = _open_in_file_manager(path)
    return {
        "trace_id": request.state.trace_id,
        "kind": body.kind,
        "path": str(path),
        "opened": opened,
        "error": error,
    }
