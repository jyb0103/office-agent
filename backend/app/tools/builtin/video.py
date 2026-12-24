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
import math
import os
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


#: 是否需要真实画面素材由连续特征动态判断（风格排版密度低、画幅竖屏或节奏偏快时
#: 更依赖真实画面），不再维护固定片型/风格白名单；用户显式声明纯文字时放行。
def _expects_footage(template: str, spec: dict[str, Any]) -> bool:
    """这支片子是否更依赖真实画面素材（动态特征判断，不按固定名称列表）。"""
    from ...services.video_templates import _template_meta, resolve_style_dna

    if spec.get("text_only") is True:
        return False
    meta = _template_meta(str(spec.get("template") or template or "").strip())
    style_text = str(spec.get("style_id") or spec.get("style") or meta.get("style") or "")
    dna = resolve_style_dna(style_text) or {}
    raw_tokens = spec.get("style_tokens")
    tokens = raw_tokens if isinstance(raw_tokens, dict) and raw_tokens else (
        dna.get("tokens") if isinstance(dna.get("tokens"), dict) else {}
    )
    try:
        type_led = float(tokens.get("type_led") or 0.12)
        pace = float(meta.get("pace") or 1.0)
        aspect = str(spec.get("aspect") or meta.get("aspect") or "16:9")
    except (TypeError, ValueError):
        type_led, pace, aspect = 0.12, 1.0, "16:9"
    # 排版/文字驱动特征越强，纯文字越成立；竖屏或快节奏更依赖真实画面。
    typographic = type_led >= 0.55 or (type_led >= 0.28 and pace >= 1.05)
    if typographic:
        return False
    return aspect == "9:16" or pace <= 1.0

def _env_int(name: str, default: int, minimum: int, maximum: int) -> int:
    raw = os.environ.get(name, "").strip()
    try:
        value = int(raw)
    except ValueError:
        return default
    return max(minimum, min(maximum, value))


#: 同一轮里模板渲染连续失败到这个次数，工具直接熔断，不再让模型一次次重试。
#: 2026-12-18 实测：素材路径解析有 bug 时，模型连调 6 次 create_video，其中一次
#: still 渲染干等 300 秒才超时，整轮卡了 8 分钟。渲染失败多半不是改几个字就能好，
#: 连续两次失败后就该停手，把错误如实告诉用户。
MAX_RENDER_FAILURES = _env_int("OA_VIDEO_TEMPLATE_MAX_FAILURES", 2, 1, 5)
#: still（单帧 PNG）渲染的超时上限（秒）。R125：120 秒在复杂片上误杀，
#: 曾经把模型推向“把动画做简单些”；放宽到 240 秒并允许环境变量覆盖。
_STILL_MAX_TIMEOUT_SEC = _env_int("OA_VIDEO_STILL_TIMEOUT_SEC", 240, 30, 900)
#: timeout_sec 参数上限，与 media_render 服务端的 clamp 对齐。
_MAX_RENDER_TIMEOUT_SEC = _env_int("OA_VIDEO_MAX_TIMEOUT_SEC", 1800, 60, 7200)
#: 未显式传 timeout_sec 时的默认值。R126：默认并发降为 2 且关闭并行编码后，
#: 68 秒 1080p 整片约 3–6 分钟；旧默认 300 秒会误杀，静帧旧默认 90 秒也偏紧。
_DEFAULT_STILL_TIMEOUT_SEC = _env_int("OA_VIDEO_STILL_DEFAULT_TIMEOUT_SEC", 180, 30, 900)
_DEFAULT_RENDER_TIMEOUT_SEC = _env_int("OA_VIDEO_DEFAULT_TIMEOUT_SEC", 900, 60, 1800)
#: 原创 Remotion 路线本轮累计失败上限、同一错误签名连续失败上限。
MAX_CUSTOM_RENDER_FAILURES = _env_int("OA_VIDEO_CUSTOM_MAX_FAILURES", 6, 2, 30)
MAX_SAME_ERROR_STREAK = _env_int("OA_VIDEO_SAME_ERROR_STREAK", 2, 1, 6)

_CUSTOM_ROUTE_REPAIR_HINT = (
    "只按 error/errors 修改对应源码或参数，保留现有 motion-kit 构图、场景层次和时长；"
    "不要改用 media.create_video 模板、图片轮播、静态文档或删减动画来交差；"
    "修不了就如实说明卡在哪一步。"
)


def _render_error_signature(code: str, error: str) -> str:
    text = re.sub(r"\s+", " ", str(error or "")).strip().lower()
    text = re.sub(r"\d+", "#", text)
    return f"{code}:{text[:160]}"


def _files_fingerprint(files: list[dict[str, Any]]) -> str:
    digest = hashlib.sha256()
    for item in sorted(files, key=lambda x: str(x.get("path") or "")):
        digest.update(str(item.get("path") or "").encode("utf-8"))
        digest.update(b"\0")
        digest.update(str(item.get("content") or "").encode("utf-8"))
        digest.update(b"\0")
    return digest.hexdigest()[:16]


def _note_custom_route_started(ctx: ToolContext) -> None:
    setattr(ctx, "video_custom_route_active", True)
    setattr(ctx, "video_custom_completed", False)


def _note_custom_failure(
    ctx: ToolContext, code: str, error: str, source_fingerprint: str
) -> dict[str, Any]:
    """记录原创路线失败，返回给模型的结构化状态。

    `stop_retrying` 只表示“这份源码/这个错误别再原样重试”，不是让模型放弃
    原创路线：改源码后签名变化仍可继续渲染同一项目。
    """
    total = int(getattr(ctx, "video_custom_render_failures", 0) or 0) + 1
    setattr(ctx, "video_custom_render_failures", total)
    setattr(ctx, "video_custom_route_active", True)
    sig = _render_error_signature(code, error)
    previous = str(getattr(ctx, "video_custom_error_signature", "") or "")
    streak = int(getattr(ctx, "video_custom_error_streak", 0) or 0)
    streak = streak + 1 if sig and sig == previous else 1
    setattr(ctx, "video_custom_error_signature", sig)
    setattr(ctx, "video_custom_error_streak", streak)
    setattr(ctx, "video_custom_failed_fingerprint", source_fingerprint)
    return {
        "consecutive_failures": total,
        "same_error_streak": streak,
        "stop_retrying": streak >= MAX_SAME_ERROR_STREAK or total >= MAX_CUSTOM_RENDER_FAILURES,
        "retry_same_route": True,
        "repair_hint": _CUSTOM_ROUTE_REPAIR_HINT,
    }


def _note_custom_success(ctx: ToolContext, *, final: bool) -> None:
    setattr(ctx, "video_custom_error_signature", "")
    setattr(ctx, "video_custom_error_streak", 0)
    setattr(ctx, "video_custom_failed_fingerprint", "")
    if final:
        setattr(ctx, "video_custom_completed", True)
        setattr(ctx, "video_custom_route_active", False)


def _render_failure_count(ctx: ToolContext) -> int:
    return int(getattr(ctx, "video_render_failures", 0) or 0)


def _note_render_failure(ctx: ToolContext) -> int:
    count = _render_failure_count(ctx) + 1
    setattr(ctx, "video_render_failures", count)
    return count


def _note_render_success(ctx: ToolContext) -> None:
    if _render_failure_count(ctx):
        setattr(ctx, "video_render_failures", 0)


