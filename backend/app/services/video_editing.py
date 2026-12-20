"""剪辑风格手册与音乐节拍对齐（R77 参考片内化）。

把参考片里真正可复用的剪辑语言拆成 6 个风格档位，供 `media.create_video` 的
`spec.edit_style` 选择；同时提供可选的音乐节拍检测，让快剪镜头对齐节拍
（`spec.beat_sync=true` + `spec.audio`），而不是每镜平均切。

设计原则和导演统筹一致：风格是建议与约束，不是花活菜单。所有档位都强调
「先内容与情绪，再技巧」；节拍对齐只改 montage 的内部段落时长，并把结果
写入 `spec["beat_sync"]`，不做隐式黑盒变速。
"""

from __future__ import annotations

import math
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

#: 每个档位是参考片拆解后抽象出的可执行约束，不绑定具体某条片子。
EDITING_PROFILES: dict[str, dict[str, Any]] = {
    "cinematic_verite": {
        "name": "电影感人文纪实",
        "energy": "medium",
        "cut_rhythm": "镜头 1.2–2.4s，按情绪呼吸；高潮可连续 1s 快切，前后留 2s+ 停顿",
        "transitions": ["cut", "fade", "zoom"],
        "avoid": ["flash", "glitch", "spin", "flip", "blinds"],
        "camera": "轻推/轻摇/手持；全片 1–2 次强运镜，可留一个慢动作或黑白段落作换气",
        "text": "少字：全片只留 1 个主标题/地点/时间；字幕退到底部或角落，不遮脸",
        "audio": "音乐 + 环境声；无旁白时保留现场声，旁白时音乐压低让位",
        "structure": "环境建立 → 人物近景 → 事件/动作 → 情绪高点 → 收束留白",
    },
    "beat_pulse": {
        "name": "节拍卡点",
        "energy": "high",
        "cut_rhythm": "快剪单段对齐 1–3 拍（约 0.8–1.5s，且 ≥1.2s）；主歌段落仍留 2s+ 停顿",
        "transitions": ["cut", "zoom", "slide-left", "slide-right", "flash"],
        "avoid": ["spin", "flip", "glitch"],
        "camera": "快剪内用 pulse 卡点缩放/轻推，幅度 ≤6%；非快剪镜头固定或轻推",
        "text": "每段只留 2–6 字关键词；大字压在安全区，别每段换字体/位置",
        "audio": "先有音乐再剪：按节拍落切点，音乐重拍给动作/转场，不要盖住口播",
        "structure": "强拍开场 → 分层快剪 → 一次停顿/慢镜换气 → 强拍收尾",
    },
    "travel_flash": {
        "name": "旅拍闪白与画框分屏",
        "energy": "high",
        "cut_rhythm": "主体远景每景 0.8–1.4s；闪白/分屏只在高潮段用，前后各留一拍静景",
        "transitions": ["flash", "wipe-left", "blinds", "diagonal", "fade"],
        "avoid": ["glitch", "spin"],
        "camera": "风景固定或慢移；分屏/画框内微推，保持地平线稳定",
        "text": "全片一个居中衬线大标题（可配副标题），字距拉开；内页不叠说明文",
        "audio": "音乐起伏与闪白同步；转场前留半拍静音/弱拍，避免连续闪白",
        "structure": "定场大景 + 标题 → 多景别快闪 → 一次分屏/画框展开 → 标题回扣",
    },
    "street_grade": {
        "name": "街头漫游与调色向",
        "energy": "mellow",
        "cut_rhythm": "镜头 1.0–1.8s，跟脚步/车流/环境声走；允许 2s+ 的静态观察镜头",
        "transitions": ["cut", "fade", "whip-left", "whip-right"],
        "avoid": ["flash", "blinds", "glitch", "flip", "spin"],
        "camera": "手持呼吸/轻摇/跟拍；少量失焦或反光前景，保留街头临场感",
        "text": "几乎无字：最多片头/片尾一处小字地点；让画面自己说话",
        "audio": "街头环境声为主，音乐选低饱和氛围；转场用声音先入（J-cut）",
        "structure": "街头空镜 → 人物背影/局部 → 生活细节 → 车流/人群 → 回到街景",
    },
    "creative_portal": {
        "name": "创意蒙版转场",
        "energy": "medium",
        "cut_rhythm": "常规镜头 1.5–2.5s；全片只设计 1 次门户式大转场作为记忆点",
        "transitions": ["iris", "diagonal", "flash", "wipe-left"],
        "avoid": ["blinds", "glitch", "spin", "flip"],
        "camera": "大转场前固定或轻推，把观众视线引到遮罩中心；其余镜头克制",
        "text": "标题只在开场/结尾出现一次；转场过程不叠说明文字",
        "audio": "转场点配音乐重音或一次呼吸式留白，不要全程高能",
        "structure": "现实场景 → 发现「入口/瞳孔/花瓣」→ 遮罩扩张进入下一空间 → 回到主题",
    },
    "tutorial_voice": {
        "name": "教程口播与演示",
        "energy": "calm",
        "cut_rhythm": "跟口播语义切，每 2.5–5s 一个信息节拍；操作步骤可 1.5s 快切，结论页停 3s+",
        "transitions": ["cut", "slide-left", "wipe-left", "fade"],
        "avoid": ["flash", "glitch", "spin", "flip", "zoom-blur"],
        "camera": "固定/极轻推；屏幕演示和图表保持稳定，不用手持/环绕",
        "text": "旁白字幕短句；关键词用强调色高亮 4–8 字，一步只讲一件事",
        "audio": "人声优先：口播清晰，配乐压到 -22~-26dB；步骤提示音可点一下",
        "structure": "问题/目标 → 准备 → 分步演示 → 易错点 → 总结/行动",
    },
}

