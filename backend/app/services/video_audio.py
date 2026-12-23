"""成片自动音轨兜底：任何 mp4 都不能无声（R110 动态配乐基因引擎）。

不再用固定 mood → 固定参数表。这里把配乐拆成连续参数（速度、大小调倾向、
铺底/低音/主音/节奏密度、底鼓比例、音色波形权重、衰减、根音），任意风格词、
风格组合、题材文本与视觉 token 都会按特征原子加权融合出一组参数，再即时合成
原创免版权配乐。未命中的词由稳定哈希投射为连续参数偏移，不回落任何固定音色。
"""

from __future__ import annotations

import array
import hashlib
import math
import os
import re
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any

__all__ = [
    "ensure_video_audio",
    "has_audio_stream",
    "infer_mood",
    "mux_audio",
    "resolve_music_genes",
    "synthesize_bgm",
]

_SR = 44100
_WAVES = ("sine", "triangle", "square", "saw")

#: 中性配乐基线（只作连续参数的零起点，不是某一种情绪/风格预设）。
_NEUTRAL_GENES: dict[str, Any] = {
    "bpm": 92.0,
    "major": 0.52,
    "pad": 0.065,
    "bass": 0.072,
    "lead": 0.060,
    "arp_div": 2,
    "kick": 0.20,
    "decay": 6.8,
    "sparkle": 0.16,
    "root": 62,
    "waves": {"sine": 0.38, "triangle": 0.28, "square": 0.18, "saw": 0.16},
}

