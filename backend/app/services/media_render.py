"""用 Remotion 把 React 合成渲染成视频。

为什么单独一个模块，而不是塞进 `tools/builtin/media.py`：
渲染要走 Node 子进程，逻辑（找 node、装依赖、写临时项目、解析协议、超时、
清理现场）有二百多行，塞进工具文件会把那儿的 ffmpeg 细节淹没。

对 agent 的形状很简单：**给一堆文件，出一段视频**。
文件用 TSX 写合成，Remotion 负责动效、字幕、图表、音频轨这些。

需要本机具备：
- Node（`node` 在 PATH 里，或下面 MEDIA_RUNTIME 的 node 路径）
- backend/media_runtime/node_modules（npm install 过）
- 渲染用的 headless Chromium（首次渲染自动下载，也可先跑
  `node backend/media_runtime/scripts/ensure-browser.mjs`）
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..core.subprocess_utils import run_with_tree_kill

#: backend/media_runtime —— Node 侧运行时（package.json / render.mjs / template）。
RUNTIME_DIR = Path(__file__).resolve().parents[2] / "media_runtime"

#: 渲染脚本相对 RUNTIME_DIR 的位置。
RENDER_SCRIPT = "render.mjs"

#: 合成与入口文件的名字。agent 只需要写 Root.tsx 和别的组件。
ENTRY_FILE = "index.ts"
ROOT_FILE = "Root.tsx"

#: 允许的产物扩展名 → content-type。
_CONTENT_TYPES = {
    ".mp4": "video/mp4",
    ".mov": "video/quicktime",
    ".webm": "video/webm",
    ".gif": "image/gif",
    ".png": "image/png",
}

#: 一次渲染允许的最大源码量（单个文件 + 合计），防止把整个仓库塞进来。
_MAX_FILE_BYTES = 512 * 1024
_MAX_TOTAL_BYTES = 4 * 1024 * 1024


def _env_int(name: str, default: int, minimum: int, maximum: int) -> int:
    raw = os.environ.get(name, "").strip()
    try:
        value = int(raw)
    except ValueError:
        return default
    return max(minimum, min(maximum, value))


#: 渲染超时上限（秒）。与工具参数允许的 1800 对齐，可用环境变量调整。
#: 实测 8 场景 1080p 宣传片整片渲染约 3–5 分钟，600 秒会在复杂片上误杀并
#: 逼模型简化画面。默认放到 30 分钟，仍保留硬上限防止卡死。
_MAX_TIMEOUT_SEC = _env_int("OA_VIDEO_MAX_TIMEOUT_SEC", 1800, 60, 7200)

#: 单帧静帧超时上限（秒）。首次打包 + 编译 + 复杂场景光栅在 Windows 上
#: 实测可超过 120 秒；120 秒误杀会诱发“删场景/降级”而不是修正渲染。
_STILL_MAX_TIMEOUT_SEC = _env_int("OA_VIDEO_STILL_TIMEOUT_SEC", 240, 30, 900)

MAX_RENDER_TIMEOUT_SEC = _MAX_TIMEOUT_SEC
STILL_MAX_TIMEOUT_SEC = _STILL_MAX_TIMEOUT_SEC

#: R126：渲染进程随机崩溃（FFmpeg exit / EPIPE / EOF / “渲染进程没有回话”）时，
#: 后端自动重跑同一份项目，不让 Agent 看到这次失败、更不让它因此换方案。
#: 整片默认最多再试 2 次（共 3 次），静帧再试 1 次（共 2 次）；超时/源码错误不自动重试。
_RENDER_AUTO_RETRIES = _env_int("OA_VIDEO_RENDER_AUTO_RETRIES", 2, 0, 5)
_STILL_AUTO_RETRIES = _env_int("OA_VIDEO_STILL_AUTO_RETRIES", 1, 0, 3)
try:
    _RETRY_DELAY_SEC = max(
        0.0,
        min(10.0, float(os.environ.get("OA_VIDEO_RENDER_RETRY_DELAY_SEC", "1.5") or 1.5)),
    )
except ValueError:
    _RETRY_DELAY_SEC = 1.5

#: 可安全自动重试的瞬时错误特征。只有匹配这些才重跑；预检/源码/素材缺失不重试。
_TRANSIENT_ERROR_RE = re.compile(
    r"FFmpeg quit|while piping frame|\bEPIPE\b|\bEOF\b|Target closed"
    r"|browser has disconnected|Browser was closed|渲染进程没有回话"
    r"|SIGKILL|SIGSEGV|uncaughtException|unhandledRejection",
    re.IGNORECASE,
)

#: agent 从 Remotion 文档抄代码时，常常在 `Root.tsx` 里也写一遍
#: `registerRoot(RemotionRoot)`。入口 `index.ts` 由模板提供、已经注册过，
#: 于是整个项目直接抛 `registerRoot() was called more than once.`，
#: 一次完整渲染白跑（实测白烧 42 秒 + 一轮模型往返）。
#: 与其让它重试，不如写盘前把这一行剥掉 —— 它的语义本来就是模板的事。
_REGISTER_ROOT_CALL = re.compile(
    r"^[ \t]*registerRoot\s*\([^)\n]*\)\s*;?[ \t]*\n?",
    re.MULTILINE,
)


class RenderError(RuntimeError):
    """渲染没成功。消息直接给用户看，不要再包一层。"""

    def __init__(self, message: str, *, transient: bool = False) -> None:
        super().__init__(message)
        self.transient = transient


@dataclass
class RenderResult:
    """一次渲染的结果。"""

    output_path: Path
    composition_id: str
    width: int
    height: int
    fps: int
    duration_in_frames: int
    elapsed_ms: int
    available: list[Any] = field(default_factory=list)
    """项目里的合成清单。新版本 render.mjs 给 `{id,width,height,fps,duration_in_frames}`，
    老版本只给 id 字符串；`list_compositions` 两种都认。"""
    attempts: int = 1
    """实际尝试次数（含后端自动重试）。>1 表示渲染进程曾瞬时崩溃，自动重跑后成功。"""

    @property
    def duration_sec(self) -> float:
        if self.fps <= 0:
            return 0.0
        return round(self.duration_in_frames / self.fps, 2)


def node_executable() -> str:
    """找一个能用的 node。

    优先用 PATH 里的；Windows 上 WorkBuddy 自带的 node 不在 PATH，
    但用户装了 Node 的地方通常有。找不到就明确告诉用户，别静默失败。
    """
    found = shutil.which("node")
    if found:
        return found
    for candidate in (
        Path("C:/Program Files/nodejs/node.exe"),
        Path("C:/Program Files (x86)/nodejs/node.exe"),
    ):
        if candidate.exists():
            return str(candidate)
    raise RenderError(
        "没找到 node。请先安装 Node.js（18 以上），或在设置里装完后重启 Office Agent。"
    )


def runtime_ready() -> tuple[bool, str]:
    """运行时是否就绪。给前端/健康检查用。"""
    if not RUNTIME_DIR.exists():
        return False, f"缺少渲染运行时目录：{RUNTIME_DIR}"
    if not (RUNTIME_DIR / "node_modules").exists():
        return False, (
            f"渲染依赖没装。在 {RUNTIME_DIR} 下跑 npm install，"
            "装完再跑 node scripts/ensure-browser.mjs 预装渲染浏览器。"
        )
    if not (RUNTIME_DIR / RENDER_SCRIPT).exists():
        return False, f"缺少渲染脚本：{RUNTIME_DIR / RENDER_SCRIPT}"
    return True, ""


def _safe_rel_path(raw: str) -> Path:
    """把 agent 给的文件路径规整到项目内，不许写到项目外面去。"""
    cleaned = raw.replace("\\", "/").strip()
    candidate = Path(cleaned)
    # Windows 上 Path("/etc/passwd").is_absolute() 是 False（没有盘符），
    # 只靠 is_absolute 会漏掉以斜杠开头的绝对路径，所以这里先看原始字符串。
    if cleaned.startswith("/") or cleaned.startswith("\\") or candidate.is_absolute():
        raise RenderError(f"文件路径不合法：{raw}。请用项目内的相对路径，例如 {ROOT_FILE}")
    if ".." in candidate.parts:
        raise RenderError(f"文件路径不合法：{raw}。请用项目内的相对路径，例如 {ROOT_FILE}")
    if not candidate.parts:
        raise RenderError("文件路径是空的")
    if len(candidate.parts) > 6:
        raise RenderError(f"文件路径太深了：{raw}")
    return candidate


def _strip_register_root(content: str) -> str:
    """去掉 agent 自己写的 `registerRoot(...)` 调用行。

    只删**调用**，不删 `import`：删 import 容易切坏多行 import，而未使用的
    import 在 tsx 里只是闲话，不影响编译。
    """
    if "registerRoot" not in content:
        return content
    return _REGISTER_ROOT_CALL.sub("", content)


_MAX_ASSET_BYTES = 500 * 1024 * 1024


def _copy_public_assets(assets: list[dict[str, Any]] | None, workdir: Path) -> None:
    """把会话素材复制进项目 public/，供 TSX 用 staticFile 读取。

    `assets` 每项 `{path, source}`：`path` 是相对 public/ 的落点（例如
    `assets/asset_1.jpg`），`source` 是本机已解析好的上传/产物绝对路径。
    只接受调用方（工具层）传来的真实路径，模板代码不能借此读项目外文件。
    """
    public_root = (workdir / "public").resolve()
    public_root.mkdir(parents=True, exist_ok=True)
    for item in assets or []:
        if not isinstance(item, dict):
            raise RenderError("素材项格式不对：每项需要 path 与 source")
        rel_raw = str(item.get("path") or "").strip()
        source_raw = str(item.get("source") or "").strip()
        if not rel_raw or not source_raw:
            raise RenderError("素材项缺少 path 或 source")
        rel = _safe_rel_path(rel_raw)
        target = (public_root / rel).resolve()
        try:
            target.relative_to(public_root)
        except ValueError as exc:
            raise RenderError(f"素材路径越界：{rel_raw}") from exc
        source = Path(source_raw)
        if not source.is_file():
            raise RenderError(f"素材文件不存在：{source.name}")
        size = source.stat().st_size
        if size > _MAX_ASSET_BYTES:
            raise RenderError(f"素材 {source.name} 超过 500MB，无法放进渲染工程")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)


def _write_project(
    files: list[dict[str, Any]],
    workdir: Path,
    *,
    assets: list[dict[str, Any]] | None = None,
) -> None:
    """把 agent 给的文件写成一个可渲染的 Remotion 项目。"""
    workdir.mkdir(parents=True, exist_ok=True)
    total = 0
    root_rel: Path | None = None

    for item in files:
        path_raw = str(item.get("path") or "").strip()
        content = str(item.get("content") or "")
        if not path_raw:
            raise RenderError("有一个文件没给 path")
        if not content.strip():
            raise RenderError(f"文件 {path_raw} 是空的")
        size = len(content.encode("utf-8"))
        if size > _MAX_FILE_BYTES:
            raise RenderError(f"文件 {path_raw} 太大（{size // 1024}KB）")
        total += size
        if total > _MAX_TOTAL_BYTES:
            raise RenderError("这次给的源码总量太大（超过 4MB）")

        rel = _safe_rel_path(path_raw)
        if rel.name in (ENTRY_FILE, "tsconfig.json"):
            # 入口和 tsconfig 由运行时统一提供，agent 覆盖会让项目起不来。
            continue
        target = workdir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(_strip_register_root(content), encoding="utf-8")
        if rel.name == ROOT_FILE and root_rel is None:
            root_rel = rel

    if root_rel is None:
        raise RenderError(
            f"没有 {ROOT_FILE}。Remotion 项目必须在 {ROOT_FILE} 里注册 <Composition>，"
            "再由 index.ts 调用 registerRoot。"
        )

    # 入口与 tsconfig 由模板统一提供，保证任何时候项目都能编译。
    template = RUNTIME_DIR / "template"
    entry_source = template / ENTRY_FILE
    if entry_source.exists():
        # 模板里写的是 './Root'，但 agent 常把 Root.tsx 放进 src/ 或 components/。
        # 直接把 import 改到真实位置——写死 './Root' 会报
        # "Can't resolve './Root'"，一次完整渲染白跑 35 秒。
        spec = "./" + root_rel.with_suffix("").as_posix()
        entry_text = entry_source.read_text(encoding="utf-8").replace(
            "from './Root'", f"from '{spec}'"
        )
        (workdir / ENTRY_FILE).write_text(entry_text, encoding="utf-8")
    tsconfig = template / "tsconfig.json"
    if tsconfig.exists():
        (workdir / "tsconfig.json").write_text(
            tsconfig.read_text(encoding="utf-8"), encoding="utf-8"
        )

    # 模板的 public/ 原样带进这次的项目：Remotion 约定 entryPoint 同级 public 就是
    # 静态资源根，`staticFile('x.wav')` 会从这儿取。人声旁白（media.synthesize_voice）
    # 就落在模板 public 里——音频由渲染器自己 serve，同源、不走网络，比让
    # `<Audio src="http://...">` 跨域去取可靠得多（实测跨域时 Remotion 静默丢音轨，
    # 渲出来的 mp4 一条 audio stream 都没有）。
    public_src = template / "public"
    if public_src.is_dir():
        shutil.copytree(public_src, workdir / "public", dirs_exist_ok=True)
    _copy_public_assets(assets, workdir)


def _run_node(payload: dict[str, Any], timeout_sec: int) -> dict[str, Any]:
    """调 Node 渲染脚本，读回 JSON 结果。"""
    ready, reason = runtime_ready()
    if not ready:
        raise RenderError(reason)

    node = node_executable()
    try:
        completed = run_with_tree_kill(  # noqa: S603 - 固定命令、固定 cwd
            [node, RENDER_SCRIPT],
            input=json.dumps(payload, ensure_ascii=False),
            cwd=str(RUNTIME_DIR),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_sec,
        )
    except subprocess.TimeoutExpired as exc:
        raise RenderError(
            f"渲染超过 {timeout_sec} 秒还没结束，已中止。先保持同一套画面和场景重试"
            "（首次打包/编译可能较慢），单帧可调大 timeout_sec 或换到场景中段帧；"
            "不要删减画面层次、改走简化模板或图片轮播。"
        ) from exc
    except OSError as exc:
        raise RenderError(f"起不来渲染进程：{exc}") from exc

    stdout = (completed.stdout or "").strip()
    if not stdout:
        tail = (completed.stderr or "").strip().splitlines()[-6:]
        message = "渲染进程没有回话。" + ("\n" + "\n".join(tail) if tail else "")
        transient = bool(_TRANSIENT_ERROR_RE.search(message)) or bool(
            _TRANSIENT_ERROR_RE.search(completed.stderr or "")
        )
        raise RenderError(message, transient=transient)

    # stdout 只有协议内容；万一混进了别的东西，取最后一行 JSON。
    payload_text = stdout
    if not payload_text.startswith("{"):
        for line in reversed(stdout.splitlines()):
            if line.strip().startswith("{"):
                payload_text = line.strip()
                break
    try:
        result = json.loads(payload_text)
    except json.JSONDecodeError as exc:
        raise RenderError(f"渲染结果读不懂：{payload_text[:200]}") from exc

    if not result.get("ok"):
        message = str(result.get("error") or "渲染失败，原因不明")
        transient = bool(result.get("transient")) or bool(_TRANSIENT_ERROR_RE.search(message))
        raise RenderError(message, transient=transient)
    return result


def render_composition(
    files: list[dict[str, Any]],
    *,
    output_path: Path,
    composition_id: str = "",
    codec: str = "h264",
    props: dict[str, Any] | None = None,
    still: bool = False,
    frame: int = 0,
    width: int | None = None,
    height: int | None = None,
    fps: int | None = None,
    timeout_sec: int = 300,
    assets: list[dict[str, Any]] | None = None,
) -> RenderResult:
    """把一组源码渲染成视频文件。产物落在 `output_path`。

    失败一律抛 `RenderError`，消息是给用户看的，别再包一层。
    """
    timeout_sec = max(30, min(int(timeout_sec or 300), _MAX_TIMEOUT_SEC))
    max_attempts = 1 + max(0, _STILL_AUTO_RETRIES if still else _RENDER_AUTO_RETRIES)
    last_error: RenderError | None = None
    for attempt in range(1, max_attempts + 1):
        workdir = RUNTIME_DIR / "tmp" / uuid.uuid4().hex[:12]
        try:
            _write_project(files, workdir, assets=assets)
            payload: dict[str, Any] = {
                "project_dir": str(workdir),
                "output": str(output_path),
                "codec": codec,
                "props": props or {},
                "still": still,
                "frame": max(0, int(frame or 0)),
                "timeout_sec": timeout_sec,
            }
            if composition_id:
                payload["composition_id"] = composition_id
            if width:
                payload["width"] = int(width)
            if height:
                payload["height"] = int(height)
            if fps:
                payload["fps"] = int(fps)

            try:
                result = _run_node(payload, timeout_sec)
            except RenderError as exc:
                last_error = exc
                if not exc.transient and _TRANSIENT_ERROR_RE.search(str(exc)):
                    exc.transient = True
                if exc.transient and attempt < max_attempts:
                    # 清掉半成品，换一个全新的临时目录重跑同一份源码。
                    try:
                        output_path.unlink(missing_ok=True)
                    except OSError:
                        pass
                    if _RETRY_DELAY_SEC > 0:
                        time.sleep(_RETRY_DELAY_SEC * attempt)
                    continue
                raise
            return RenderResult(
                output_path=output_path,
                composition_id=str(result.get("composition_id") or composition_id or ""),
                width=int(result.get("width") or width or 0),
                height=int(result.get("height") or height or 0),
                fps=int(result.get("fps") or fps or 0),
                duration_in_frames=int(result.get("duration_in_frames") or 0),
                elapsed_ms=int(result.get("elapsed_ms") or 0),
                available=list(result.get("available") or []),
                attempts=attempt,
            )
        finally:
            shutil.rmtree(workdir, ignore_errors=True)
    raise last_error or RenderError("渲染失败，原因不明")


def list_compositions(
    files: list[dict[str, Any]],
    *,
    timeout_sec: int = 180,
    assets: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """只打包不渲染，列出这个项目里有哪些合成。

    agent 不知道合成 id 时先问这个，比渲一遍再看报错快得多。

    返回每项含 `id / width / height / fps / duration_in_frames`——调用方
    （`media.list_compositions`）要拿尺寸和时长做摘要，只给 id 的话模型还得
    再猜一次，等于这趟白跑。老版本 render.mjs 会返回纯字符串数组，这里兼容。
    """
    timeout_sec = max(30, min(int(timeout_sec or 180), _MAX_TIMEOUT_SEC))
    workdir = RUNTIME_DIR / "tmp" / uuid.uuid4().hex[:12]
    try:
        _write_project(files, workdir, assets=assets)
        payload = {
            "project_dir": str(workdir),
            "output": str(workdir / "__probe__.png"),
            "still": True,
            "timeout_sec": timeout_sec,
            "probe_only": True,
        }
        result = _run_node(payload, timeout_sec)
        found: list[dict[str, Any]] = []
        for item in result.get("available") or []:
            if isinstance(item, dict):
                found.append(dict(item))
            elif isinstance(item, str) and item:
                found.append({"id": item})
        return found
    except RenderError:
        raise
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def content_type_for(path: Path) -> str:
    return _CONTENT_TYPES.get(path.suffix.lower(), "application/octet-stream")
