"""用 Remotion 渲染视频：`media.render_video` 与 `media.list_compositions`。

和 `media.edit_video`（ffmpeg 裁剪调色）的分工：
- `media.edit_video` 处理**已有视频**的裁剪、转场、滤镜、水印；
- `media.render_video` **从代码生成**视频：动效、字幕、图表、音频轨、片头片尾。

写合成的 React/TSX，由 Remotion 渲染成 mp4。源码直接以文件数组传进来，
不用先在磁盘上落文件。
"""

from __future__ import annotations

import ast
import hashlib
import json
import re
from pathlib import Path
from typing import Any

from ...domain.enums import ArtifactType
from ..spec import EFFECT_OUTPUT, ToolContext, tool

# `services.media_render` 只能在函数里导入：services 包在加载时会拉起
# agents（run_service → engine_protocol → tools），而本模块正是 tools 的一员，
# 在模块顶层导入 services 会绕成循环依赖。

#: 产物文件名里不能有的字符（Windows 文件名限制）。
_BAD_CHARS = '<>:"/\\|?*'


def _safe_name(raw: str, fallback: str) -> str:
    name = (raw or "").strip()
    for char in _BAD_CHARS:
        name = name.replace(char, "_")
    name = name.strip(" .")
    if not name:
        return fallback
    return name[:120]


def _parse_files(raw: Any) -> list[dict[str, Any]]:
    """files 允许两种写法：JSON 字符串或已经解析好的列表。"""
    from ...services.media_render import RenderError

    if raw is None:
        return []
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return []
        try:
            raw = json.loads(text)
        except json.JSONDecodeError as exc:
            raise RenderError(
                f"files 不是合法 JSON：{exc}。"
                "应形如 [{\"path\":\"Root.tsx\",\"content\":\"...\"}]"
            ) from exc
    if not isinstance(raw, list):
        raise RenderError("files 应是数组，每项含 path 与 content")
    files: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            raise RenderError("files 里每一项都要是对象，含 path 与 content")
        path = str(item.get("path") or "").strip()
        content = item.get("content")
        if content is None:
            content = ""
        files.append({"path": path, "content": str(content)})
    return files


@tool(
    "media.render_video",
    "用 Remotion 把 React 代码渲染成视频（mp4）。"
    "适合做动效、字幕条、图表动画、数据可视化视频、演示动画、片头片尾；"
    "裁剪已有视频、调色、加水印这类处理请用 media.edit_video。"
    "files 传源码文件数组，每项含 path（项目内相对路径）与 content，"
    "必须包含 Root.tsx（里面用 <Composition> 注册合成），"
    "其他组件文件按 import 关系一并传入。"
    "composition_id 不填则渲染项目里的第一个合成；"
    "返回值里的 available 会列出这个项目全部合成（id/尺寸/帧率/时长），"
    "id 写错时错误信息里也会列出可用 id，所以不必为了「先确认有哪些合成」多调一次 "
    "media.list_compositions。"
    "width/height/fps 不填则用合成自己的设置。props 会作为 inputProps 传给合成。"
    "想看画面就 still=True 出 PNG，几秒就好，不用渲整片；"
    "**still 时要传 frame**：视频第 0 帧通常还在入场前（透明度 0、元素没到位），"
    "渲出来是空画面。要看成品就把 frame 设成时长的一半（20 秒 600 帧就传 300）。"
    "渲染要几十秒到几分钟，属正常。",
    risk="high",
    effect=lambda _args: EFFECT_OUTPUT,
)
def render_video(
    ctx: ToolContext,
    files: Any = None,
    composition_id: str = "",
    codec: str = "h264",
    props: Any = None,
    width: int = 0,
    height: int = 0,
    fps: int = 0,
    output_name: str = "",
    still: bool = False,
    frame: int = 0,
    timeout_sec: int = 300,
) -> dict[str, Any]:
    from ...services.media_render import (
        RenderError,
        content_type_for,
        render_composition,
        runtime_ready,
    )

    ready, reason = runtime_ready()
    if not ready:
        return {
            "ok": False,
            "code": "runtime_not_ready",
            "error": reason,
            "_summary": "视频渲染运行时还没装好",
        }

    try:
        parsed_files = _parse_files(files)
        if not parsed_files:
            return {
                "ok": False,
                "code": "no_files",
                "error": "没给源码。files 至少要含一个 Root.tsx。",
                "_summary": "没有可渲染的源码",
            }

        if isinstance(props, str):
            try:
                props = json.loads(props) if props.strip() else {}
            except json.JSONDecodeError:
                props = {}
        if not isinstance(props, dict):
            props = {}

        suffix = ".png" if still else (".webm" if codec == "vp8" else ".mp4")
        default_name = f"渲染成片{suffix}"
        name = _safe_name(output_name, default_name)
        if not name.lower().endswith(suffix):
            name = f"{Path(name).stem}{suffix}"
        target = ctx.storage.new_artifact_path(name)

        result = render_composition(
            parsed_files,
            output_path=target,
            composition_id=composition_id.strip(),
            codec=codec if codec in {"h264", "vp8", "vp9", "prores", "gif"} else "h264",
            props=props,
            still=bool(still),
            frame=int(frame or 0),
            width=int(width) if width else None,
            height=int(height) if height else None,
            fps=int(fps) if fps else None,
            timeout_sec=int(timeout_sec or 300),
        )
    except RenderError as exc:
        return {
            "ok": False,
            "code": "render_failed",
            "error": str(exc),
            "_summary": f"渲染没成功：{str(exc)[:120]}",
        }

    from .media import _save_artifact

    artifact = _save_artifact(
        ctx,
        path=result.output_path,
        artifact_type=ArtifactType.IMAGE if still else ArtifactType.VIDEO,
        filename=result.output_path.name,
        content_type=content_type_for(result.output_path),
        extra={
            "composition_id": result.composition_id,
            "width": result.width,
            "height": result.height,
            "fps": result.fps,
            "duration_in_frames": result.duration_in_frames,
            "engine": "remotion",
        },
    )

    if still:
        summary = f"已渲染出静帧 {result.output_path.name}"
    else:
        summary = (
            f"已渲染出 {result.duration_sec:.1f} 秒视频 {result.output_path.name}"
            f"（{result.width}×{result.height}）"
        )
    return {
        "ok": True,
        "artifact_id": artifact.id,
        "filename": result.output_path.name,
        "path": str(result.output_path),
        "composition_id": result.composition_id,
        "width": result.width,
        "height": result.height,
        "fps": result.fps,
        "duration_sec": result.duration_sec,
        "elapsed_ms": result.elapsed_ms,
        # 顺手把项目里的合成清单带回去：模型常常为了「先确认有哪些合成」多调一次
        # `media.list_compositions`，而那一次要把整份 files 再输出一遍（实测 3,047
        # 字符 ≈ 一次完整思考的量）。渲染本身已经跑过 `getCompositions()`，这里
        # 零成本复用，模型渲完就知道全貌，不必回头再问。
        "available": result.available,
        "_summary": summary,
    }