#: 配乐特征原子：只描述单一听感特征（速度、明暗、音色、节奏密度、铺底），
#: 可任意叠加组合；未命中的词用稳定哈希投射，不再回落到某套固定 mood 配置。
_MUSIC_CUES: tuple[dict[str, Any], ...] = (
    {"label": "快速", "words": ("快", "快速", "快节奏", "冲刺", "高能", "活力", "律动", "rapid", "fast", "hype", "punchy", "energetic", "upbeat", "lively"),
     "deltas": {"bpm": 18.0, "kick": 0.22, "decay": 2.2, "lead": 0.015, "sparkle": 0.08, "major": 0.08}},
    {"label": "舒缓", "words": ("慢", "缓慢", "舒缓", "安静", "沉稳", "柔和", "治愈", "calm", "slow", "gentle", "soft", "quiet", "chill", "ambient"),
     "deltas": {"bpm": -14.0, "pad": 0.035, "kick": -0.12, "major": 0.05, "lead": -0.01}},
    {"label": "明亮", "words": ("明亮", "欢快", "阳光", "开心", "快乐", "清新", "bright", "happy", "sunny", "major", "cheerful"),
     "deltas": {"major": 0.25, "sparkle": 0.10, "bpm": 4.0}},
    {"label": "暗色", "words": ("暗", "悬疑", "惊悚", "紧张", "压抑", "悲伤", "忧郁", "小调", "冷调", "dark", "tense", "suspense", "mystery", "thriller", "sad", "moody", "minor", "cold"),
     "deltas": {"major": -0.30, "bass": 0.055, "pad": 0.035, "decay": 1.2, "bpm": -2.0, "waves": {"saw": 0.10}}},
    {"label": "暖调", "words": ("暖调", "暖色", "温暖", "warm", "amber", "golden"),
     "deltas": {"major": 0.12, "waves": {"sine": 0.10, "triangle": 0.08}, "bpm": -2.0, "kick": -0.04}},
    {"label": "合成波形", "words": ("电子", "合成", "合成器", "电音", "赛博", "霓虹", "未来", "synth", "cyber", "neon", "digital", "electronic", "edm"),
     "deltas": {"waves": {"saw": 0.35, "sine": -0.05}, "arp_div": 2, "kick": 0.18, "bass": 0.04, "sparkle": 0.12, "decay": 1.5}},
    {"label": "像素", "words": ("像素", "8bit", "8-bit", "街机", "芯片", "红白机", "chiptune", "pixel", "arcade"),
     "deltas": {"waves": {"square": 0.45, "triangle": 0.15, "sine": -0.10}, "bpm": 10.0, "sparkle": 0.18, "decay": 3.0, "lead": 0.04, "major": 0.10}},
    {"label": "轻快弹跳", "words": ("轻快", "跳跃", "俏皮", "可爱", "活泼", "弹跳", "playful", "cute", "bouncy"),
     "deltas": {"major": 0.20, "waves": {"sine": 0.18, "triangle": 0.16, "saw": -0.08}, "kick": -0.16, "decay": -0.8, "sparkle": 0.14}},
    {"label": "宽广铺底", "words": ("电影感", "史诗", "大片", "预告", "宽银幕", "cinematic", "epic", "trailer", "widescreen"),
     "deltas": {"pad": 0.055, "bass": 0.01, "decay": -2.2, "kick": -0.04, "waves": {"sine": 0.20, "saw": 0.05}, "sparkle": -0.02}},
    {"label": "平稳铺陈", "words": ("口播", "旁白", "讲述", "叙述", "朗读", "讲解", "lecture", "editorial", "narration", "narrat", "voiceover", "explain"),
     "deltas": {"bpm": -6.0, "major": 0.08, "kick": -0.14, "lead": 0.01, "pad": 0.025, "waves": {"sine": 0.22}, "sparkle": -0.03, "decay": 0.6}},
    {"label": "温暖", "words": ("温暖", "梦幻", "warm", "dreamy", "ethereal"),
     "deltas": {"pad": 0.03, "waves": {"sine": 0.16}, "kick": -0.04, "bpm": -4.0, "major": 0.06}},
    {"label": "怀旧", "words": ("复古", "怀旧", "胶片", "年代", "老", "vintage", "retro", "nostalgic", "analog"),
     "deltas": {"waves": {"triangle": 0.26, "sine": 0.12}, "major": -0.10, "decay": 0.8, "bpm": -2.0, "sparkle": 0.05}},
    {"label": "宏大", "words": ("宏大", "开阔", "壮丽", "辽阔", "宇宙", "太空", "星空", "orchestral", "wide", "grand", "space", "cosmic"),
     "deltas": {"pad": 0.065, "bass": 0.02, "decay": -1.5, "waves": {"sine": 0.12, "saw": 0.08}, "sparkle": 0.08}},
    {"label": "强击", "words": ("强节奏", "冲击", "燃", "劲爆", "卡点", "strong", "power", "impact"),
     "deltas": {"kick": 0.26, "waves": {"saw": 0.16, "square": 0.10}, "decay": 3.0, "bpm": 10.0}},
    {"label": "五声拨弦", "words": ("古风", "国风", "中国风", "东方", "古典", "水墨", "宣纸", "民乐", "ancient", "chinese", "oriental"),
     "deltas": {"waves": {"sine": 0.16, "triangle": 0.18, "square": -0.08}, "lead": 0.012, "bpm": -4.0, "major": 0.04, "sparkle": 0.03, "decay": 0.5}},
    {"label": "摇摆切分", "words": ("爵士", "蓝调", "慵懒", "jazz", "blues", "swing"),
     "deltas": {"waves": {"saw": 0.18, "triangle": 0.15}, "major": -0.08, "sparkle": 0.08, "bpm": -3.0}},
    {"label": "失真强击", "words": ("摇滚", "金属", "工业", "硬朗", "rock", "metal", "industrial"),
     "deltas": {"waves": {"saw": 0.30, "square": 0.14}, "kick": 0.22, "bpm": 8.0, "decay": 2.0}},
    {"label": "木质泛音", "words": ("原声", "不插电", "木质", "吉他", "民谣", "folk", "acoustic", "unplugged", "guitar"),
     "deltas": {"waves": {"triangle": 0.24, "sine": 0.16}, "pad": 0.01, "kick": -0.06, "decay": 0.3}},
    {"label": "极简", "words": ("极简", "简约", "干净", "留白", "minimal", "clean", "simple"),
     "deltas": {"pad": 0.02, "lead": -0.015, "kick": -0.10, "sparkle": -0.05, "decay": -0.5}},
    {"label": "紧迫", "words": ("急促", "追逐", "紧迫", "urgent", "chase"),
     "deltas": {"bpm": 12.0, "kick": 0.16, "decay": 2.0, "major": -0.12}},
)

