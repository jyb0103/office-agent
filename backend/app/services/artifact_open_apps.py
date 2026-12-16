"""发现并调用本机已安装程序打开产物。

只允许调用固定白名单里的程序：通过 Windows 注册表 App Paths、PATH 与常见安装目录
找到真实可执行文件，再由后端用参数数组启动，绝不接受客户端传入路径或命令行。
"""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

#: 扩展名 → 打开程序分组
_KIND_BY_SUFFIX: dict[str, str] = {
    ".docx": "doc",
    ".doc": "doc",
    ".rtf": "doc",
    ".odt": "doc",
    ".xlsx": "sheet",
    ".xls": "sheet",
    ".csv": "sheet",
    ".ods": "sheet",
    ".pptx": "ppt",
    ".ppt": "ppt",
    ".odp": "ppt",
    ".pdf": "pdf",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".webp": "image",
    ".gif": "image",
    ".bmp": "image",
    ".tif": "image",
    ".tiff": "image",
    ".svg": "image",
    ".mp4": "video",
    ".mov": "video",
    ".mkv": "video",
    ".webm": "video",
    ".avi": "video",
    ".m4v": "video",
    ".flv": "video",
    ".wmv": "video",
    ".mp3": "audio",
    ".wav": "audio",
    ".m4a": "audio",
    ".flac": "audio",
    ".ogg": "audio",
    ".aac": "audio",
    ".txt": "text",
    ".md": "text",
    ".markdown": "text",
    ".log": "text",
    ".html": "html",
    ".htm": "html",
}

_SYSTEM_APP = {"id": "system", "name": "系统默认程序", "hint": "按系统文件关联打开"}
_CHOOSE_APP = {"id": "choose", "name": "选择其他程序…", "hint": "打开系统「打开方式」窗口"}


@dataclass(frozen=True)
class _AppSpec:
    id: str
    name: str
    kinds: tuple[str, ...]
    hint: str
    locate: Callable[[], Path | None]


def _env_path(root_env: str, *parts: str) -> Path | None:
    root = os.environ.get(root_env)
    if not root:
        return None
    return Path(root, *parts)


def _registry_exe(name: str) -> Path | None:
    """从 Windows App Paths 读取可执行文件路径（用户级优先于机器级）。"""
    if platform.system() != "Windows":
        return None
    try:
        import winreg
    except ImportError:
        return None

    wanted = name.lower()
    roots = (
        r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths",
        r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths",
    )
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for root in roots:
            try:
                with winreg.OpenKey(hive, root) as base:
                    count = winreg.QueryInfoKey(base)[0]
                    for index in range(count):
                        key_name = winreg.EnumKey(base, index)
                        if key_name.lower() != wanted:
                            continue
                        try:
                            with winreg.OpenKey(base, key_name) as key:
                                raw, _ = winreg.QueryValueEx(key, "")
                        except OSError:
                            continue
                        candidate = Path(str(raw).strip().strip('"'))
                        if candidate.is_file():
                            return candidate
            except OSError:
                continue
    return None


def _find_program(
    exe_names: tuple[str, ...],
    extra: tuple[Path | None, ...] = (),
) -> Path | None:
    for name in exe_names:
        hit = _registry_exe(name)
        if hit is not None:
            return hit
        found = shutil.which(name)
        if found:
            path = Path(found)
            if path.is_file():
                return path
    for candidate in extra:
        if candidate is not None and candidate.is_file():
            return candidate
    for name in exe_names:
        sys_path = _env_path("WINDIR", "System32", name)
        if sys_path is not None and sys_path.is_file():
            return sys_path
    return None