#: `<Composition ... />` 标签。属性之间可能换行、可能用单双引号或花括号。
_COMPOSITION_TAG = re.compile(r"<Composition\b([^>]*?)/?>", re.S)
_ATTRIBUTE = re.compile(r"([A-Za-z_][\w-]*)\s*=\s*(\"([^\"]*)\"|'([^']*)'|\{([^{}]*)\})")
#: 属性值里只允许数字和四则运算：`durationInFrames={fps * 20}` 这类写法很常见。
_NUMERIC_EXPR = re.compile(r"^[0-9+\-*/().\s]+$")


def _strip_js_comments(code: str) -> str:
    """去掉 // 与 /* */ 注释。

    注释里常留着被砍掉的 `<Composition>`，不剔掉会把已经不存在的合成报出来，
    模型照着渲染就会发现合成不存在，白跑一次。
    """
    code = re.sub(r"/\*.*?\*/", "", code, flags=re.S)
    return re.sub(r"//[^\n]*", "", code)


def _eval_numeric(node: Any) -> float:
    """只解释数字字面量与四则运算的 AST，不使用 eval。"""
    if isinstance(node, ast.Expression):
        return _eval_numeric(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        value = _eval_numeric(node.operand)
        return value if isinstance(node.op, ast.UAdd) else -value
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
        left = _eval_numeric(node.left)
        right = _eval_numeric(node.right)
        if isinstance(node.op, ast.Add):
            result = left + right
        elif isinstance(node.op, ast.Sub):
            result = left - right
        elif isinstance(node.op, ast.Mult):
            result = left * right
        else:
            if right == 0:
                raise ValueError("division by zero")
            result = left / right
        if abs(result) > 1e9:
            raise ValueError("numeric overflow")
        return result
    raise ValueError("unsupported expression")


def _number(raw: str) -> int | None:
    """把属性值读成整数；`30 * 20` 这种简单算式也算得出来。"""
    text = str(raw or "").strip()
    if not text:
        return None
    try:
        return int(float(text))
    except ValueError:
        pass
    if not _NUMERIC_EXPR.match(text) or len(text) > 80:
        return None
    try:
        value = _eval_numeric(ast.parse(text, mode="eval"))
    except (SyntaxError, ValueError, OverflowError):
        return None
    return int(value) if isinstance(value, (int, float)) else None


def _compositions_from_source(files: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """直接从源码里读 `<Composition>` 标签，不打包。

    打包一次 30 秒起（写临时项目 + esbuild + 载入 React），而合成信息本来就
    明明白白写在标签属性里。模型按技能骨架写 Root.tsx 时，这里毫秒级出结果。
    只有解析不到（合成是 map 出来的、或注册在别的文件里）才退回打包。
    """
    for item in files:
        path = str(item.get("path") or "")
        if not path.endswith((".tsx", ".jsx", ".ts", ".js")):
            continue
        code = _strip_js_comments(str(item.get("content") or ""))
        found: list[dict[str, Any]] = []
        for tag in _COMPOSITION_TAG.finditer(code):
            # 每个属性记下「是引号里的字面量，还是花括号里的表达式」。
            # `id={spec.id}` 只能读出字符串 "spec.id"，拿它当合成名去渲染必然报错，
            # 这种标签整条跳过，让下面退回打包。
            attrs: dict[str, tuple[str, bool]] = {}
            for attr in _ATTRIBUTE.finditer(tag.group(1)):
                name = attr.group(1)
                if attr.group(3) is not None:
                    attrs[name] = (attr.group(3), True)
                elif attr.group(4) is not None:
                    attrs[name] = (attr.group(4), True)
                else:
                    inner = str(attr.group(5) or "").strip()
                    if len(inner) >= 2 and inner[0] in ("\"", "'") and inner[-1] == inner[0]:
                        attrs[name] = (inner[1:-1], True)
                    else:
                        attrs[name] = (inner, False)
            composition_id, is_literal = attrs.get("id", ("", False))
            composition_id = composition_id.strip()
            if not composition_id or not is_literal:
                continue
            found.append(
                {
                    "id": composition_id,
                    "width": _number(attrs.get("width", ("", False))[0]),
                    "height": _number(attrs.get("height", ("", False))[0]),
                    "fps": _number(attrs.get("fps", ("", False))[0]),
                    "duration_in_frames": _number(attrs.get("durationInFrames", ("", False))[0]),
                }
            )
        if found:
            return found
    return []


def _files_fingerprint(files: list[dict[str, Any]]) -> str:
    """源码指纹：排序后的 `path:sha1` 拼接。任何一份内容变了指纹就变。"""
    digest = hashlib.sha1()
    for item in sorted(files, key=lambda entry: str(entry.get("path") or "")):
        digest.update(str(item.get("path") or "").encode("utf-8", "replace"))
        digest.update(b"\0")
        digest.update(str(item.get("content") or "").encode("utf-8", "replace"))
        digest.update(b"\1")
    return digest.hexdigest()[:20]


def _describe(compositions: list[dict[str, Any]]) -> str:
    """给模型看的一行摘要：id + 尺寸 + 秒数，让它不用再猜。"""
    parts: list[str] = []
    for item in compositions:
        text = str(item.get("id") or "?")
        width, height = item.get("width"), item.get("height")
        if width and height:
            text += f" {width}×{height}"
        fps, frames = item.get("fps"), item.get("duration_in_frames")
        if fps and frames:
            text += f" {fps}fps/{frames / fps:.1f}s"
        elif frames:
            text += f" {frames}帧"
        parts.append(text)
    return "、".join(parts) if parts else "（无）"


@tool(
    "media.list_compositions",
    "只打包不渲染，列出一个 Remotion 项目里注册了哪些合成（id、尺寸、帧率、时长）。"
    "**多数情况不用调**：media.render_video 的返回值里已经带 available（全部合成的四元组），"
    "id 写错时错误信息也会列出可用 id。只有在「还没渲染、只想先看看源码里注册了几个合成」"
    "时才调它——它同样要把整份 files 传一遍，能省则省。"
    "合成是直接写在 <Composition> 标签里的就从源码读，秒回；"
    "只有读不出来才真的打包，几十分钟起步的那种慢只在那一支上出现。",
    risk="low",
)
def list_project_compositions(ctx: ToolContext, files: Any = None) -> dict[str, Any]:
    from ...services.media_render import RenderError, list_compositions

    try:
        parsed_files = _parse_files(files)
        if not parsed_files:
            return {
                "ok": False,
                "code": "no_files",
                "error": "没给源码。files 至少要含一个 Root.tsx。",
                "_summary": "没有可检查的源码",
            }

        # 第一档：直接读源码里的 <Composition>，不写盘不打包。
        static = _compositions_from_source(parsed_files)
        if static:
            payload = {
                "ok": True,
                "compositions": static,
                "source": "source",
                "_summary": f"从源码读到 {len(static)} 个合成：{_describe(static)}",
            }
            return payload

        # 第二档：同一份源码本轮探过了，直接复用。
        fingerprint = _files_fingerprint(parsed_files)
        cached = ctx.compose_probes.get(fingerprint)
        if cached is not None:
            return {
                "ok": True,
                "compositions": cached,
                "source": "cache",
                "_summary": (
                    f"这份源码本轮已经探过，直接复用：{_describe(cached)}"
                    "（改了源码再探，指纹会变）"
                ),
            }

        # 第三档：真打包。慢，但保准。
        ready, reason = runtime_ready()
        if not ready:
            return {
                "ok": False,
                "code": "runtime_not_ready",
                "error": reason,
                "_summary": "视频渲染运行时还没装好",
            }
        found = list_compositions(parsed_files)
        ctx.compose_probes[fingerprint] = found
        return {
            "ok": True,
            "compositions": found,
            "source": "bundle",
            "_summary": f"打包后读到 {len(found)} 个合成：{_describe(found)}",
        }
    except RenderError as exc:
        return {
            "ok": False,
            "code": "render_failed",
            "error": str(exc),
            "_summary": f"项目检查失败：{str(exc)[:120]}",
        }
