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


@tool(
    "media.render_video",
    "用 Remotion 把 React 代码渲染成视频（mp4）。"
    "适合做精细自定义动效、字幕条、数据可视化动画、片头片尾；"
    "**常见成片（宣传片/故事回顾/数据汇报/竖屏短视频/教程讲解）优先用 media.create_video**，"
    "不用手写 TSX。裁剪已有视频、调色、加水印请用 media.edit_video。"
    "files 传源码文件数组，每项含 path（项目内相对路径）与 content，"
    "必须包含 Root.tsx（里面用 <Composition> 注册合成），"
    "其他组件文件按 import 关系一并传入。"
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
    assets: Any = None,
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
        timeout_n = _strict_int_arg(timeout_sec, default=300, minimum=10, maximum=1800, field="timeout_sec")
        width_n = _strict_int_arg(width, default=0, minimum=0, maximum=10000, field="width")
        height_n = _strict_int_arg(height, default=0, minimum=0, maximum=10000, field="height")
        fps_n = _strict_int_arg(fps, default=0, minimum=0, maximum=240, field="fps")
    except ValueError as exc:
        return {"ok": False, "code": "invalid_params", "error": str(exc), "_summary": f"渲染参数不合法：{exc}"}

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
        try:
            render_assets, asset_map = _resolve_explicit_assets(ctx, assets)
        except ValueError as exc:
            return {"ok": False, "code": "asset_not_found", "error": str(exc), "_summary": "素材解析失败"}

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
            return {
                "ok": False,
                "code": "render_failed",
                "error": str(exc),
                "_summary": f"渲染没成功：{str(exc)[:120]}",
            }
        except Exception as exc:  # noqa: BLE001 - 渲染链路异常统一收敛成工具错误
            _cleanup_failed_output(target)
            return {
                "ok": False,
                "code": "render_failed",
                "error": f"{type(exc).__name__}: {exc}",
                "_summary": f"渲染没成功：{str(exc)[:120]}",
            }
    except RenderError as exc:
        return {
            "ok": False,
            "code": "render_failed",
            "error": str(exc),
            "_summary": f"渲染没成功：{str(exc)[:120]}",
        }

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
                **({"assets": asset_map} if asset_map else {}),
            },
        )
    except Exception as exc:  # noqa: BLE001
        _cleanup_failed_output(target)
        return {"ok": False, "code": "render_failed", "error": f"登记产物失败：{exc}", "_summary": "视频产物登记失败"}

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
        **({"asset_map": asset_map} if asset_map else {}),
        "_summary": summary,
    }