def _wps_dir() -> Path | None:
    """定位 WPS 的 office6 目录：新版注册表项可能统一指向 wps.exe。"""
    for name in ("wps.exe", "et.exe", "wpp.exe", "wpspdf.exe", "ksolaunch.exe"):
        hit = _registry_exe(name)
        if hit is not None:
            return hit.parent
    candidates: list[Path] = []
    local = _env_path("LOCALAPPDATA", "Kingsoft", "WPS Office")
    if local is not None and local.is_dir():
        candidates.extend(sorted(local.glob("*/office6"), reverse=True))
    for env_name in ("ProgramFiles", "ProgramFiles(x86)"):
        base = _env_path(env_name, "Kingsoft", "WPS Office")
        if base is not None and base.is_dir():
            candidates.extend(sorted(base.glob("*/office6"), reverse=True))
    for directory in candidates:
        if (directory / "wps.exe").is_file() or (directory / "et.exe").is_file():
            return directory
    return None


def _wps_exe(exe_name: str) -> Path | None:
    directory = _wps_dir()
    if directory is not None:
        direct = directory / exe_name
        if direct.is_file():
            return direct
        fallback = directory / "wps.exe"
        if fallback.is_file():
            return fallback
    return _find_program((exe_name,))


def _office_exe(exe_name: str) -> Path | None:
    return _find_program(
        (exe_name,),
        extra=(
            _env_path("ProgramFiles", "Microsoft Office", "root", "Office16", exe_name),
            _env_path("ProgramFiles(x86)", "Microsoft Office", "root", "Office16", exe_name),
        ),
    )


def _edge_exe() -> Path | None:
    return _find_program(
        ("msedge.exe",),
        extra=(
            _env_path("ProgramFiles(x86)", "Microsoft", "Edge", "Application", "msedge.exe"),
            _env_path("ProgramFiles", "Microsoft", "Edge", "Application", "msedge.exe"),
        ),
    )


def _chrome_exe() -> Path | None:
    return _find_program(
        ("chrome.exe",),
        extra=(
            _env_path("ProgramFiles", "Google", "Chrome", "Application", "chrome.exe"),
            _env_path("ProgramFiles(x86)", "Google", "Chrome", "Application", "chrome.exe"),
            _env_path("LOCALAPPDATA", "Google", "Chrome", "Application", "chrome.exe"),
        ),
    )


def _firefox_exe() -> Path | None:
    return _find_program(
        ("firefox.exe",),
        extra=(
            _env_path("ProgramFiles", "Mozilla Firefox", "firefox.exe"),
            _env_path("ProgramFiles(x86)", "Mozilla Firefox", "firefox.exe"),
        ),
    )


def _vlc_exe() -> Path | None:
    return _find_program(
        ("vlc.exe",),
        extra=(
            _env_path("ProgramFiles", "VideoLAN", "VLC", "vlc.exe"),
            _env_path("ProgramFiles(x86)", "VideoLAN", "VLC", "vlc.exe"),
        ),
    )


def _potplayer_exe() -> Path | None:
    return _find_program(
        ("PotPlayerMini64.exe", "PotPlayerMini.exe"),
        extra=(
            _env_path("ProgramFiles", "DAUM", "PotPlayer", "PotPlayerMini64.exe"),
            _env_path("ProgramFiles(x86)", "DAUM", "PotPlayer", "PotPlayerMini.exe"),
            _env_path("LOCALAPPDATA", "Programs", "DAUM", "PotPlayer", "PotPlayerMini64.exe"),
        ),
    )


def _mpv_exe() -> Path | None:
    return _find_program(
        ("mpv.exe",),
        extra=(
            _env_path("ProgramFiles", "mpv", "mpv.exe"),
            _env_path("LOCALAPPDATA", "Programs", "mpv", "mpv.exe"),
        ),
    )


def _wmp_exe() -> Path | None:
    return _find_program(
        ("wmplayer.exe",),
        extra=(
            _env_path("ProgramFiles(x86)", "Windows Media Player", "wmplayer.exe"),
            _env_path("ProgramFiles", "Windows Media Player", "wmplayer.exe"),
        ),
    )


def _irfanview_exe() -> Path | None:
    return _find_program(
        ("i_view64.exe", "i_view32.exe"),
        extra=(
            _env_path("ProgramFiles", "IrfanView", "i_view64.exe"),
            _env_path("ProgramFiles(x86)", "IrfanView", "i_view32.exe"),
        ),
    )


