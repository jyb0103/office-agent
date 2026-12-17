"""桌面端安装包的公开下载口：展示页在登录之前也要能把 Windows 客户端拿下来。

为什么不直接用 `/desktop/package*` 那一组接口：那组要登录，而且它会往本机写文件、
记路径、还能拉起安装程序——那些动作属于「已经进到工作台的人」，不该出现在一个
谁都能打开的展示页上。这里只做三件不需要身份的事：

1. 报告「有没有包、多大、什么版本、校验和是多少」，展示页据此决定按钮是能点还是置灰；
2. 把那个包原样流出去（走 `FileResponse`，支持 Range，下载中断可以续）；
3. 把那个包直接复制进本机「下载」文件夹：未签名的 exe 走浏览器下载会被浏览器的
   安全提示（「通常不会下载 Office Agent.exe」）拦一下；本机应用自己落盘，用户
   点一下就能拿到。

安全边界：

- 只认 `desktop.local_package()` 认出来的那一个文件（`OA_DESKTOP_PACKAGE` 或
  `dist/Office Agent.exe`），**不接受任何前端传进来的路径**，避免变成任意文件读取；
- 保存接口只往系统「下载」文件夹写固定文件名，不收目录、不收文件名；
- 文件名来自磁盘上的真实文件名，不拼接用户输入；
- 包不存在时给 404 + 一句人话，而不是 500 或者一个 0 字节文件。
"""

from __future__ import annotations

import hashlib
import os
import shutil
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from ...core.errors import AppError, ErrorCode
from ..deps import ContainerDep
from .desktop import default_download_dir, installer_names, local_package, platform_name

router = APIRouter(tags=["download"])

DOWNLOAD_PATH = "/download/desktop"
"""路由内的相对路径；对外给前端的地址要带上 /api/v1 前缀（见 PUBLIC_URL）。"""

PUBLIC_URL = f"/api/v1{DOWNLOAD_PATH}"

_HASH_CACHE: dict[tuple[str, int, int], str] = {}
"""sha256 缓存：键是（路径、大小、mtime），包换了就自然失效。"""


class DownloadInfoOut(BaseModel):
    """展示页在按钮上要显示的信息；`available=false` 时按钮置灰并说明原因。"""

    trace_id: str
    available: bool = Field(description="服务端有没有可直接下载的安装包")
    platform: str = Field(description="windows / macos / linux")
    filename: str = Field(description="下载时的文件名")
    size: int = Field(description="字节数；没有包时为 0")
    version: str = Field(description="后端版本，按钮上跟包一起显示")
    sha256: str | None = Field(default=None, description="包内容的 sha256，可用于校验；算不出来为 null")
    url: str = Field(description="下载地址（相对路径，前端可直接挂到链接上）")
    reason: str | None = Field(default=None, description="available=false 的原因，给人看的一句话")


def _sha256(path: Path) -> str | None:
    """整份包的 sha256；读不动就返回 None（不让校验和挡住下载本身）。"""
    try:
        stat = path.stat()
    except OSError:
        return None
    key = (str(path), stat.st_size, int(stat.st_mtime))
    cached = _HASH_CACHE.get(key)
    if cached is not None:
        return cached
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError:
        return None
    value = digest.hexdigest()
    # 只留最新一份：包不会同时有很多版本，别让缓存跟着重启前的旧包一直长
    _HASH_CACHE.clear()
    _HASH_CACHE[key] = value
    return value


def _package() -> Path | None:
    return local_package()


@router.get(
    "/download/desktop/info",
    summary="桌面端安装包：能不能下、多大、什么版本",
    response_model=DownloadInfoOut,
)
async def download_info(request: Request, container: ContainerDep) -> Any:
    package = _package()
    version = str(getattr(container.settings_service.settings, "version", "") or "")
    if package is None:
        return DownloadInfoOut(
            trace_id=request.state.trace_id,
            available=False,
            platform=platform_name(),
            filename=installer_names()[0],
            size=0,
            version=version,
            sha256=None,
            url=PUBLIC_URL,
            reason="这个服务端还没有构建好的安装包，先按下面的方式从源码启动",
        )
    try:
        size = package.stat().st_size
    except OSError:
        size = 0
    return DownloadInfoOut(
        trace_id=request.state.trace_id,
        available=True,
        platform=platform_name(),
        filename=package.name,
        size=size,
        version=version,
        sha256=_sha256(package),
        url=PUBLIC_URL,
        reason=None,
    )