@tool(
    "media.create_video",
    "用内置成片模板直接做一支可播的 mp4 短片——**做视频优先用这个工具**，不用手写 TSX。"
    "先按内容选 template：promo（商业宣传片/产品发布）、story（图文故事/活动回顾）、"
    "data（数据汇报/信息解读）、social（9:16 竖屏短视频）、tutorial（教程讲解/培训演示）。"
    "spec 传 JSON 对象（或 JSON 字符串）："
    "{title, subtitle, brand, style, theme, aspect, transition, scenes:[...]}；"
    "**style 视觉风格必填方向**（不写会触发追问）：cinematic 电影感 / realistic 写实实拍 / documentary 纪实 / "
    "pixel 像素复古 / ancient 古风国韵 / comic 漫画波普 / anime 日系动画 / watercolor 水彩手绘 / vintage 复古胶片 / "
    "cyberpunk 赛博朋克 / minimal 极简现代 / motion 动态图形 / children 儿童绘本动画；也可写中文如「电影感」「像素」「古风」「漫画」「赛博朋克」。"
    "**edit_style 剪辑风格**（可选，建议按内容选）：cinematic_verite 人文纪实 / beat_pulse 节拍卡点 / travel_flash 旅拍闪白与画框分屏 / "
    "street_grade 街头漫游调色 / creative_portal 创意蒙版转场 / tutorial_voice 教程口播；不写时按片型保守推断。"
    "scenes 每项一个镜头，支持 type：cover（封面，title/subtitle/asset）、point（要点，title/bullets）、"
    "stat（大数字，stat/title/label）、chart（数据条/环形图，title/items:[{label,value}]/chart_type）、"
    "image（全屏图片+图注，asset/title/caption）、video（全屏视频，asset/title）、"
    "compare（左右对比，title/left:{title,items}/right:{title,items}）、"
    "timeline（时间线/步骤，title/items:[{time,title,desc}]）、quote（引用，quote/author）、"
    "montage（快剪蒙太奇：title/clips:[{asset,title,caption,transition}]，最多 6 段，可配图/视频或纯文字卡）、"
    "split（双屏分镜：title/left:{asset,title,caption}/right:{asset,title,caption}/divider）、outro（片尾，title/subtitle）。"
    "每个镜头可加 camera 运镜（push-in 推近/pull-out 拉远/pan-left 左摇/pan-right 右摇/tilt-up 上摇/tilt-down 下摇/handheld 手持/orbit 环绕/static 固定；pulse 卡点缩放只用于快剪）、"
    "shot 景别（wide/medium/close-up/extreme-close/aerial/low-angle/high-angle/macro）和 transition 转场（fade/zoom/slide-*/whip-*/wipe-*/iris/cut/"
    "flip 翻转/spin 旋转/zoom-blur 模糊穿越/glitch 故障/blinds 百叶窗/flash 闪白/diagonal 对角擦除/push-left|right|up|down 整屏推挤）。"
    "**导演统筹（很重要）**：技巧服务内容而不是炫技；默认以硬切/淡入/轻推/轻滑为主，复杂转场全片只留 1 个记忆点（表现型风格最多 2 个）且不相邻，文字/图表/信息页保持固定镜头，强运镜全片 1–2 次；过量技巧会被导演校验自动收敛并在返回的 director_note 说明。"
    "**节奏快慢并进**：按内容分配镜头时长而不是平均切或全程快切；封面/图片≥2s、双屏/要点≥2.4s、片尾≥1.6s、快剪每段≥1.2s；总时长不够时减少镜头，别把每镜压到 1 秒多；过短镜头会被节奏校验自动托底并在 pacing_note 说明。"
    "声音也是叙事的一部分：用户没指定旁白/配乐时在确认阶段一并问清楚，再决定 media.synthesize_voice / media.dub_video / audio 方案；"
    "模板配乐自带 0.6s 淡入/1s 淡出。"
    "**音乐卡点**：音乐驱动的快剪写 spec.beat_sync=true 并在 spec.audio/assets 给音频（可显式给 spec.bpm）；引擎会识别约 BPM 并把快剪每段对齐整数拍且≥1.2s，结果写入 beat_sync/beat_sync_note；识别不稳就保持原时长，不强行乱切。"
    "theme 可选 16 套：商务蓝/极简/深色/党政红/学术/极光/海盐/松林/暮霞/莓紫/暖砂/暗夜/赤金/国风/像素/霓虹；"
    "aspect 可选 16:9 / 9:16 / 1:1，不填跟模板默认。"
    "**默认确认**：template、style、aspect 任一未明确给出时会返回 `needs_confirmation`（不渲染、不扣时长），"
    "此时必须先把 question/options 简明转问用户，用户确认后再调本工具（用户明确说“按你建议/默认来”时传 allow_defaults=true）；"
    "若用户前面已经明确说了片型/风格/画幅，直接把这些值补进 template/spec 重试，不要重复问。不得未经用户同意静默默认。"
    "asset 直接写当前会话上传的图片/视频文件名（或 artifact_id），或通过 assets 参数把别名映射到会话素材："
    "assets={\"封面图\":\"上传文件名\"}；模板会把素材复制进渲染工程并用静态图/实拍视频呈现。"
    "可传 audio 或 assets 里的音频名作为背景音乐（可选，音量已压低）。"
    "先传 still=true + frame 指定帧号可秒出 PNG 预览，确认画面后再整片渲染。",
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
    try:
        frame_n = _strict_int_arg(frame, default=0, minimum=0, maximum=1_000_000, field="frame")
        timeout_n = _strict_int_arg(timeout_sec, default=300, minimum=10, maximum=1800, field="timeout_sec")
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
        from ...services.video_templates import VIDEO_TEMPLATES

        template_label = VIDEO_TEMPLATES[normalized["template"]]["name"]
    except Exception:
        template_label = normalized["template"]
    name = _safe_name(output_name, f"{normalized['title'][:24] or '成片'}{suffix}")
    if not name.lower().endswith(suffix):
        name = f"{Path(name).stem}{suffix}"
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
        return {
            "ok": False,
            "code": "render_failed",
            "error": str(exc),
            "_summary": f"渲染没成功：{str(exc)[:120]}",
        }
    except Exception as exc:  # noqa: BLE001
        _cleanup_failed_output(target)
        return {
            "ok": False,
            "code": "render_failed",
            "error": f"{type(exc).__name__}: {exc}",
            "_summary": f"渲染没成功：{str(exc)[:120]}",
        }

    from .media import _save_artifact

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