_MUSIC_LIMITS: dict[str, tuple[float, float]] = {
    "bpm": (48.0, 188.0), "major": (0.02, 0.98), "pad": (0.02, 0.19),
    "bass": (0.03, 0.18), "lead": (0.015, 0.14), "kick": (0.0, 0.95),
    "decay": (2.4, 14.0), "sparkle": (0.0, 0.82),
}


def _split_music_terms(text: str) -> list[str]:
    parts = [part.strip() for part in re.split(r"[+＋×*\/／,，、|｜&＆\s]+", text) if part.strip()]
    return parts or ([text.strip()] if text.strip() else [])


def _apply_music_delta(acc: dict[str, Any], deltas: dict[str, Any], weight: float) -> None:
    for key, value in deltas.items():
        if key == "waves":
            waves = acc.setdefault("waves", dict(_NEUTRAL_GENES["waves"]))
            for wname, wvalue in (value or {}).items():
                waves[wname] = float(waves.get(wname, 0.0)) + float(wvalue) * weight
        elif key in acc:
            acc[key] = float(acc.get(key, _NEUTRAL_GENES.get(key, 0.0))) + float(value) * weight


def _hash_music_delta(term: str) -> dict[str, Any]:
    digest = hashlib.md5(term.lower().encode("utf-8")).hexdigest()
    nums = [int(digest[i:i + 2], 16) / 255.0 for i in range(0, 26, 2)]
    return {
        "bpm": (nums[0] - 0.5) * 34.0,
        "major": (nums[1] - 0.5) * 0.62,
        "pad": (nums[2] - 0.5) * 0.06,
        "bass": (nums[3] - 0.5) * 0.06,
        "lead": (nums[4] - 0.5) * 0.035,
        "kick": (nums[5] - 0.5) * 0.34,
        "decay": (nums[6] - 0.5) * 4.0,
        "sparkle": (nums[7] - 0.5) * 0.26,
        "arp_div": 4.0 if nums[8] > 0.5 else -2.0,
        "waves": {
            "sine": (nums[9] - 0.5) * 0.34,
            "triangle": (nums[10] - 0.5) * 0.30,
            "square": (nums[11] - 0.5) * 0.28,
            "saw": (nums[12] - 0.5) * 0.30,
        },
    }


def _apply_style_tokens(acc: dict[str, Any], tokens: dict[str, Any] | None) -> None:
    """把视觉 DNA token 连续借给配乐：霓虹/像素/纸张/信息排版各自贡献音色与节奏。"""
    if not isinstance(tokens, dict) or not tokens:
        return
    t = lambda key: float(tokens.get(key) or 0.0)  # noqa: E731
    pixel = 1.0 if tokens.get("pixel") else 0.0
    energy = min(1.0, 0.25 * t("grain") + 0.6 * t("halftone") + 0.5 * t("neon") + 0.4 * t("scanlines") + 0.35 * t("flicker") + pixel * 0.5)
    calm = min(1.0, t("paper") * 1.4 + t("soft") * 0.9 + t("type_led") * 0.6)
    _apply_music_delta(acc, {
        "bpm": 16.0 * energy - 12.0 * calm,
        "kick": 0.18 * energy - 0.08 * calm,
        "decay": 2.2 * energy - 1.0 * calm,
        "pad": 0.035 * calm + 0.02 * t("vignette"),
        "lead": 0.02 * t("halftone") + 0.015 * t("neon") - 0.01 * t("type_led"),
        "sparkle": 0.16 * t("neon") + 0.12 * t("flicker") + 0.08 * t("soft"),
        "major": 0.10 * t("soft") + 0.06 * t("paper") - 0.12 * t("darkness"),
        "waves": {
            "saw": 0.30 * t("neon") + 0.14 * t("halftone"),
            "square": 0.42 * pixel + 0.16 * t("scanlines"),
            "triangle": 0.24 * t("sepia") + 0.18 * t("paper"),
            "sine": 0.18 * t("soft") + 0.10 * t("type_led"),
        },
    }, 1.0)
    if pixel:
        acc["arp_div"] = float(acc.get("arp_div") or 2) + 2.0