def _honeyview_exe() -> Path | None:
    return _find_program(
        ("Honeyview.exe",),
        extra=(
            _env_path("ProgramFiles", "Honeyview", "Honeyview.exe"),
            _env_path("ProgramFiles(x86)", "Honeyview", "Honeyview.exe"),
        ),
    )


def _paint_exe() -> Path | None:
    return _find_program(
        ("mspaint.exe",),
        extra=(
            _env_path("LOCALAPPDATA", "Microsoft", "WindowsApps", "mspaint.exe"),
            _env_path("WINDIR", "System32", "mspaint.exe"),
        ),
    )


def _notepad_exe() -> Path | None:
    return _find_program(
        ("notepad.exe",),
        extra=(_env_path("WINDIR", "System32", "notepad.exe"),),
    )


def _vscode_exe() -> Path | None:
    return _find_program(
        ("Code.exe",),
        extra=(
            _env_path("LOCALAPPDATA", "Programs", "Microsoft VS Code", "Code.exe"),
            _env_path("ProgramFiles", "Microsoft VS Code", "Code.exe"),
        ),
    )


def _libreoffice_exe() -> Path | None:
    return _find_program(
        ("soffice.exe",),
        extra=(
            _env_path("ProgramFiles", "LibreOffice", "program", "soffice.exe"),
            _env_path("ProgramFiles(x86)", "LibreOffice", "program", "soffice.exe"),
        ),
    )


_SPECS: dict[str, _AppSpec] = {
    spec.id: spec
    for spec in (
        _AppSpec("wps_writer", "WPS 文字", ("doc",), "办公套件", lambda: _wps_exe("wps.exe")),
        _AppSpec("wps_calc", "WPS 表格", ("sheet",), "办公套件", lambda: _wps_exe("et.exe")),
        _AppSpec("wps_impress", "WPS 演示", ("ppt",), "办公套件", lambda: _wps_exe("wpp.exe")),
        _AppSpec("wps_pdf", "WPS PDF", ("pdf",), "办公套件", lambda: _wps_exe("wpspdf.exe")),
        _AppSpec("office_word", "Microsoft Word", ("doc",), "办公套件", lambda: _office_exe("WINWORD.EXE")),
        _AppSpec("office_excel", "Microsoft Excel", ("sheet",), "办公套件", lambda: _office_exe("EXCEL.EXE")),
        _AppSpec("office_powerpoint", "Microsoft PowerPoint", ("ppt",), "办公套件", lambda: _office_exe("POWERPNT.EXE")),
        _AppSpec("libreoffice", "LibreOffice", ("doc", "sheet", "ppt"), "办公套件", _libreoffice_exe),
        _AppSpec("edge", "Microsoft Edge", ("pdf", "image", "video", "audio", "html", "text"), "浏览器", _edge_exe),
        _AppSpec("chrome", "Google Chrome", ("pdf", "image", "video", "audio", "html", "text"), "浏览器", _chrome_exe),
        _AppSpec("firefox", "Mozilla Firefox", ("pdf", "image", "video", "audio", "html", "text"), "浏览器", _firefox_exe),
        _AppSpec("potplayer", "PotPlayer", ("video", "audio"), "播放器", _potplayer_exe),
        _AppSpec("vlc", "VLC media player", ("video", "audio"), "播放器", _vlc_exe),
        _AppSpec("mpv", "mpv", ("video", "audio"), "播放器", _mpv_exe),
        _AppSpec("wmp", "Windows Media Player", ("video", "audio"), "播放器", _wmp_exe),
        _AppSpec("irfanview", "IrfanView", ("image",), "看图工具", _irfanview_exe),
        _AppSpec("honeyview", "Honeyview", ("image",), "看图工具", _honeyview_exe),
        _AppSpec("mspaint", "画图", ("image",), "看图工具", _paint_exe),
        _AppSpec("notepad", "记事本", ("text", "html"), "文本工具", _notepad_exe),
        _AppSpec("vscode", "Visual Studio Code", ("text", "html"), "文本工具", _vscode_exe),
    )
}