EDIT_STYLE_ALIASES: dict[str, str] = {
    "cinematic_verite": "cinematic_verite",
    "cinematic": "cinematic_verite",
    "人文纪实": "cinematic_verite",
    "电影人文": "cinematic_verite",
    "电影混剪": "cinematic_verite",
    "旅拍混剪": "cinematic_verite",
    "纪实混剪": "cinematic_verite",
    "beat_pulse": "beat_pulse",
    "卡点": "beat_pulse",
    "节拍卡点": "beat_pulse",
    "踩点": "beat_pulse",
    "快剪卡点": "beat_pulse",
    "动感卡点": "beat_pulse",
    "travel_flash": "travel_flash",
    "旅拍闪白": "travel_flash",
    "闪白旅拍": "travel_flash",
    "画框分屏": "travel_flash",
    "蒙版分屏": "travel_flash",
    "street_grade": "street_grade",
    "街头漫游": "street_grade",
    "街头调色": "street_grade",
    "调色向": "street_grade",
    "胶片街拍": "street_grade",
    "creative_portal": "creative_portal",
    "创意合成": "creative_portal",
    "创意转场": "creative_portal",
    "蒙版转场": "creative_portal",
    "瞳孔转场": "creative_portal",
    "门户转场": "creative_portal",
    "tutorial_voice": "tutorial_voice",
    "教程口播": "tutorial_voice",
    "口播教程": "tutorial_voice",
    "知识讲解": "tutorial_voice",
    "教程演示": "tutorial_voice",
}

#: 自动推断时，哪些视觉风格天然适合节拍卡点。
_BEAT_STYLES = {"motion", "comic", "cyberpunk", "pixel"}


def normalize_edit_style(raw: Any) -> str:
    """把中英文别名规整成 6 个档位之一；空值或未知值返回空串。"""
    text = str(raw or "").strip()
    if not text:
        return ""
    key = text.lower().replace(" ", "_").replace("-", "_")
    if key in EDIT_STYLE_ALIASES:
        return EDIT_STYLE_ALIASES[key]
    return EDIT_STYLE_ALIASES.get(text, "")


def infer_edit_style(template: str, style_id: str) -> str:
    """没写 edit_style 时，按片型/风格给一个最保守的默认档位。"""
    if template in {"tutorial", "data"}:
        return "tutorial_voice"
    if style_id in _BEAT_STYLES:
        return "beat_pulse"
    if template == "social":
        return "street_grade"
    return "cinematic_verite"


def resolve_editing_profile(spec: dict[str, Any], *, template: str, style_id: str) -> dict[str, Any]:
    """读取 spec.edit_style 并返回可直接写入 spec['editing'] 的档位说明。"""
    explicit_raw = spec.get("edit_style") or spec.get("editing_style") or spec.get("剪辑风格") or ""
    explicit_id = normalize_edit_style(explicit_raw)
    profile_id = explicit_id or infer_edit_style(template, style_id)
    profile = EDITING_PROFILES.get(profile_id) or EDITING_PROFILES["cinematic_verite"]
    return {
        "id": profile_id,
        "name": profile["name"],
        "inferred": not bool(explicit_id),
        "energy": profile["energy"],
        "cut_rhythm": profile["cut_rhythm"],
        "transitions": list(profile["transitions"]),
        "avoid": list(profile["avoid"]),
        "camera": profile["camera"],
        "text": profile["text"],
        "audio": profile["audio"],
        "structure": profile["structure"],
    }