def resolve_music_genes(
    style_hint: str = "",
    text_hint: str = "",
    *,
    bpm: float | None = None,
    style_tokens: dict[str, Any] | None = None,
    bed: bool = False,
) -> dict[str, Any]:
    """把任意风格/题材文本与视觉 token 融合成连续配乐参数（完全可复现）。

    `bed=True` 用于旁白铺底：在保留题材速度/大调倾向的前提下，强制关鼓、
    降主音、抬铺底，避免配乐抢人声。
    """
    style_text = str(style_hint or "").strip()
    style_low = style_text.lower()
    text_text = str(text_hint or "")[:2600]
    text_low = text_text.lower()
    acc = dict(_NEUTRAL_GENES)
    acc["waves"] = dict(_NEUTRAL_GENES["waves"])
    labels: list[str] = []
    unknown_terms: list[str] = []
    matched_any = False

    for index, term in enumerate(_split_music_terms(style_text)):
        low = term.lower()
        weight = max(0.55, 1.0 - index * 0.10)
        hits = [cue for cue in _MUSIC_CUES if any(word.lower() in low for word in cue["words"])]
        if hits:
            matched_any = True
            for cue in hits:
                label = str(cue.get("label") or "")
                if label and label not in labels:
                    labels.append(label)
                _apply_music_delta(acc, cue.get("deltas") or {}, weight)
        elif low:
            # 样式文本中未命中的词也是信息：hash 投射，而不是丢弃
            unknown_terms.append(term)
            _apply_music_delta(acc, _hash_music_delta(term), 0.85 * weight)
            matched_any = True

    if text_low:
        for cue in _MUSIC_CUES:
            if any(word.lower() in text_low for word in cue["words"]):
                matched_any = True
                label = str(cue.get("label") or "")
                if label and label not in labels:
                    labels.append(label)
                _apply_music_delta(acc, cue.get("deltas") or {}, 0.34)
        if not style_low and not matched_any:
            _apply_music_delta(acc, _hash_music_delta(text_low[:64]), 0.32)

    _apply_style_tokens(acc, style_tokens)

    if bed:
        # 旁白铺底：不抢字优先于风格特征；速度收在舒缓区间，关掉底鼓，
        # 主音与高频光点压低，只留柔和铺底和稀疏拨弦。
        acc["bpm"] = max(68.0, min(96.0, float(acc.get("bpm", 84.0)) * 0.72 + 82.0 * 0.28))
        acc["kick"] = 0.0
        acc["pad"] = max(0.07, float(acc.get("pad", 0.06)))
        acc["bass"] = min(0.085, float(acc.get("bass", 0.06)))
        acc["lead"] = min(0.038, float(acc.get("lead", 0.04)))
        acc["sparkle"] = min(0.18, float(acc.get("sparkle", 0.1)))
        acc["decay"] = max(3.4, min(7.5, float(acc.get("decay", 6.0))))
        acc["waves"] = {"sine": 0.62, "triangle": 0.28, "square": 0.06, "saw": 0.04}
        # 旁白场景默认偏明亮协和，除非文本明确要求深沉小调
        if "dark" not in style_low and "暗" not in style_low and "小调" not in style_low:
            acc["major"] = max(0.58, float(acc.get("major", 0.62)))

    if not matched_any and not style_text and not text_text:
        labels = ["连续基线"]

    for key, (low_bound, high_bound) in _MUSIC_LIMITS.items():
        acc[key] = max(low_bound, min(high_bound, float(acc.get(key, _NEUTRAL_GENES[key]))))
    bpm_value = float(bpm) if bpm and 40 <= float(bpm) <= 220 else float(acc["bpm"])
    bpm_value = max(48.0, min(188.0, bpm_value))
    acc["bpm"] = bpm_value
    arp_div = 4 if float(acc.get("arp_div") or 2) >= 3.0 else 2
    major = float(acc["major"])
    waves = {name: max(0.0, float((acc.get("waves") or {}).get(name, 0.0))) for name in _WAVES}
    if sum(waves.values()) <= 0:
        waves = dict(_NEUTRAL_GENES["waves"])
    total_w = sum(waves.values())
    waves = {name: value / total_w for name, value in waves.items()}
    seed = int(hashlib.md5((style_low + "|" + text_low[:160] + ("|bed" if bed else "")).encode("utf-8")).hexdigest()[:8], 16)
    mode_text = "明亮大调" if major >= 0.55 else "深沉小调"
    label_terms = labels[:3] or [term[:12] for term in unknown_terms[:2]] or ["连续特征"]
    prefix = "旁白铺底 · " if bed else "原创配乐 · "
    label = f"{prefix}{' × '.join(label_terms)} · {int(round(bpm_value))} BPM · {mode_text}"
    digest = hashlib.md5((style_low + "|" + text_low[:80] + ("|bed" if bed else "")).encode("utf-8")).hexdigest()[:10]
    return {
        "id": f"gen:{digest}",
        "label": label,
        "bpm": round(bpm_value, 1),
        "major": round(major, 3),
        "pad": round(float(acc["pad"]), 4),
        "bass": round(float(acc["bass"]), 4),
        "lead": round(float(acc["lead"]), 4),
        "arp_div": arp_div,
        "kick": round(float(acc["kick"]), 3),
        "decay": round(float(acc["decay"]), 2),
        "sparkle": round(float(acc["sparkle"]), 3),
        "waves": {name: round(value, 4) for name, value in waves.items()},
        "root": 60 + (seed % 5),
        "seed": seed,
        "traits": labels,
        "unknown_terms": unknown_terms,
        "from_style_tokens": bool(style_tokens),
    }