def _circuit_open_result(ctx: ToolContext) -> dict[str, Any] | None:
    """连续渲染失败已达上限：返回熔断结果，否则 None。"""
    count = _render_failure_count(ctx)
    if count < MAX_RENDER_FAILURES:
        return None
    return {
        "ok": False,
        "code": "render_circuit_open",
        "error": (
            f"本轮模板渲染已经连续失败 {count} 次，已停止继续在模板引擎上换参数重试。"
            "不要再调用 media.create_video（也不要换更弱的静态/图片轮播方案凑合）；"
            "如果用户要的是原创宣传片/动态图形，可改走质量更高的 media.render_video "
            "从零写 TSX（这是升级路线，不算降级）；否则把失败原因（上面工具返回的 error）"
            "原样告诉用户，说明卡在哪一步、需要用户怎么配合，然后结束本轮。"
        ),
        "_summary": f"视频渲染连续失败 {count} 次，已熔断，停止重试",
    }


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


def _parse_assets_arg(raw: Any) -> list[tuple[str, str]]:
    """解析 assets 参数：支持 JSON 字符串 / dict / `[{name, source}]` 数组。"""
    if raw is None or raw == "":
        return []
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return []
        try:
            raw = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"assets 不是合法 JSON：{exc}") from exc
    pairs: list[tuple[str, str]] = []
    if isinstance(raw, dict):
        for name, source in raw.items():
            if str(name).strip() and str(source).strip():
                pairs.append((str(name).strip(), str(source).strip()))
    elif isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                raise ValueError("assets 数组每项需要是 {name, source}")
            name = str(item.get("name") or item.get("path") or "").strip()
            source = str(item.get("source") or item.get("ref") or "").strip()
            if name and source:
                pairs.append((name, source))
    else:
        raise ValueError("assets 需要是对象（名称→会话素材）或数组")
    return pairs


def _strict_int_arg(raw: Any, *, default: int, minimum: int, maximum: int, field: str) -> int:
    """工具参数里的整数解析：空值用默认；接受数字字符串/小数；非法值抛出可读中文错误。"""
    if raw is None or raw == "":
        return default
    if isinstance(raw, bool):
        raise ValueError(f"{field} 需要整数，不能是布尔值")
    text = str(raw).strip()
    try:
        number = float(text)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} 需要数字，收到：{text[:40]}") from exc
    if not math.isfinite(number):
        raise ValueError(f"{field} 不能是无穷大或 NaN")
    return max(minimum, min(maximum, int(number)))


def _truthy_flag(raw: Any) -> bool:
    """解析 kit 这类开关：兼容 true / \"true\" / \"1\" / \"motion\"。"""
    if isinstance(raw, bool):
        return raw
    if raw is None:
        return False
    return str(raw).strip().lower() in {"1", "true", "yes", "on", "motion", "kit"}


def _cleanup_failed_output(path: Path) -> None:
    """渲染失败时删掉预分配路径上的半成品/空文件，避免残留进产物目录。"""
    try:
        if path.is_file():
            path.unlink()
    except OSError:
        pass


def _register_candidate(
    candidates: dict[str, Path],
    ambiguous: dict[str, list[Path]],
    name: str,
    path: Path,
) -> None:
    key = str(name or "").strip()
    if not key:
        return
    try:
        resolved = path.resolve()
    except OSError:
        resolved = path
    aliases = [key]
    stem = Path(key).stem
    if stem and stem != key:
        aliases.append(stem)
    for alias in aliases:
        existing = candidates.get(alias)
        if existing is None:
            candidates[alias] = path
            continue
        try:
            same = existing.resolve() == resolved
        except OSError:
            same = existing == path
        if same:
            continue
        bucket = ambiguous.setdefault(alias, [existing])
        if all(item.resolve() != resolved for item in bucket if item.exists()):
            bucket.append(path)


def _media_candidates(ctx: ToolContext) -> tuple[dict[str, Path], dict[str, list[Path]]]:
    """当前会话可用素材：上传 + 图片/视频/音频产物 + 本轮 TTS 音频。

    返回 `(candidates, ambiguous)`；同名或同 stem 指向不同文件时记入
    `ambiguous`，解析时明确报错，不再静默取第一个。
    """
    from ...domain.enums import ArtifactType
    from ...domain.media import KIND_AUDIO, KIND_IMAGE, KIND_VIDEO, media_kind

    candidates: dict[str, Path] = {}
    ambiguous: dict[str, list[Path]] = {}

    for upload in ctx.uploads:
        path = Path(str(getattr(upload, "path", "") or ""))
        if not path.is_file():
            continue
        ext = str(getattr(upload, "ext", "") or path.suffix.lstrip(".")).lower()
        if media_kind(ext) not in (KIND_IMAGE, KIND_VIDEO, KIND_AUDIO):
            continue
        filename = str(getattr(upload, "filename", "") or path.name)
        _register_candidate(candidates, ambiguous, filename, path)
        artifact_id = str(getattr(upload, "artifact_id", "") or "")
        if artifact_id:
            candidates.setdefault(artifact_id, path)
    for raw_path in getattr(ctx, "audio_outputs", None) or []:
        path = Path(str(raw_path or ""))
        if path.is_file() and media_kind(path.suffix.lstrip(".").lower()) == KIND_AUDIO:
            _register_candidate(candidates, ambiguous, path.name, path)
    try:
        artifacts = ctx.artifacts.list(thread_id=ctx.thread_id, limit=200)
    except Exception:
        artifacts = []
    for artifact in artifacts:
        path = Path(str(artifact.path or ""))
        if not path.is_file():
            continue
        ext = path.suffix.lstrip(".").lower()
        kind = media_kind(ext)
        if artifact.type not in (ArtifactType.IMAGE.value, ArtifactType.VIDEO.value) and kind not in (
            KIND_IMAGE,
            KIND_VIDEO,
            KIND_AUDIO,
        ):
            continue
        _register_candidate(candidates, ambiguous, str(artifact.filename or path.name), path)
        candidates.setdefault(str(artifact.id), path)
    return candidates, ambiguous


def _resolve_media_source(
    candidates: dict[str, Path], ambiguous: dict[str, list[Path]], ref: str
) -> Path | None:
    wanted = str(ref or "").strip()
    if not wanted:
        return None
    if wanted in ambiguous:
        names = "、".join(sorted({path.name for path in ambiguous[wanted]}))
        raise ValueError(f"素材「{wanted}」存在多个同名文件（{names}），请改用完整文件名或 artifact_id")
    if wanted in candidates:
        return candidates[wanted]
    for key in (Path(wanted).name, Path(wanted).stem):
        if key in ambiguous:
            names = "、".join(sorted({path.name for path in ambiguous[key]}))
            raise ValueError(f"素材「{wanted}」存在多个同名文件（{names}），请改用完整文件名或 artifact_id")
        if key in candidates:
            return candidates[key]
    return None


def _safe_asset_name(key: str, source: Path) -> str:
    """把模型给的别名规整成 assets/ 下的安全文件名，并保留来源扩展名。"""
    cleaned = Path(str(key or "").replace("\\", "/")).name.strip().strip(".")
    if cleaned.startswith("assets/"):
        cleaned = cleaned[len("assets/") :]
    cleaned = re.sub(r"[^\w.\-\u4e00-\u9fff]+", "_", cleaned, flags=re.UNICODE).strip("._") or "asset"
    suffix = source.suffix.lower() or ".bin"
    if not Path(cleaned).suffix:
        cleaned = f"{cleaned}{suffix}"
    elif Path(cleaned).suffix.lower() != suffix:
        # 目标名和后缀不一致时统一改成来源后缀，防止浏览器按错误 MIME 解码
        cleaned = f"{Path(cleaned).stem}{suffix}"
    return cleaned[:80]