def editing_summary(spec: dict[str, Any]) -> str:
    """给工具结果/日志用的一句剪辑风格说明。"""
    info = spec.get("editing") or {}
    if not isinstance(info, dict) or not info.get("id"):
        return ""
    head = f"剪辑风格：{info.get('name') or info['id']}"
    if info.get("inferred"):
        head += "（按片型自动匹配）"
    rhythm = str(info.get("cut_rhythm") or "").strip()
    return f"{head}，{rhythm}" if rhythm else head


def _ffmpeg_exe() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # noqa: BLE001 - 没有 ffmpeg 时上层降级为不卡点
        return ""


def _decode_audio(audio_path: str, sr: int = 22050, max_seconds: float = 90.0) -> Any:
    """用 ffmpeg 解成单声道 float32；失败返回 None，不抛给渲染链。"""
    ffmpeg = _ffmpeg_exe()
    if not ffmpeg or not Path(audio_path).is_file():
        return None
    try:
        import numpy as np

        proc = subprocess.run(
            [
                ffmpeg,
                "-v",
                "error",
                "-t",
                str(max_seconds),
                "-i",
                str(audio_path),
                "-f",
                "s16le",
                "-ac",
                "1",
                "-ar",
                str(sr),
                "-",
            ],
            capture_output=True,
            timeout=30,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout:
            return None
        return np.frombuffer(proc.stdout, dtype=np.int16).astype(np.float32) / 32768.0
    except Exception:  # noqa: BLE001
        return None


def estimate_bpm(audio_path: str, *, sr: int = 22050) -> dict[str, Any] | None:
    """轻量 BPM 估计：频谱通量 + 自相关，范围 70–180 BPM。

    只用于“有音乐且用户要求卡点”的场景；识别不稳定时返回 None，由上层跳过，
    宁可不卡点也不强行乱切。
    """
    samples = _decode_audio(audio_path, sr=sr)
    if samples is None or len(samples) < sr * 2:
        return None
    try:
        import numpy as np
    except Exception:  # noqa: BLE001
        return None
    hop, win = 256, 1024
    frame_count = 1 + (len(samples) - win) // hop
    if frame_count < 12:
        return None
    window = np.hanning(win).astype(np.float32)
    # 分块做 FFT，避免长音频一次性构造大矩阵占内存。
    flux = np.zeros(frame_count - 1, dtype=np.float32)
    prev_mag = None
    for i in range(frame_count):
        seg = samples[i * hop : i * hop + win] * window
        mag = np.abs(np.fft.rfft(seg))
        if prev_mag is not None:
            flux[i - 1] = float(np.maximum(0.0, mag - prev_mag).sum())
        prev_mag = mag
    peak = float(flux.max())
    if peak <= 1e-9:
        return None
    flux = flux / peak
    frame_rate = sr / hop
    centered = flux - float(flux.mean())
    ac = np.correlate(centered, centered, mode="full")[len(centered) - 1 :]
    if ac[0] <= 1e-9:
        return None
    best_lag = 0
    best_score = -1.0
    for bpm in range(70, 181):
        lag = int(round(frame_rate * 60.0 / bpm))
        if 0 < lag < len(ac):
            score = float(ac[lag] / ac[0])
            if score > best_score:
                best_score = score
                best_lag = lag
    if best_lag <= 0:
        return None
    # 用相邻三点自相关做抛物线插值，把整数帧 lag 细化到亚帧精度。
    refined_lag = float(best_lag)
    if 0 < best_lag < len(ac) - 1:
        y0, y1, y2 = float(ac[best_lag - 1]), float(ac[best_lag]), float(ac[best_lag + 1])
        denom = y0 - 2 * y1 + y2
        if abs(denom) > 1e-9:
            refined_lag = best_lag + max(-0.5, min(0.5, 0.5 * (y0 - y2) / denom))
    bpm = 60.0 * frame_rate / max(1e-6, refined_lag)
    # 半拍/倍拍校验：取 70–180 内更合理的一档。
    while bpm < 70:
        bpm *= 2
    while bpm > 180:
        bpm /= 2
    # 置信度：峰值自相关相对二阶差分的比值，弱于阈值则不硬猜。
    baseline = float(np.median(np.abs(np.diff(ac[: max(2, best_lag * 2)]))))
    confidence = float(best_score / (baseline + 1e-9)) if baseline > 0 else 0.0
    return {
        "bpm": round(float(bpm), 1),
        "beat_seconds": round(60.0 / bpm, 3),
        "confidence": round(min(99.0, confidence), 2),
        "score": round(best_score, 3),
    }


def _truthy_beat_sync(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, dict):
        return bool(value.get("enabled", True))
    return str(value or "").strip().lower() in {"1", "true", "yes", "on", "auto", "beats"}


def beat_sync_summary(spec: dict[str, Any]) -> str:
    info = spec.get("beat_sync") or {}
    if not isinstance(info, dict) or not info.get("enabled"):
        return ""
    notes = [str(item) for item in info.get("notes") or [] if item]
    head = f"音乐卡点：约 {info.get('bpm')} BPM（每拍 {info.get('beat_seconds')}s）"
    if notes:
        return f"{head}，{'；'.join(notes)}"
    return head


def apply_beat_sync(spec: dict[str, Any], audio_path: str | None = None) -> dict[str, Any]:
    """按音乐节拍对齐快剪段落（只改 montage 的时长，并写入 spec['beat_sync']）。

    - 需要 spec.beat_sync 为真，或有显式 spec.bpm；
    - BPM 优先用 spec.bpm，其次从音频估计；没有稳定结果就保持原样并记录原因；
    - 快剪每段对齐到整数拍且 ≥ MONTAGE_CLIP_MIN_HOLD（1.2s），避免为卡点又切碎。
    """
    from .video_director import MONTAGE_CLIP_MIN_HOLD

    raw_sync = spec.get("beat_sync")
    raw_bpm = spec.get("bpm")
    if isinstance(raw_sync, dict) and raw_bpm is None:
        raw_bpm = raw_sync.get("bpm")
    if not (_truthy_beat_sync(raw_sync) or raw_bpm not in (None, "")):
        return {}

    bpm: float | None = None
    source = "manual"
    confidence = 99.0
    if raw_bpm not in (None, ""):
        try:
            candidate = float(raw_bpm)
            if 40.0 <= candidate <= 220.0:
                bpm = candidate
        except (TypeError, ValueError):
            bpm = None
    if bpm is None and audio_path:
        detected = estimate_bpm(audio_path)
        if detected and float(detected.get("confidence") or 0) >= 0.9:
            bpm = float(detected["bpm"])
            confidence = float(detected.get("confidence") or 0)
            source = "audio"
    if bpm is None:
        info = {
            "enabled": False,
            "reason": "没有可用音频或未识别到稳定节拍，保持原时长",
            "notes": ["未强行卡点"],
        }
        spec["beat_sync"] = info
        return info

    beat = 60.0 / bpm
    aligned: list[dict[str, Any]] = []
    notes: list[str] = []
    for index, scene in enumerate(spec.get("scenes") or []):
        if not isinstance(scene, dict) or scene.get("type") != "montage":
            continue
        clips = scene.get("clips") or []
        clip_count = max(1, len(clips))
        try:
            old_total = float(scene.get("duration") or 0)
        except (TypeError, ValueError):
            old_total = 0.0
        old_per_clip = old_total / clip_count if old_total else MONTAGE_CLIP_MIN_HOLD
        beats_per_clip = max(1, int(math.ceil(max(MONTAGE_CLIP_MIN_HOLD, old_per_clip) / beat - 1e-6)))
        beats_per_clip = min(8, beats_per_clip)
        new_total = round(clip_count * beats_per_clip * beat, 2)
        if abs(new_total - old_total) >= 0.05:
            scene["duration"] = new_total
            aligned.append(
                {
                    "scene": index + 1,
                    "clips": clip_count,
                    "beats_per_clip": beats_per_clip,
                    "from": round(old_total, 2),
                    "to": new_total,
                }
            )
            notes.append(f"快剪 {clip_count} 段对齐 {beats_per_clip} 拍/段，{old_total:.2f}s → {new_total:.2f}s")
    info = {
        "enabled": True,
        "bpm": round(bpm, 1),
        "beat_seconds": round(beat, 3),
        "source": source,
        "confidence": round(confidence, 2),
        "aligned": aligned,
        "notes": notes,
    }
    spec["beat_sync"] = info
    return info