def infer_mood(style_hint: str = "", text_hint: str = "") -> str:
    return str(resolve_music_genes(style_hint, text_hint)["id"])


def _osc(wave_kind: str, phase: float) -> float:
    x = phase % 1.0
    if wave_kind == "square":
        return 0.62 if x < 0.5 else -0.62
    if wave_kind == "saw":
        return 2.0 * x - 1.0
    if wave_kind == "triangle":
        return 4.0 * abs(x - 0.5) - 1.0
    s = math.sin(2.0 * math.pi * x)
    return 0.82 * s + 0.18 * math.sin(4.0 * math.pi * x)


def _osc_mix(waves: dict[str, float], phase: float) -> float:
    total = sum(max(0.0, float(v)) for v in waves.values()) or 1.0
    return sum(_osc(name, phase) * max(0.0, float(weight)) for name, weight in waves.items()) / total


def _midi_hz(note: int) -> float:
    return 440.0 * (2.0 ** ((note - 69) / 12.0))


def _add_tone(
    buf: list[float],
    start_sec: float,
    dur_sec: float,
    freq: float,
    amp: float,
    waves: dict[str, float],
    *,
    attack: float = 0.012,
    release: float = 0.08,
    amp_decay: float = 0.0,
) -> None:
    total = len(buf)
    s0 = max(0, int(start_sec * _SR))
    if s0 >= total:
        return
    n = min(int(dur_sec * _SR), total - s0)
    if n <= 0:
        return
    a_n = max(1, int(attack * _SR))
    r_n = max(1, int(release * _SR))
    two_pi_f = 2.0 * math.pi * freq / _SR
    for i in range(n):
        env = 1.0
        if i < a_n:
            env = i / a_n
        if i > n - r_n:
            env = min(env, max(0.0, (n - i) / r_n))
        if amp_decay > 0:
            env *= math.exp(-amp_decay * i / _SR)
        phase = (two_pi_f * i) / (2.0 * math.pi)
        buf[s0 + i] += amp * env * _osc_mix(waves, phase)