@router.get(
    "/download/desktop",
    summary="下载桌面端安装包（公开；只交付服务端认的那一个文件）",
    response_class=FileResponse,
    responses={
        200: {"description": "安装包本体", "content": {"application/octet-stream": {}}},
        404: {"description": "服务端没有可交付的安装包"},
    },
)
async def download_desktop(request: Request) -> FileResponse:
    package = _package()
    if package is None:
        # 用 AppError 而不是 HTTPException：统一 404 handler 会把 /api 下的
        # detail 替换成「接口不存在，界面可能比后端新」，那句话在这里是误导。
        raise AppError(
            ErrorCode.NOT_FOUND,
            "这个服务端还没有可直接下载的安装包；先用源码方式启动，或看下载按钮上的说明。",
        )
    return FileResponse(
        package,
        media_type="application/octet-stream",
        filename=package.name,
        headers={"Cache-Control": "no-store", "X-Trace-Id": str(request.state.trace_id)},
    )


class SavePackageOut(BaseModel):
    """「保存到下载文件夹」的结果：不走浏览器下载，由本机服务直接落盘。"""

    trace_id: str
    saved: bool = Field(description="安装包是否已经在本机下载文件夹里")
    reused: bool = Field(description="下载文件夹里已有同一份安装包，没有重复复制")
    filename: str = Field(description="保存后的文件名")
    size: int = Field(description="字节数")
    path: str = Field(description="保存到本机磁盘的完整路径")
    folder: str = Field(description="所在文件夹")


def _same_package(target: Path, source: Path) -> bool:
    """下载文件夹里的那份是不是就是当前安装包（大小与修改时间逐纳秒一致）。"""
    try:
        left = target.stat()
        right = source.stat()
    except OSError:
        return False
    return left.st_size == right.st_size and left.st_mtime_ns == right.st_mtime_ns


def _copy_package(source: Path, target: Path) -> bool:
    """把安装包复制进下载文件夹；返回 True 表示目标已存在且一致、直接复用。"""
    if _same_package(target, source):
        return True
    part = target.with_name(target.name + ".part")
    try:
        # 先写临时文件再原子替换：复制到一半失败也不会留下半截 exe 冒充安装包。
        shutil.copy2(source, part)
        os.replace(part, target)
    finally:
        if part.exists():
            try:
                part.unlink()
            except OSError:
                pass
    return False


@router.post(
    "/download/desktop/save",
    summary="把桌面端安装包直接保存到本机下载文件夹（公开；不经过浏览器下载）",
    response_model=SavePackageOut,
)
async def save_desktop(request: Request) -> SavePackageOut:
    package = _package()
    if package is None:
        raise AppError(
            ErrorCode.NOT_FOUND,
            "这个服务端还没有可直接下载的安装包；先用源码方式启动，或看下载按钮上的说明。",
        )
    folder = default_download_dir()
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise AppError(ErrorCode.INTERNAL, f"下载文件夹不可用：{exc.strerror or exc}") from exc
    target = folder / package.name
    try:
        reused = await run_in_threadpool(_copy_package, package, target)
    except OSError as exc:
        raise AppError(ErrorCode.INTERNAL, f"保存安装包失败：{exc.strerror or exc}") from exc
    try:
        size = target.stat().st_size
    except OSError:
        size = 0
    return SavePackageOut(
        trace_id=request.state.trace_id,
        saved=True,
        reused=reused,
        filename=target.name,
        size=size,
        path=str(target),
        folder=str(folder),
    )