def _resolve_explicit_assets(
    ctx: ToolContext, raw_assets: Any
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """把调用方显式传的 assets 落成 {路径, 源文件}，并返回 public 相对路径映射。"""
    pairs = _parse_assets_arg(raw_assets)
    if not pairs:
        return [], {}
    candidates, ambiguous = _media_candidates(ctx)
    if not candidates:
        raise ValueError("当前会话没有可用的图片/视频/音频素材，请先上传")
    files: list[dict[str, Any]] = []
    mapping: dict[str, str] = {}
    used: set[str] = set()
    for index, (key, source_ref) in enumerate(pairs):
        source = _resolve_media_source(candidates, ambiguous, source_ref)
        if source is None:
            raise ValueError(
                f"素材「{source_ref}」不在当前会话里，可用：{'、'.join(sorted(set(p.name for p in candidates.values())))}"
            )
        clean_key = str(key).strip().replace("\\", "/")
        if clean_key.startswith("assets/"):
            clean_key = clean_key[len("assets/") :]
        name = _safe_asset_name(clean_key, source)
        if name in used:
            name = f"{Path(name).stem}_{index + 1}{Path(name).suffix}"
        used.add(name)
        public_path = f"assets/{name}"
        files.append({"path": public_path, "source": str(source)})
        mapping[str(key).strip()] = name
        mapping[source.name] = name
        mapping[source.stem] = name
    return files, mapping


def _prepare_template_assets(
    ctx: ToolContext, template_spec: dict[str, Any], raw_assets: Any
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """解析模板 spec 里引用的 asset / audio，并把 spec 改写成工程内文件名。

    引用优先级：
    1. `assets` 显式映射（别名或文件名 → 会话素材名 / artifact_id）；
    2. 直接写当前会话上传或产物的文件名 / 文件名去扩展名 / artifact_id。
    """
    candidates, ambiguous = _media_candidates(ctx)
    explicit: dict[str, str] = {}
    for key, source_ref in _parse_assets_arg(raw_assets):
        explicit[key] = source_ref
        explicit[Path(key).stem] = source_ref
    files: list[dict[str, Any]] = []
    manifest: list[dict[str, Any]] = []
    used_sources: dict[str, str] = {}
    used_names: set[str] = set()

    def resolve_ref(ref: str, index: int) -> tuple[str, str] | None:
        source_ref = explicit.get(ref) or explicit.get(Path(ref).stem) or ref
        source = _resolve_media_source(candidates, ambiguous, source_ref)
        if source is None:
            return None
        existing = used_sources.get(str(source))
        if existing:
            return existing, str(source)
        base_name = _safe_asset_name(Path(ref).name if Path(ref).suffix else ref, source)
        name = base_name
        if name in used_names:
            name = f"{Path(base_name).stem}_{index}{Path(base_name).suffix}"
        used_names.add(name)
        target = f"assets/{name}"
        files.append({"path": target, "source": str(source)})
        used_sources[str(source)] = name
        manifest.append(
            {
                "ref": ref,
                "source": source.name,
                "public_path": target,
            }
        )
        return name, str(source)

    missing: list[str] = []
    order = 0

    def resolve_slot(container: dict[str, Any], key: str, *, label: str) -> None:
        nonlocal order
        asset_ref = str(container.get(key) or "").strip()
        if not asset_ref:
            return
        order += 1
        resolved = resolve_ref(asset_ref, order)
        if resolved is None:
            missing.append(asset_ref)
            return
        container[key] = resolved[0]

    for scene in template_spec.get("scenes") or []:
        if not isinstance(scene, dict):
            continue
        resolve_slot(scene, "asset", label="scene")
        for clip in scene.get("clips") or []:
            if isinstance(clip, dict):
                resolve_slot(clip, "asset", label="montage")
        for side in ("left", "right"):
            panel = scene.get(side)
            if isinstance(panel, dict):
                resolve_slot(panel, "asset", label="split")

    audio_ref = str(template_spec.get("audio") or "").strip()
    if audio_ref:
        resolved = resolve_ref(audio_ref, len(template_spec.get("scenes") or []) + 1)
        if resolved is None:
            missing.append(audio_ref)
        else:
            template_spec["audio"] = resolved[0]

    if missing:
        available = "、".join(sorted(set(path.name for path in candidates.values()))) or "（无）"
        raise ValueError(
            f"分镜引用的素材找不到：{'、'.join(dict.fromkeys(missing))}。"
            f"请用 assets 参数建立映射，或直接填当前会话素材名。可用素材：{available}"
        )
    return files, manifest


def _auto_kit_wanted(files: list[dict[str, str]]) -> bool:
    """多文件长片（≥3 个脚本文件 + Root.tsx，时长≥16s 或已在用 SceneTrack/motion-kit）默认注入内置 motion-kit。"""
    if not files:
        return False
    scripts = [
        str(item.get("path") or "") for item in files
        if str(item.get("path") or "").lower().endswith((".tsx", ".ts", ".jsx", ".js"))
    ]
    if len(scripts) < 3:
        return False
    root = next((item for item in files if Path(str(item.get("path") or "")).name == "Root.tsx"), None)
    if root is None:
        return False
    root_body = str(root.get("content") or "")
    all_body = "\n".join(str(item.get("content") or "") for item in files)
    if "SceneTrack" in all_body or "sceneTrackDuration" in all_body or re.search(
        r"""from\s+['"](?:\./)+motion-kit(?:/[^'"]+)?['"]""", all_body
    ):
        return True
    match = re.search(r"durationInFrames\s*=\s*\{\s*(\d+)\s*\}|durationInFrames\s*=\s*(\d+)\b", root_body)
    return bool(match and int(match.group(1) or match.group(2)) >= 480)


@tool(
    "media.render_video",
    "用 Remotion 手写 React/TSX 代码逐帧渲染 mp4，是原创动画、动态图形宣传片与讲解片的主工具。"
    "**先按题材定风格再选工具**：品牌宣传片、知识讲解、儿童科普插画、像素风、手绘/水彩、动态图形、UI 产品演示、科学原理（曲线/粒子/光路/电路）、创意片头片尾等需要从零设计画面的，优先用本工具手写多文件 TSX（可做任意风格，不套模板）；"
    "只有写实/纪实/电影感实拍混剪（依赖多张真实照片/视频素材 + 剪辑模板）才用 media.create_video。"
    "**宣传片/讲解片按 R115 标准做**：Root.tsx 只排时间线（推荐直接用 motion-kit 的 SceneTrack 串场，自动重叠 10 帧做真交叉淡化，不写自淡到 0 的 Fade）；默认 kit=True 用内置 motion-kit 作为共享主题/背景/粒子/顶栏/进度条/场景组件，不要另写只有背景+淡入的简化 kit.tsx，每场景独立 scene_*.tsx；先按场景拆 5–9 句口语旁白，用 media.synthesize_voice（默认 female 晓晓或 male 云希，rate -2～0）拿真实 seconds，再定场景边界、总帧数与每句起点；"
    "**节奏不能停**：每场 6–9 秒要把 2–4 个信息层分散到 15%–75% 时长逐层出现（主标题→图形/副标→旁白每提一个要点亮一条→末尾全亮/定版），旁白后半段必须有对应画面动作，禁止开头 1.5 秒全亮完再定格 5 秒；"
    "文字只做一次性 opacity 淡入 + ≤24px 轻微上浮/缩放（clamp 锁死），禁止 spring 弹跳、逐帧持续位移/抖动或整层运镜；长文案显式分行避免断词。"
    "**首次建项就出静帧**：第一次传 project + files 时同时传 still=True + frame=首场中段帧，边建项目边核对第一张画面，不要首次直接渲整片；之后逐场静帧，改完再渲整片；裁剪已有视频、调色、加水印请用 media.edit_video。"
    "files 传源码文件数组，每项含 path（项目内相对路径）与 content，"
    "必须包含 Root.tsx（里面用 <Composition> 注册合成），"
    "其他组件文件按 import 关系一并传入。"
    "**多文件项目句柄（R117/R120）**：传 project=\"片名\" 会把源码存进本会话的视频项目区；"
    "首次传 project + files + still=True + frame=首场中段帧，之后逐场静帧只传 project + still=True + frame，"
    "不必重发几万字源码；改单个场景时只传 project + files:[改动文件]，默认 files_mode=\"merge\" 合并（\"replace\" 整包替换）。"
    "传 kit=True 会注入内置 motion-kit.tsx + motion-kit/*（背景/顶栏/进度/HeroLockup 开场片尾/ChapterHeader/3D 代码窗/漂浮标签/多列逐条聚焦与全亮/阶梯流程/卖点网格/数据卡/环形点阵叠数/折线图/对比条/片尾CTA/SceneTrack 重叠转场），多文件长片不传 kit 也会自动注入；TSX 里 `import { Backdrop, HeroLockup, ShowcaseColumns, StepFlow, StatBoard, SceneTrack, sceneTrackDuration } from './motion-kit'` 即可；显式 kit=False 才关闭；自己传同名 motion-kit.tsx 或 motion-kit/index.tsx 可覆盖。"
    "assets 可把当前会话的上传图片/视频/音频放进工程：传对象（如 {\"cover.jpg\":\"上传文件名或artifact_id\"}）"
    "或数组 [{name, source}]；文件会复制到 public/assets/ 下，TSX 里用 staticFile(\"assets/cover.jpg\") 引用，"
    "返回的 asset_map 会列出映射。"
    "composition_id 不填则渲染项目里的第一个合成；"
    "返回值里的 available 会列出这个项目全部合成（id/尺寸/帧率/时长），"
    "id 写错时错误信息里也会列出可用 id，所以不必为了「先确认有哪些合成」多调一次 "
    "media.list_compositions。"
    "width/height/fps 不填则用合成自己的设置。props 会作为 inputProps 传给合成。"
    "想看画面就 still=True 出 PNG，几秒就好，不用渲整片；"
    "**still 时要传 frame**：视频第 0 帧通常还在入场前（透明度 0、元素没到位），"
    "渲出来是空画面。要看成品就把 frame 设成场景时长的中段（如 8 秒场景 30fps 传 120）。"
    "**成片绝不能无声**：如果 TSX 没有写 `<Audio>` 或旁白，渲染后系统会按风格词、题材文本与视觉特征即时合成原创配乐，"
    "不会套固定曲种表；需要人声讲解时先用 media.synthesize_voice 分段合成，再在渲染后用 media.dub_video 按每段起点混入"
    "（默认垫极轻原创氛围，比人声低约 14 LU；要纯人声传 music=\"none\"），比在复杂 TSX 里依赖 `<Audio>` 更稳。"
    "成片后可按内容再调 media.add_bgm 铺一条完整 BGM（有旁白时自动压低闪避）；用户明确说不要配乐时跳过。"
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
    timeout_sec: Any = None,
    assets: Any = None,
    project: str = "",
    files_mode: str = "merge",
    kit: Any = None,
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
        frame_n = _strict_int_arg(frame, default=0, minimum=0, maximum=1_000_000, field="frame")
        timeout_n = _strict_int_arg(
            timeout_sec,
            default=_DEFAULT_STILL_TIMEOUT_SEC if still else _DEFAULT_RENDER_TIMEOUT_SEC,
            minimum=10,
            maximum=_MAX_RENDER_TIMEOUT_SEC,
            field="timeout_sec",
        )
        if still:
            timeout_n = min(timeout_n, _STILL_MAX_TIMEOUT_SEC)
        width_n = _strict_int_arg(width, default=0, minimum=0, maximum=10000, field="width")
        height_n = _strict_int_arg(height, default=0, minimum=0, maximum=10000, field="height")
        fps_n = _strict_int_arg(fps, default=0, minimum=0, maximum=240, field="fps")
    except ValueError as exc:
        return {"ok": False, "code": "invalid_params", "error": str(exc), "_summary": f"渲染参数不合法：{exc}"}

    project_info: dict[str, Any] = {}
    preflight_warnings: list[str] = []
    try:
        from ...services.video_project import (
            apply_builtin_kit,
            list_project_names,
            load_project,
            load_project_assets,
            merge_project_files,
            normalize_project_name,
            preflight_files,
            save_project,
        )

        parsed_files = _parse_files(files)
        project_raw = str(project or "").strip()
        mode = str(files_mode or "merge").strip().lower() or "merge"
        if mode not in {"merge", "replace"}:
            return {
                "ok": False,
                "code": "invalid_params",
                "error": "files_mode 只能是 merge（按 path 合并更新，默认）或 replace（整包替换）。",
                "_summary": "files_mode 不合法",
            }
        kit_explicit = kit is not None and str(kit).strip() != ""
        kit_on = _truthy_flag(kit) if kit_explicit else False
        project_name = ""
        if project_raw:
            project_name = normalize_project_name(project_raw)
            if not project_name:
                return {
                    "ok": False,
                    "code": "invalid_params",
                    "error": "project 名不合法：只能用中英文、数字、下划线、短横线，最长 40 个字符。",
                    "_summary": "视频项目名不合法",
                }
            saved = load_project(ctx, project_name)
            if not parsed_files:
                if saved is None:
                    available = list_project_names(ctx)
                    hint = f"本会话已有项目：{'、'.join(available)}" if available else "本会话还没有保存过视频项目"
                    return {
                        "ok": False,
                        "code": "project_not_found",
                        "error": f"找不到视频项目「{project_name}」的源码；{hint}。首次创建项目要同时传 files。",
                        "_summary": f"找不到视频项目「{project_name}」",
                    }
                merged_files = saved
                project_source = "loaded"
            else:
                merged_files = merge_project_files(saved, parsed_files, mode)
                project_source = "updated" if saved is not None else "created"
            if not kit_explicit:
                kit_on = _auto_kit_wanted(merged_files)
            kit_auto = (not kit_explicit) and kit_on
            kit_path = ""
            if kit_on:
                try:
                    merged_files, kit_path = apply_builtin_kit(merged_files, True)
                except (FileNotFoundError, OSError) as exc:
                    return {
                        "ok": False,
                        "code": "kit_failed",
                        "error": f"内置 motion-kit 注入失败：{exc}",
                        "_summary": "内置组件库注入失败",
                    }
            try:
                project_name = save_project(ctx, project_name, merged_files)
            except (ValueError, OSError) as exc:
                return {
                    "ok": False,
                    "code": "project_save_failed",
                    "error": f"保存视频项目失败：{exc}",
                    "_summary": "视频项目保存失败",
                }
            parsed_files = merged_files
            project_info = {
                "project": project_name,
                "project_source": project_source,
                "project_files": [str(item.get("path") or "") for item in merged_files],
            }
            if kit_path:
                project_info["kit_injected"] = kit_path
            if kit_auto:
                project_info["kit_auto"] = True
        else:
            if not parsed_files:
                return {
                    "ok": False,
                    "code": "no_files",
                    "error": "没给源码。files 至少要含一个 Root.tsx；多阶段迭代可传 project=\"片名\" 保存项目后复用。",
                    "_summary": "没有可渲染的源码",
                }
            if not kit_explicit:
                kit_on = _auto_kit_wanted(parsed_files)
            if kit_on:
                try:
                    parsed_files, kit_path = apply_builtin_kit(parsed_files, True)
                except (FileNotFoundError, OSError) as exc:
                    return {
                        "ok": False,
                        "code": "kit_failed",
                        "error": f"内置 motion-kit 注入失败：{exc}",
                        "_summary": "内置组件库注入失败",
                    }
                if kit_path:
                    project_info["kit_injected"] = kit_path
                if not kit_explicit:
                    project_info["kit_auto"] = True

        source_fp = _files_fingerprint(parsed_files)
        same_streak = int(getattr(ctx, "video_custom_error_streak", 0) or 0)
        last_fp = str(getattr(ctx, "video_custom_failed_fingerprint", "") or "")
        if last_fp and last_fp == source_fp and same_streak >= MAX_SAME_ERROR_STREAK:
            return {
                "ok": False,
                "code": "render_repeat_blocked",
                "error": (
                    f"同一份源码已经连续 {same_streak} 次因同一错误失败，原样重渲不会变好。"
                    "请按上次的 error/errors 改源码或参数后再调 media.render_video；"
                    "不要改用 media.create_video 模板、图片轮播、静态文档或删减画面层次来交差。"
                ),
                "same_error_streak": same_streak,
                "stop_retrying": True,
                "retry_same_route": True,
                "repair_hint": _CUSTOM_ROUTE_REPAIR_HINT,
                "route": "custom",
                **project_info,
            }
        _note_custom_route_started(ctx)

        if isinstance(props, str):
            try:
                props = json.loads(props) if props.strip() else {}
            except json.JSONDecodeError:
                props = {}
        if not isinstance(props, dict):
            props = {}
        try:
            render_assets, asset_map = _resolve_explicit_assets(ctx, assets)
        except ValueError as exc:
            return {
                "ok": False,
                "code": "asset_not_found",
                "error": str(exc),
                "_summary": "素材解析失败",
                **project_info,
            }
        if project_info.get("project"):
            if render_assets:
                # 项目带素材时把解析后的映射一起存档，后续只传 project 也能重渲静帧/整片
                try:
                    save_project(ctx, project_info["project"], parsed_files, assets=render_assets)
                except (ValueError, OSError):
                    pass
            elif not render_assets:
                saved_assets = load_project_assets(ctx, project_info["project"])
                if saved_assets:
                    render_assets = saved_assets
                    asset_map = {Path(item["path"]).name: Path(item["path"]).name for item in saved_assets}

        preflight = preflight_files(parsed_files, render_assets)
        preflight_warnings = list(preflight.get("warnings") or [])
        if preflight.get("errors"):
            errors = list(preflight["errors"])
            failure_state = _note_custom_failure(
                ctx, "preflight_failed", "；".join(errors), source_fp
            )
            return {
                "ok": False,
                "code": "preflight_failed",
                "error": "渲染前检查未通过：" + "；".join(errors[:5]),
                "errors": errors,
                "warnings": preflight_warnings,
                "route": "custom",
                **failure_state,
                "_summary": f"源码预检未通过（{len(errors)} 项）：{errors[0][:100]}",
                **project_info,
            }

        suffix = ".png" if still else (".webm" if codec == "vp8" else ".mp4")
        default_name = f"渲染成片{suffix}"
        name = _safe_name(output_name, default_name)
        if not name.lower().endswith(suffix):
            name = f"{Path(name).stem}{suffix}"
        target = ctx.storage.new_artifact_path(name)

        try:
            result = render_composition(
                parsed_files,
                output_path=target,
                composition_id=composition_id.strip(),
                codec=codec if codec in {"h264", "vp8", "vp9", "prores", "gif"} else "h264",
                props=props,
                still=bool(still),
                frame=frame_n,
                width=width_n or None,
                height=height_n or None,
                fps=fps_n or None,
                timeout_sec=timeout_n,
                assets=render_assets,
            )
        except RenderError as exc:
            _cleanup_failed_output(target)
            failure_state = _note_custom_failure(ctx, "render_failed", str(exc), source_fp)
            return {
                "ok": False,
                "code": "render_failed",
                "error": str(exc),
                "route": "custom",
                **failure_state,
                "_summary": f"渲染没成功：{str(exc)[:120]}",
                **project_info,
                **({"warnings": preflight_warnings} if preflight_warnings else {}),
            }
        except Exception as exc:  # noqa: BLE001 - 渲染链路异常统一收敛成工具错误
            _cleanup_failed_output(target)
            message = f"{type(exc).__name__}: {exc}"
            failure_state = _note_custom_failure(ctx, "render_failed", message, source_fp)
            return {
                "ok": False,
                "code": "render_failed",
                "error": message,
                "route": "custom",
                **failure_state,
                "_summary": f"渲染没成功：{str(exc)[:120]}",
                **project_info,
                **({"warnings": preflight_warnings} if preflight_warnings else {}),
            }
    except RenderError as exc:
        return {
            "ok": False,
            "code": "render_failed",
            "error": str(exc),
            "_summary": f"渲染没成功：{str(exc)[:120]}",
            **project_info,
        }

    # R92：成片绝不能无声。渲染器不写音轨 -> 按题材/风格自动合成原创配乐并封装；
    # TSX 里已有 <Audio> 或旁白则原样保留（只探测，不改动）。
    audio_info: dict[str, Any] = {}
    if not still:
        try:
            from ...services.video_audio import ensure_video_audio

            hint_blob = " ".join(
                str(item.get("content") or "")[:2400] for item in parsed_files[:4]
            )[:9000]
            audio_info = ensure_video_audio(
                result.output_path,
                duration_sec=result.duration_sec,
                style_hint=(f"{output_name} " + " ".join(str(props.get(k) or "") for k in ("style", "style_id", "visual_style", "mood", "tone", "edit_style", "music") if isinstance(props, dict))),
                text_hint=hint_blob,
                style_tokens=(props.get("style_tokens") if isinstance(props, dict) else None),
            )
        except Exception as exc:  # noqa: BLE001 - 配乐失败不推翻已渲染成功的画面
            audio_info = {"has_audio": False, "added": False, "error": f"{type(exc).__name__}: {exc}"}

    from .media import _save_artifact

    try:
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
                **({"audio": audio_info} if audio_info else {}),
                **({"assets": asset_map} if asset_map else {}),
            },
        )
    except Exception as exc:  # noqa: BLE001
        _cleanup_failed_output(target)
        failure_state = _note_custom_failure(ctx, "render_failed", f"登记产物失败：{exc}", source_fp)
        return {
            "ok": False,
            "code": "render_failed",
            "error": f"登记产物失败：{exc}",
            "route": "custom",
            **failure_state,
            "_summary": "视频产物登记失败",
        }
    _note_custom_success(ctx, final=not still)

    if still:
        summary = f"已渲染出静帧 {result.output_path.name}"
    else:
        summary = (
            f"已渲染出 {result.duration_sec:.1f} 秒视频 {result.output_path.name}"
            f"（{result.width}×{result.height}）"
        )
        if audio_info.get("added") and audio_info.get("has_audio"):
            summary += f"；已自动配「{audio_info.get('label', '原创配乐')}」"
        elif audio_info.get("has_audio"):
            summary += "；已保留成片原声/配乐"
        elif audio_info.get("error"):
            summary += f"；注意：自动配乐失败（{str(audio_info['error'])[:60]}）"
    if project_info.get("project"):
        summary += f"；视频项目「{project_info['project']}」已保存（共 {len(project_info.get('project_files') or [])} 个文件，后续只传 project 即可复用/增量改）"
    attempts = int(getattr(result, "attempts", 1) or 1)
    if preflight_warnings:
        summary += f"；预检提醒：{preflight_warnings[0][:80]}"
    if attempts > 1:
        summary += f"；渲染进程曾瞬时异常，已自动重试 {attempts - 1} 次后成功"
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
        "audio": audio_info,
        # 顺手把项目里的合成清单带回去：模型常常为了「先确认有哪些合成」多调一次
        # `media.list_compositions`，而那一次要把整份 files 再输出一遍（实测 3,047
        # 字符 ≈ 一次完整思考的量）。渲染本身已经跑过 `getCompositions()`，这里
        # 零成本复用，模型渲完就知道全貌，不必回头再问。
        "available": result.available,
        **({"auto_retries": attempts - 1} if attempts > 1 else {}),
        **({"asset_map": asset_map} if asset_map else {}),
        **project_info,
        **({"warnings": preflight_warnings} if preflight_warnings else {}),
        "_summary": summary,
    }