def _scale_chords(root: int, major: bool, seed: int = 0) -> list[tuple[int, int, int]]:
    """按根音、大小调与 seed 即时生成和弦进行（由 seed 连续推导，不维护固定进行表）。"""
    major_scale = (0, 2, 4, 5, 7, 9, 11)
    minor_scale = (0, 2, 3, 5, 7, 8, 10)
    scale = major_scale if major else minor_scale
    state = (seed * 2654435761 + root * 40503 + (1 if major else 7)) & 0xFFFFFFFF
    count = 4 + (state % 3)  # 4–6 小节循环，随输入变化

    def next_step() -> int:
        nonlocal state
        state = (state * 1664525 + 1013904223) & 0xFFFFFFFF
        return (state >> 16) % 7

    # 首拍固定从主和弦出发提供稳定锚点，后续级数由连续状态机选择，避免固定模板感。
    steps = [0]
    for _ in range(count - 1):
        candidate = next_step()
        if candidate == steps[-1]:
            candidate = (candidate + 1 + next_step() % 3) % 7
        steps.append(candidate)
    prog: list[tuple[int, int, int]] = []
    for index, step in enumerate(steps):
        triad_steps = (step, step + 2, step + 4)
        chord = []
        for deg in triad_steps:
            semi = scale[deg % 7] + 12 * (deg // 7)
            chord.append(root + semi)
        prog.append((chord[0], chord[1], chord[2]))
    return prog


def synthesize_bgm(
    duration_sec: float,
    mood: str = "ambient",
    out_path: str | Path | None = None,
    *,
    genes: dict[str, Any] | None = None,
    bed: bool = False,
) -> Path:
    """按配乐基因即时合成一段原创免版权配乐 WAV（立体声 48kHz）。

    R119 起优先走 NumPy 协和合成内核（`video_music_bed`），失败才退回旧版
    纯 Python 逐采样实现；`bed=True` 时输出无鼓点、低速、轻拨弦的旁白铺底。
    """
    if isinstance(mood, dict):
        genes = genes or mood
    if genes is None:
        genes = resolve_music_genes(str(mood or ""), bed=bed)
    if out_path is None:
        tmp = tempfile.NamedTemporaryFile(prefix="bgm_", suffix=".wav", delete=False)
        out = Path(tmp.name)
        tmp.close()
    else:
        out = Path(out_path)
    try:
        from .video_music_bed import synthesize_music_file

        return synthesize_music_file(duration_sec, genes, out, bed=bed)
    except Exception:  # noqa: BLE001
        pass
    cfg = dict(_NEUTRAL_GENES)
    cfg.update({key: genes.get(key, _NEUTRAL_GENES.get(key)) for key in cfg if key in genes})
    cfg["waves"] = genes.get("waves") or dict(_NEUTRAL_GENES["waves"])
    dur = max(2.5, float(duration_sec or 20.0))
    dur = min(300.0, dur + 0.4)
    n_samples = int(dur * _SR)
    buf: list[float] = [0.0] * n_samples
    bpm = float(genes.get("bpm") or cfg.get("bpm") or 84.0)
    beat = 60.0 / max(40.0, bpm)
    chord_beats = 4.0
    chord_sec = beat * chord_beats
    major = float(genes.get("major") if genes.get("major") is not None else cfg.get("major", 0.7)) >= 0.55
    prog = _scale_chords(int(genes.get("root") or 60), major, int(genes.get("seed") or 0))
    waves = cfg["waves"]
    decay = float(cfg.get("decay") or 6.5)
    sparkle = float(cfg.get("sparkle") or 0.0)

    # 1) 和弦铺底（长音，慢起慢落）
    idx = 0
    t = 0.0
    while t < dur:
        chord = prog[idx % len(prog)]
        seg = min(chord_sec, dur - t)
        for j, note in enumerate(chord):
            _add_tone(
                buf, t, seg, _midi_hz(note), float(cfg["pad"]) * (0.9 if j else 1.0),
                {"sine": 1.0}, attack=min(0.35, seg * 0.25), release=min(0.45, seg * 0.3),
            )
        _add_tone(buf, t, seg, _midi_hz(chord[0] - 12), float(cfg["bass"]), {"sine": 1.0}, attack=0.04, release=0.18)
        t += chord_sec
        idx += 1

    # 2) 分解和弦/旋律（节奏密度与衰减来自基因）
    div = max(1, int(cfg["arp_div"]))
    step_sec = beat / div
    step = 0
    t = 0.0
    while t < dur:
        chord = prog[(int(t / chord_sec)) % len(prog)]
        tones = list(chord) + [chord[0] + 12]
        if sparkle >= 0.4 and step % 8 == 6:
            note = tones[(step + 2) % len(tones)] + 12
            amp = float(cfg["lead"]) * 0.7
        else:
            note = tones[step % len(tones)] + (12 if sparkle >= 0.3 and step % 4 == 2 else 0)
            amp = float(cfg["lead"]) * (1.0 if step % 4 == 0 else 0.72)
        _add_tone(
            buf, t, step_sec * (1.15 if waves.get("square", 0) >= 0.4 else 1.6), _midi_hz(note), amp,
            waves, attack=0.006, release=min(0.12, step_sec * 0.5),
            amp_decay=decay,
        )
        step += 1
        t += step_sec

    # 3) 节拍：按 kick 强度决定底鼓频率（每 2 拍或每拍轻击，不做尖锐噪声）
    kick_level = float(cfg.get("kick") or 0.0)
    if kick_level > 0.12:
        t = 0.0
        kick_every = 1.0 if kick_level >= 0.7 else 2.0
        while t < dur:
            kick_n = int(0.14 * _SR)
            s0 = int(t * _SR)
            n = min(kick_n, n_samples - s0)
            if n > 0:
                for i in range(n):
                    tt = i / _SR
                    freq_sweep = 58.0 + 80.0 * math.exp(-tt * 42.0)
                    phase = 2.0 * math.pi * freq_sweep * tt
                    env = math.exp(-tt * 24.0)
                    buf[s0 + i] += 0.16 * kick_level * env * math.sin(phase)
            t += beat * kick_every

    # 4) 全局淡入淡出 + 归一化
    fade_in = int(0.45 * _SR)
    fade_out = int(0.9 * _SR)
    for i in range(min(fade_in, n_samples)):
        buf[i] *= i / max(1, fade_in)
    for i in range(min(fade_out, n_samples)):
        buf[n_samples - 1 - i] *= i / max(1, fade_out)
    peak = max(1e-6, max(abs(v) for v in buf))
    gain = min(2.2, 0.78 / peak)

    delay_n = int(0.009 * _SR)
    frames = array.array("h")
    append = frames.append
    for i in range(n_samples):
        left = max(-1.0, min(1.0, buf[i] * gain))
        rv = buf[i - delay_n] if i >= delay_n else 0.0
        right = max(-1.0, min(1.0, rv * gain * 0.94))
        append(int(left * 32767))
        append(int(right * 32767))

    if out_path is None:
        tmp = tempfile.NamedTemporaryFile(prefix="bgm_", suffix=".wav", delete=False)
        out = Path(tmp.name)
        tmp.close()
    else:
        out = Path(out_path)
        out.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(_SR)
        wf.writeframes(frames.tobytes())
    return out


def _ffmpeg_exe() -> str:
    """按环境变量、PATH、Python 依赖、Remotion 运行时顺序定位 ffmpeg，不写死盘符。"""
    env_exe = str(os.environ.get("OFFICE_AGENT_FFMPEG") or "").strip()
    if env_exe and Path(env_exe).is_file():
        return env_exe
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).is_file():
            return exe
    except Exception:  # noqa: BLE001
        pass
    runtime_dir = Path(__file__).resolve().parents[2] / "media_runtime" / "node_modules"
    candidates = sorted(runtime_dir.glob("**/ffmpeg.exe")) + sorted(runtime_dir.glob("**/ffmpeg"))
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return "ffmpeg"