_KIND_ORDER: dict[str, tuple[str, ...]] = {
    "doc": ("wps_writer", "office_word", "libreoffice"),
    "sheet": ("wps_calc", "office_excel", "libreoffice"),
    "ppt": ("wps_impress", "office_powerpoint", "libreoffice"),
    "pdf": ("wps_pdf", "edge", "chrome", "firefox"),
    "image": ("irfanview", "honeyview", "mspaint", "edge", "chrome", "firefox"),
    "video": ("potplayer", "vlc", "mpv", "wmp", "edge", "chrome", "firefox"),
    "audio": ("potplayer", "vlc", "mpv", "wmp", "edge", "chrome", "firefox"),
    "text": ("notepad", "vscode", "edge", "chrome", "firefox"),
    "html": ("edge", "chrome", "firefox", "vscode", "notepad"),
}


def app_kind(path_like: str | Path) -> str:
    return _KIND_BY_SUFFIX.get(Path(str(path_like)).suffix.lower(), "other")


def _resolve_spec(spec: _AppSpec) -> Path | None:
    try:
        return spec.locate()
    except OSError:
        return None


def discover_open_apps(path_like: str | Path) -> list[dict[str, str]]:
    """返回当前文件类型可用的本机程序列表：默认程序 + 已检测到的程序 + 选择其他程序。"""
    kind = app_kind(path_like)
    apps: list[dict[str, str]] = [dict(_SYSTEM_APP)]
    for spec_id in _KIND_ORDER.get(kind, ()):
        spec = _SPECS.get(spec_id)
        if spec is None:
            continue
        if _resolve_spec(spec) is not None:
            apps.append({"id": spec.id, "name": spec.name, "hint": spec.hint})
    apps.append(dict(_CHOOSE_APP))
    return apps


def _spawn(command: list[str]) -> None:
    creationflags = 0
    if platform.system() == "Windows":
        creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen(  # noqa: S603 - 固定白名单可执行文件 + 参数数组，无 shell
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
        creationflags=creationflags,
    )


def _open_choose_dialog(path: Path) -> tuple[bool, str | None, str, str]:
    if platform.system() != "Windows":
        return False, "当前系统不支持「打开方式」选择窗口", "choose", "选择其他程序"
    try:
        openwith = _env_path("WINDIR", "System32", "OpenWith.exe")
        if openwith is not None and openwith.is_file():
            _spawn([str(openwith), str(path)])
            return True, None, "choose", "选择其他程序"
        rundll = _env_path("WINDIR", "System32", "rundll32.exe")
        if rundll is not None and rundll.is_file():
            _spawn([str(rundll), "shell32.dll,OpenAs_RunDLL", str(path)])
            return True, None, "choose", "选择其他程序"
    except OSError as exc:
        return False, str(exc), "choose", "选择其他程序"
    return False, "当前系统缺少「打开方式」选择窗口", "choose", "选择其他程序"


def launch_with_app(
    path: Path,
    app_id: str | None,
    system_opener: Callable[[Path], tuple[bool, str | None]],
) -> tuple[bool, str | None, str, str]:
    """按 app_id 打开文件，返回 (是否已启动, 错误, 实际 app_id, 程序名称)。"""
    key = (app_id or "system").strip().lower()
    if key in ("", "system"):
        opened, error = system_opener(path)
        return opened, error, "system", "系统默认程序"
    if key == "choose":
        return _open_choose_dialog(path)
    spec = _SPECS.get(key)
    if spec is None or app_kind(path) not in spec.kinds:
        return False, "所选程序不可用，或不支持当前文件类型", key, ""
    exe = _resolve_spec(spec)
    if exe is None:
        return False, f"未在本机找到「{spec.name}」", key, spec.name
    try:
        _spawn([str(exe), str(path)])
    except OSError as exc:
        return False, str(exc), key, spec.name
    return True, None, key, spec.name