@tool(
    "media.create_video",
    "用内置图文/实拍剪辑引擎合成 mp4，适合已有真实图片/视频素材、字幕版式和图表混剪的片子；"
    "**不是宣传片/讲解片的默认入口**：原创动态图形、品牌宣传片、知识讲解、像素风、手绘、UI 动效、科学原理等，"
    "请用 media.render_video（可传 kit=True 注入共享动效组件 + project 项目句柄迭代）手写多文件 TSX，从零设计；"
    "没有真实素材依赖时不要用本工具，更不要为了凑素材去搜图做图片轮播。"
    "template 可写任意片型描述，也可用 + 组合多个描述；预设只是可选结构起点，未知片型会即时生成结构并完整渲染。"
    "spec 传 JSON 对象（或 JSON 字符串）："
    "{title, subtitle, brand, style, theme, aspect, transition, scenes:[...]}；"
    "**style 视觉风格必填方向**（不写会触发追问）：可写任意风格词、多个词的组合（如 A+B）或未知新词，"
    "引擎会把描述拆成连续特征 token 并即时生成配色、字体与版式，不要求命中预置列表；示例锚点见 style_catalog。"
    "**edit_style 剪辑风格**（可选）：可写任意剪辑动作/节奏描述或组合（如节拍卡点、快切、舒缓、遮罩转场、人声引导、未知词），"
    "会与视觉 DNA 和片型节奏融合成连续剪辑基因；不写时自动匹配。"
    "scenes 每项一个镜头，支持 type：cover（封面，title/subtitle/asset）、point（要点，title/bullets）、"
    "stat（大数字，stat/title/label）、chart（数据条/环形图，title/items:[{label,value}]/chart_type）、"
    "image（全屏图片+图注，asset/title/caption）、video（全屏视频，asset/title）、"
    "chapter（章节过渡，number/title/subtitle）、statement（大号结论/金句，title/subtitle/bullets）、"
    "plot（函数曲线页：plot:{kind:'step_response',series:[{zeta:0.2},{zeta:0.5}],x_max:20,x_label,y_label} 或 series:[{label,points:[[x,y],...]}]）、"
    "compare（左右对比，title/left:{title,items}/right:{title,items}）、"
    "timeline（时间线/步骤，title/items:[{time,title,desc}]）、quote（引用，quote/author）、"
    "montage（快剪蒙太奇：title/clips:[{asset,title,caption,transition}]，最多 6 段，可配图/视频或纯文字卡）、"
    "split（双屏分镜：title/left:{asset,title,caption}/right:{asset,title,caption}/divider）、outro（片尾，title/subtitle；**不要默认加**，写了就写这支片子自己的落版文案，不写「完 / 谢谢观看」）。"
    "每个镜头可加 camera 运镜（push-in/pull-out/pan-left/pan-right/tilt-up/tilt-down/static；pulse 卡点缩放只用于快剪；文字场景禁用外层手持/环绕抖动）、"
    "shot 景别（wide/medium/close-up/extreme-close/aerial/low-angle/high-angle/macro）"
    "和 transition 转场（fade/zoom/slide-*/whip-*/wipe-*/iris/cut/flip/spin/zoom-blur/glitch/blinds/flash/diagonal/push-*）。"
    "**导演统筹**：技巧服务内容，默认硬切/淡入/轻推/轻滑为主，复杂转场按风格能量与片长限额且不相邻，信息页保持固定镜头，强运镜限量；过量会被自动收敛并在 director_note 说明。"
    "**节奏快慢并进**：按内容分配镜头时长，封面/图片≥2s、双屏/要点≥2.4s、片尾≥1.6s、快剪每段≥1.2s；过短镜头自动托底并在 pacing_note 说明。"
    "声音也是叙事的一部分：**成片绝对不能静音**。用户没指定旁白/配乐时，优先用 media.synthesize_voice 生成旁白或直接用模板配乐；"
    "如果分镜没给 audio、TSX 也没写 `<Audio>`，渲染后会按风格 token、片型节奏与题材文本融合连续配乐基因并即时合成原创配乐兜底，"
    "未知词由稳定哈希投射，返回的 audio 字段会说明；模板配乐自带 0.6s 淡入/1s 淡出。"
    "**成片后（无论有没有旁白）只要用户没明确说不要配乐/保持静音，默认再调 media.add_bgm 按内容铺一条合适 BGM**：context 写清视频主题/内容气质/文案概要，**mood 默认必须传 auto，不要自己替用户指定成 cinematic/tech 等具体风格**；只有用户原话明确说了配乐风格时才传对应 warm/tech/guofeng/light/upbeat/cinematic；有旁白会自动压低并在说话时闪避，交付时说明选了什么配乐。"
    "**音乐卡点**：写 spec.beat_sync=true 并在 spec.audio/assets 给音频（可显式给 spec.bpm）；引擎识别约 BPM 后把快剪每段对齐整数拍且≥1.2s，识别不稳保持原时长，不强行乱切。"
    "theme 可传任意主题名或颜色描述（16 套预设可参考：商务蓝/极简/深色/党政红/学术/极光/海盐/松林/暮霞/莓紫/暖砂/暗夜/赤金/国风/像素/霓虹）；aspect 可选 16:9 / 9:16 / 1:1，不填跟片型默认。"
    "**默认确认**：template、style、aspect 任一未明确给出时返回 `needs_confirmation`（不渲染、不扣时长），"
    "必须先把 question/options 转问用户，确认后再调本工具（用户明确说“按你建议/默认来”时传 allow_defaults=true）；"
    "用户已明确说了片型/风格/画幅就直接补进 template/spec 重试，不要重复问，不得未经同意静默默认。"
    "asset 直接写当前会话上传的图片/视频文件名（或 artifact_id），或通过 assets 参数映射别名到会话素材（assets={\"封面图\":\"上传文件名\"}）；"
    "会话里没有素材时先问用户有没有素材；用户说「你找」时用 web.search 找可直链公开图片，再用 media.fetch_asset 下载成会话素材。"
    "若分镜一个画面素材都没有且动态特征判断偏画面驱动，本工具会拒绝渲染（no_media）；"
    "这时回去找素材，或若用户明确要纯文字/图表片就传 spec.text_only=true 或改用排版密度高的风格。"
    "**同名成片不会重复渲染**：会话里已有同名 mp4 时直接复用并返回 reused=true；要重做传 overwrite=true。"
    "**不要自动加片尾**：没写 outro 就不会多出片尾卡。可传 audio 或 assets 里的音频名作为背景音乐（可选，音量已压低）。"
    "先传 still=true + frame 可秒出 PNG 预览；still 单帧超时上限 120 秒（默认 90 秒）。"
    "返回的 scene_times 给出每镜真实起止秒，旁白 clips 的 at 直接取对应镜头 start（画面与转场从该秒开始，不用再扣转场时长）。"
    "**同一轮连续 2 次渲染失败后本工具会熔断**：再调直接返回 render_circuit_open，这时不要再试，如实告知失败原因并问下一步。",
    risk="high",
    effect=lambda _args: EFFECT_OUTPUT,
)
def create_video(
    ctx: ToolContext,
    template: str = "",
    spec: Any = None,
    assets: Any = None,
    output_name: str = "",
    still: bool = False,
    frame: int = 0,
    timeout_sec: int = 300,
    allow_defaults: bool = False,
    overwrite: bool = False,
) -> dict[str, Any]:
    from ...services.media_render import RenderError, content_type_for, render_composition, runtime_ready
    from ...services.video_editing import apply_beat_sync, beat_sync_summary, editing_summary
    from ...services.video_templates import (
        VideoTemplateError,
        build_template_project,
        director_summary,
        pacing_summary,
        preflight_defaults,
        render_template_files,
        template_catalog,
    )
    from ...services.video_director import apply_pacing_guard

    ready, reason = runtime_ready()
    if not ready:
        return {
            "ok": False,
            "code": "runtime_not_ready",
            "error": reason,
            "_summary": "视频渲染运行时还没装好",
        }
    if bool(getattr(ctx, "video_custom_route_active", False)) and not bool(
        getattr(ctx, "video_custom_completed", False)
    ):
        return {
            "ok": False,
            "code": "route_downgrade_blocked",
            "error": (
                "本轮已经在用 media.render_video 做原创动态图形片（Remotion），还未拿到成片。"
                "不要改用模板成片、图片轮播或静态文档来降级交差；"
                "请回到 media.render_video 按 error/errors 修改源码或参数后继续渲染；"
                "如果环境/素材确实不可用，就如实告诉用户卡在哪一步。"
            ),
            "retry_same_route": True,
            "repair_hint": _CUSTOM_ROUTE_REPAIR_HINT,
            "_summary": "已进入原创 Remotion 路线，阻止降级到模板成片",
        }
    circuit = _circuit_open_result(ctx)
    if circuit is not None:
        return circuit
    try:
        frame_n = _strict_int_arg(frame, default=0, minimum=0, maximum=1_000_000, field="frame")
        timeout_n = _strict_int_arg(
            timeout_sec,
            default=90 if still else 300,
            minimum=10,
            maximum=_MAX_RENDER_TIMEOUT_SEC,
            field="timeout_sec",
        )
        # 复杂片首次打包+编译可能超过 120 秒；上限放宽但仍有硬顶防止卡死。
        if still:
            timeout_n = min(timeout_n, _STILL_MAX_TIMEOUT_SEC)
    except ValueError as exc:
        return {
            "ok": False,
            "code": "invalid_video_spec",
            "error": str(exc),
            "templates": template_catalog(),
            "_summary": f"视频参数不合法：{str(exc)[:100]}",
        }
    try:
        project = build_template_project(template or "promo", spec)
    except (VideoTemplateError, ValueError) as exc:
        return {
            "ok": False,
            "code": "invalid_video_spec",
            "error": str(exc),
            "templates": template_catalog(),
            "_summary": f"视频参数不合法：{str(exc)[:100]}",
        }

    if not allow_defaults:
        check = preflight_defaults(template, spec)
        if check.get("missing"):
            return {
                "ok": False,
                "code": "needs_confirmation",
                "field": "video_defaults",
                "missing": check["missing"],
                "defaults": check["defaults"],
                "question": check["question"],
                "options": check["options"],
                "templates": template_catalog(),
                "_summary": "视频创作方向尚未确认，未开始渲染；请先向用户确认片型/风格/画幅（用户已明确说过的直接补齐参数重试）",
            }

    try:
        render_assets, manifest = _prepare_template_assets(ctx, project["spec"], assets)
    except (VideoTemplateError, ValueError) as exc:
        return {
            "ok": False,
            "code": "invalid_video_spec",
            "error": str(exc),
            "templates": template_catalog(),
            "_summary": f"视频参数不合法：{str(exc)[:100]}",
        }
    except RenderError as exc:
        return {"ok": False, "code": "render_failed", "error": str(exc), "_summary": "视频准备失败"}

    normalized = project["spec"]
    # 素材解析已经把分镜里的别名 / artifact_id 改写成工程内文件名（如「ht1」→ ht1.jpg），
    # Root.tsx 必须用改写后的 spec 重新生成。之前这里的 files 还是改写前渲染的，
    # 分镜里仍写着别名，Remotion 去请求 assets/ht1 → 404（2026-12-18 实测带素材必失败）。
    project["files"] = render_template_files(normalized)
    # 成片里一个画面素材都没有，却被连续特征判定为依赖真实画面：直接拒绝并让模型回去问用户。
    # 规则不按「宣传片 / 竖屏」等固定片型名判断：排版密度、节奏、画幅共同决定是否依赖素材；
    # 用户明确说要纯文字/图表片时在 spec 里传 text_only=true 放行。
    if not render_assets and _expects_footage(template, normalized):
        return {
            "ok": False,
            "code": "no_media",
            "error": (
                "这支片子的分镜里没有任何图片 / 视频素材。"
                "如果用户要做原创宣传片、动态图形或讲解片，不要改做纯文字片，也不要去找图做轮播，"
                "改用 media.render_video（kit=True + project 项目句柄）从零设计多文件动态图形 TSX；"
                "如果用户明确要实拍/图文混剪，先问用户有没有素材，用户说「你找」时再用 web.search 找可直链公开图片并用 media.fetch_asset 下载成会话素材；"
                "如果用户明确说了「纯文字 / 图表片就行」，在 spec 里传 text_only=true。"
            ),
            "_summary": "成片没有画面素材，拒绝渲染成纯文字片",
        }
    # 音乐卡点：要等素材解析拿到音频真实路径后再做 BPM 识别与快剪拍点对齐。
    # 只有显式要求 beat_sync 或给了 bpm 才执行，普通带配乐视频不改变原时长。
    audio_source = ""
    if normalized.get("audio"):
        wanted = f"assets/{normalized['audio']}"
        for entry in render_assets:
            if str(entry.get("path") or "") == wanted:
                audio_source = str(entry.get("source") or "")
                break
    if normalized.get("beat_sync") is not None or normalized.get("bpm") is not None:
        beat_sync = apply_beat_sync(normalized, audio_source or None)
        if beat_sync.get("aligned"):
            apply_pacing_guard(normalized)
            project["files"] = render_template_files(normalized)
    suffix = ".png" if still else ".mp4"
    template_label = ""
    try:
        from ...services.video_templates import _template_meta

        template_label = str(_template_meta(str(normalized.get("template") or "")).get("name") or normalized["template"])
    except Exception:
        template_label = normalized["template"]
    name = _safe_name(output_name, f"{normalized['title'][:24] or '成片'}{suffix}")
    if not name.lower().endswith(suffix):
        name = f"{Path(name).stem}{suffix}"
    # 会话里已经有同名成片就别再渲染一遍：2026-12-18 的验收里，模型为了「再核一遍」
    # 把同一支片子重做了三次（13.2 / 13.0 / 12.1 MB），白烧了 20 多万 token。
    # 产物文件名会自动加 (2) 之类的后缀，所以按「主干名 + 括号序号」匹配。
    if not overwrite and not still:
        stem = Path(name).stem
        try:
            existing = ctx.artifacts.list(thread_id=ctx.thread_id, type="video", limit=200)
        except Exception:  # noqa: BLE001 - 查不到就当没有，别因为这个拦住正常渲染
            existing = []
        for item in existing:
            item_stem = Path(str(item.filename)).stem
            if item_stem == stem or item_stem.startswith(f"{stem}("):
                # R92：历史同名成片可能没有音轨（如 R91 静音像素动画），不能直接复用
                try:
                    from ...services.video_audio import has_audio_stream

                    if not has_audio_stream(item.path):
                        continue
                except Exception:  # noqa: BLE001
                    pass
                ctx.register_artifact(item)
                return {
                    "ok": True,
                    "reused": True,
                    "artifact_id": item.id,
                    "filename": item.filename,
                    "path": item.path,
                    "template": normalized["template"],
                    "title": normalized["title"],
                    "note": (
                        "会话里已经有同名成片，直接复用，没有重新渲染。"
                        "确实要重做一版就传 overwrite=true（会多出一个 (2) 的新文件）。"
                    ),
                    "_summary": f"已有同名成片 {item.filename}，未重复渲染（要重做请传 overwrite=true）",
                }
    target = ctx.storage.new_artifact_path(name)
    try:
        result = render_composition(
            project["files"],
            output_path=target,
            composition_id="main",
            codec="h264",
            props={},
            still=bool(still),
            frame=frame_n,
            timeout_sec=timeout_n,
            assets=render_assets,
        )
    except RenderError as exc:
        _cleanup_failed_output(target)
        failures = _note_render_failure(ctx)
        return {
            "ok": False,
            "code": "render_failed",
            "error": str(exc),
            "consecutive_failures": failures,
            "stop_retrying": failures >= MAX_RENDER_FAILURES,
            "_summary": f"渲染没成功：{str(exc)[:120]}",
        }
    except Exception as exc:  # noqa: BLE001
        _cleanup_failed_output(target)
        failures = _note_render_failure(ctx)
        return {
            "ok": False,
            "code": "render_failed",
            "error": f"{type(exc).__name__}: {exc}",
            "consecutive_failures": failures,
            "stop_retrying": failures >= MAX_RENDER_FAILURES,
            "_summary": f"渲染没成功：{str(exc)[:120]}",
        }
    _note_render_success(ctx)

    # R92：成片必须有声音。模板自带配乐 / 显式 audio 会保留；没有音轨时按视觉风格
    # 自动合成一段原创配乐并封装（绝不导出无声视频）。
    audio_info: dict[str, Any] = {}
    if not still:
        try:
            from ...services.video_audio import ensure_video_audio

            style_label_pre = str(normalized.get("style_name") or normalized.get("style") or "")
            style_mix_pre = " ".join(
                [str(normalized.get("style_id") or ""), str((normalized.get("editing") or {}).get("name") or "")]
                + [str(item) for item in (normalized.get("style_modifiers") or [])]
            )
            scene_titles = " ".join(str(s.get("title") or "") for s in normalized.get("scenes", [])[:6])
            audio_info = ensure_video_audio(
                result.output_path,
                duration_sec=result.duration_sec,
                style_hint=f"{style_mix_pre} {normalized.get('style', '')} {style_label_pre} {normalized['template']} {normalized['title']} {output_name}",
                text_hint=f"{normalized['title']} {scene_titles}",
                bpm=normalized.get("bpm"),
                style_tokens=normalized.get("style_tokens"),
            )
        except Exception as exc:  # noqa: BLE001 - 配乐失败不推翻已渲染成功的画面
            audio_info = {"has_audio": False, "added": False, "error": f"{type(exc).__name__}: {exc}"}

    from .media import _save_artifact

    # 每镜真实起止秒数（与模板 frameList 的“名义起点即出场起点”一致）。
    # 旁白混音 media.dub_video 的 clips.at 直接取对应镜头的 start，不用再手算转场重叠。
    scene_times: list[dict[str, Any]] = []
    cursor_frames = 0
    scene_fps = max(1, int(result.fps or normalized.get("fps") or 30))
    for index, scene in enumerate(normalized.get("scenes") or [], start=1):
        raw_duration = float(scene.get("duration") or 4.5)
        dur_frames = max(scene_fps, int(round(raw_duration * scene_fps)))
        scene_times.append(
            {
                "index": index,
                "type": str(scene.get("type") or ""),
                "title": str(scene.get("title") or ""),
                "start": round(cursor_frames / scene_fps, 3),
                "end": round((cursor_frames + dur_frames) / scene_fps, 3),
            }
        )
        cursor_frames += dur_frames

    try:
        artifact = _save_artifact(
            ctx,
            path=result.output_path,
            artifact_type=ArtifactType.IMAGE if still else ArtifactType.VIDEO,
            filename=result.output_path.name,
            content_type=content_type_for(result.output_path),
            extra={
                "template": normalized["template"],
                "title": normalized["title"],
                "width": result.width,
                "height": result.height,
                "fps": result.fps,
                "duration_in_frames": result.duration_in_frames,
                "engine": "remotion_template",
                "asset_manifest": manifest,
                "palette": normalized["palette"].get("accent", ""),
                "director": normalized.get("director") or {},
                "pacing": normalized.get("pacing") or {},
                "editing": normalized.get("editing") or {},
                "beat_sync": normalized.get("beat_sync") or {},
                "scene_times": scene_times,
                **({"audio": audio_info} if audio_info else {}),
            },
        )
    except Exception as exc:  # noqa: BLE001
        _cleanup_failed_output(target)
        return {"ok": False, "code": "render_failed", "error": f"登记产物失败：{exc}", "_summary": "视频产物登记失败"}
    style_label = str(normalized.get("style_name") or normalized.get("style") or "")
    director_note = director_summary(normalized)
    pacing_note = pacing_summary(normalized)
    edit_note = editing_summary(normalized)
    beat_note = beat_sync_summary(normalized)
    if still:
        summary = f"已按「{template_label} · {style_label}」风格渲染静帧 {result.output_path.name}"
    else:
        summary = (
            f"已按「{template_label} · {style_label}」风格生成 {result.duration_sec:.1f} 秒视频 {result.output_path.name}"
            f"（{result.width}×{result.height}，{len(normalized['scenes'])} 个镜头）"
        )
        if audio_info.get("added") and audio_info.get("has_audio"):
            summary += f"；已自动配「{audio_info.get('label', '原创配乐')}」"
        elif audio_info.get("has_audio"):
            summary += "；已保留成片原声/配乐"
        elif audio_info.get("error"):
            summary += f"；注意：自动配乐失败（{str(audio_info['error'])[:60]}）"
    if director_note:
        summary = f"{summary}；{director_note}"
    if pacing_note:
        summary = f"{summary}；{pacing_note}"
    if edit_note:
        summary = f"{summary}；{edit_note}"
    if beat_note:
        summary = f"{summary}；{beat_note}"
    return {
        "ok": True,
        "artifact_id": artifact.id,
        "filename": result.output_path.name,
        "path": str(result.output_path),
        "template": normalized["template"],
        "style": normalized.get("style", ""),
        "style_name": style_label,
        "title": normalized["title"],
        "width": result.width,
        "height": result.height,
        "fps": result.fps,
        "duration_sec": result.duration_sec,
        "scene_count": len(normalized["scenes"]),
        "scene_times": scene_times,
        "elapsed_ms": result.elapsed_ms,
        "assets": manifest,
        "director": normalized.get("director") or {},
        "director_note": director_note,
        "pacing": normalized.get("pacing") or {},
        "pacing_note": pacing_note,
        "editing": normalized.get("editing") or {},
        "editing_note": edit_note,
        "beat_sync": normalized.get("beat_sync") or {},
        "beat_sync_note": beat_note,
        "audio": audio_info,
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
    "时才调它——可以只传 project=\"片名\" 读已保存项目，不必重发整份 files。"
    "合成是直接写在 <Composition> 标签里的就从源码读，秒回；"
    "只有读不出来才真的打包，几十分钟起步的那种慢只在那一支上出现。",
    risk="low",
)
def list_project_compositions(ctx: ToolContext, files: Any = None, project: str = "") -> dict[str, Any]:
    from ...services.media_render import RenderError, list_compositions, runtime_ready
    from ...services.video_project import list_project_names, load_project, normalize_project_name

    try:
        parsed_files = _parse_files(files)
        project_name = normalize_project_name(project)
        if project_name:
            saved = load_project(ctx, project_name)
            if saved is None:
                available = list_project_names(ctx)
                hint = f"本会话已有项目：{'、'.join(available)}" if available else "本会话还没有保存过视频项目"
                return {
                    "ok": False,
                    "code": "project_not_found",
                    "error": f"找不到视频项目「{project_name}」；{hint}。",
                    "_summary": f"找不到视频项目「{project_name}」",
                }
            parsed_files = saved
        if not parsed_files:
            return {
                "ok": False,
                "code": "no_files",
                "error": "没给源码。files 至少要含一个 Root.tsx，或传 project=\"片名\" 读取已保存项目。",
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