def has_audio_stream(path: str | Path) -> bool:
    """用 ffmpeg -i 的 stderr 判断文件里是否存在音频流。"""
    target = Path(path)
    if not target.is_file() or target.stat().st_size < 512:
        return False
    try:
        proc = subprocess.run(
            [_ffmpeg_exe(), "-hide_banner", "-i", str(target)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=25,
        )
        return "Audio:" in (proc.stderr or "")
    except Exception:  # noqa: BLE001
        return False


def mux_audio(video_path: str | Path, audio_path: str | Path) -> bool:
    """把配乐无损封装进 mp4（视频流 copy，仅编码 AAC 音轨）。"""
    video = Path(video_path)
    if video.suffix.lower() != ".mp4" or not video.is_file():
        return False
    out = video.with_name(video.stem + ".audio_tmp.mp4")
    try:
        proc = subprocess.run(
            [
                _ffmpeg_exe(), "-y", "-hide_banner", "-loglevel", "error",
                "-i", str(video), "-i", str(audio_path),
                "-map", "0:v:0", "-map", "1:a:0",
                "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-ar", "44100",
                "-shortest", "-movflags", "+faststart", str(out),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
        if proc.returncode != 0 or not out.is_file() or out.stat().st_size < 1024:
            if out.exists():
                out.unlink(missing_ok=True)
            return False
        os.replace(out, video)
        return True
    except Exception:  # noqa: BLE001
        try:
            out.unlink(missing_ok=True)
        except Exception:  # noqa: BLE001
            pass
        return False


def ensure_video_audio(
    video_path: str | Path,
    *,
    duration_sec: float = 0.0,
    style_hint: str = "",
    text_hint: str = "",
    bpm: float | None = None,
    genes: dict[str, Any] | None = None,
    style_tokens: dict[str, Any] | None = None,
    bed: bool | None = None,
) -> dict[str, Any]:
    """确保成片有声音：已有音轨保留；没有就按配乐基因即时合成并封装。"""
    path = Path(video_path)
    if path.suffix.lower() != ".mp4":
        return {"has_audio": False, "added": False, "skipped": True, "reason": "not_mp4"}
    if has_audio_stream(path):
        return {"has_audio": True, "added": False, "mood": "", "label": "保留成片原声/配乐"}
    hint_all = f"{style_hint} {text_hint}".lower()
    if bed is None:
        bed = any(word in hint_all for word in ("旁白", "口播", "解说", "讲解", "narration", "voiceover"))
    resolved = (
        dict(genes)
        if isinstance(genes, dict) and genes
        else resolve_music_genes(style_hint, text_hint, bpm=bpm, style_tokens=style_tokens, bed=bool(bed))
    )
    mood = str(resolved.get("id") or "original")
    label = str(resolved.get("label") or "原创配乐")
    bgm: Path | None = None
    try:
        bgm = synthesize_bgm(duration_sec or 20.0, genes=resolved, bed=bool(bed))
        ok = mux_audio(path, bgm)
        if not ok:
            return {
                "has_audio": False,
                "added": False,
                "mood": mood,
                "label": label,
                "genes": resolved,
                "error": "配乐封装失败（ffmpeg 未成功写入音轨）",
            }
        verified = has_audio_stream(path)
        return {
            "has_audio": verified,
            "added": verified,
            "mood": mood,
            "label": label,
            "genes": resolved,
            "error": "" if verified else "封装后仍未检测到音轨",
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "has_audio": False, "added": False, "mood": mood, "label": label,
            "genes": resolved, "error": f"{type(exc).__name__}: {exc}",
        }
    finally:
        if bgm is not None:
            try:
                bgm.unlink(missing_ok=True)
            except Exception:  # noqa: BLE001
                pass