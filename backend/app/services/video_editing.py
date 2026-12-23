"""剪辑基因合成引擎与音乐节拍对齐（R111 去静态化）。

这里不再维护「几套固定剪辑风格 + 固定说明文案」的白名单。剪辑只由 10 维连续基因
（能量、切镜速率、文字密度、运镜强度、节拍亲和、纪实感、精致度、炫技度、口播权重、
稳定性）描述：视觉风格 DNA、片型节奏、显式剪辑描述词都会映射成基因增量，
完全陌生的词也会用稳定哈希投射成连续基因，因此任意组合都能生成新的剪辑档案。

剪辑说明、镜头时长、字体密度、运镜建议、声音策略与结构都会由基因数值 + 实际分镜
即时生成，不再出现「tutorial 就写分步演示 / data 就写结论先行」这类硬编码文案。

同时保留音乐节拍检测与对齐能力：`spec.beat_sync=true` + `spec.audio` 时只改快剪内部
段落时长并写入 `spec["beat_sync"]`，不做隐式黑盒变速。
"""

from __future__ import annotations

import hashlib
import math
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

#: 剪辑基因维度（0~1）。所有风格、片型、显式剪辑描述、未知词最终都落到这一个向量空间。
GENE_KEYS: tuple[str, ...] = (
    "energy", "cut_rate", "text_density", "camera_energy", "beat_affinity",
    "organic", "polish", "flashy", "voice_focus", "stability",
)

#: 中性基线（不是某种风格，只作为未命中特征时的零起点）。
_GENE_NEUTRAL: dict[str, float] = {key: 0.45 for key in GENE_KEYS}

#: 剪辑特征原子：只描述一种可叠加的「剪辑动作/节奏倾向」，不绑定成品风格名、
#: 内容题材或固定文案；未命中的任意词由哈希投射成连续基因偏移。
_EDIT_CUES: tuple[dict[str, Any], ...] = (
    {"key": "beat_pulse", "label": "节拍卡点",
     "words": ("卡点", "踩点", "节拍", "鼓点", "强拍", "beat", "pulse", "rhythm", "sync", "onbeat"),
     "deltas": {"energy": 0.10, "cut_rate": 0.16, "beat_affinity": 0.38, "flashy": 0.06}},
    {"key": "fast_cut", "label": "快节奏",
     "words": ("快剪", "快节奏", "快切", "快闪", "高能", "燃", "劲爆", "动感", "冲击", "fast", "hype", "energetic", "punchy", "dynamic", "rapid"),
     "deltas": {"energy": 0.24, "cut_rate": 0.26, "flashy": 0.10, "camera_energy": 0.08}},
    {"key": "calm", "label": "舒缓",
     "words": ("慢", "舒缓", "安静", "沉稳", "治愈", "克制", "留白", "calm", "slow", "gentle", "soft", "chill", "quiet"),
     "deltas": {"energy": -0.22, "cut_rate": -0.18, "stability": 0.14, "flashy": -0.08}},
    {"key": "realistic_raw", "label": "纪实自然",
     "words": ("纪实", "写实", "真实", "自然", "跟拍", "实拍", "documentary", "verite", "realistic", "raw", "cinema-verite"),
     "deltas": {"organic": 0.30, "camera_energy": 0.14, "flashy": -0.12, "polish": -0.04}},
    {"key": "handheld_roam", "label": "手持移动",
     "words": ("手持", "跟拍", "漫游", "移动镜头", "肩扛", "handheld", "roam", "tracking", "steadicam"),
     "deltas": {"organic": 0.24, "camera_energy": 0.22, "cut_rate": 0.04, "polish": -0.06}},
    {"key": "narration_guided", "label": "人声引导",
     "words": ("口播", "旁白", "解说", "讲述", "朗读", "人声", "语音", "voiceover", "narration", "narrat", "voice", "spoken"),
     "deltas": {"text_density": 0.30, "voice_focus": 0.32, "stability": 0.20, "flashy": -0.16, "cut_rate": -0.08, "energy": -0.08}},
    {"key": "split_flash", "label": "分屏闪切",
     "words": ("闪白", "闪切", "分屏", "双屏", "画框", "flash", "split-frame", "splitscreen"),
     "deltas": {"energy": 0.14, "cut_rate": 0.12, "flashy": 0.26, "camera_energy": 0.16, "organic": 0.10}},
    {"key": "mask_transition", "label": "遮罩转场",
     "words": ("遮罩", "蒙版", "转场", "portal", "mask", "transition"),
     "deltas": {"polish": 0.20, "flashy": 0.20, "energy": 0.06, "camera_energy": 0.06}},
    {"key": "composed_polish", "label": "稳重精致",
     "words": ("电影感", "大片", "史诗", "预告", "cinematic", "epic", "movie"),
     "deltas": {"polish": 0.24, "stability": 0.08, "camera_energy": 0.06, "cut_rate": -0.04}},
    {"key": "kinetic_tech", "label": "科技律动",
     "words": ("未来", "赛博", "霓虹", "故障", "炫", "花哨", "cyber", "neon", "futuristic", "tech", "glitch", "flashy", "edgy"),
     "deltas": {"flashy": 0.24, "energy": 0.14, "polish": 0.10, "cut_rate": 0.08}},
    {"key": "minimal", "label": "极简克制",
     "words": ("极简", "简约", "干净", "留白", "克制", "minimal", "clean", "simple"),
     "deltas": {"text_density": -0.08, "polish": 0.16, "flashy": -0.18, "stability": 0.14}},
    {"key": "formal_order", "label": "秩序规范",
     "words": ("稳重", "正式", "严谨", "规范", "有序", "formal", "order", "structured"),
     "deltas": {"stability": 0.24, "flashy": -0.18, "polish": 0.12, "voice_focus": 0.06}},
    {"key": "playful_bounce", "label": "轻快跳跃",
     "words": ("活泼", "轻快", "可爱", "俏皮", "弹跳", "playful", "cute", "bouncy"),
     "deltas": {"energy": 0.08, "stability": 0.10, "flashy": 0.04, "cut_rate": 0.04}},
    {"key": "montage_mix", "label": "蒙太奇混剪",
     "words": ("蒙太奇", "混剪", "montage", "remix", "compilation"),
     "deltas": {"cut_rate": 0.22, "energy": 0.14, "beat_affinity": 0.14}},
    {"key": "contrast", "label": "对比拆解",
     "words": ("对比", "对照", "拆解", "compare", "versus", "vs", "breakdown"),
     "deltas": {"text_density": 0.16, "cut_rate": 0.08, "stability": 0.10}},
)

#: 通用转场候选的特征向量（不是某风格的专属清单，每次按基因打分排序取前几名）。
_TRANSITION_TRAITS: dict[str, dict[str, float]] = {
    "cut": {"speed": 0.95, "flashy": 0.0, "organic": 0.5, "polish": 0.4, "stability": 0.85, "precision": 0.9},
    "fade": {"speed": 0.15, "flashy": 0.0, "organic": 0.9, "polish": 0.75, "stability": 0.95, "precision": 0.5},
    "zoom": {"speed": 0.7, "flashy": 0.35, "organic": 0.35, "polish": 0.75, "stability": 0.6, "precision": 0.75},
    "slide-left": {"speed": 0.7, "flashy": 0.25, "organic": 0.2, "polish": 0.65, "stability": 0.7, "precision": 0.85},
    "slide-right": {"speed": 0.7, "flashy": 0.25, "organic": 0.2, "polish": 0.65, "stability": 0.7, "precision": 0.85},
    "slide-up": {"speed": 0.65, "flashy": 0.22, "organic": 0.2, "polish": 0.7, "stability": 0.78, "precision": 0.82},
    "wipe-left": {"speed": 0.55, "flashy": 0.35, "organic": 0.25, "polish": 0.82, "stability": 0.72, "precision": 0.82},
    "whip-left": {"speed": 0.85, "flashy": 0.55, "organic": 0.55, "polish": 0.45, "stability": 0.42, "precision": 0.5},
    "whip-right": {"speed": 0.85, "flashy": 0.55, "organic": 0.55, "polish": 0.45, "stability": 0.42, "precision": 0.5},
    "iris": {"speed": 0.45, "flashy": 0.6, "organic": 0.35, "polish": 0.92, "stability": 0.62, "precision": 0.7},
    "diagonal": {"speed": 0.65, "flashy": 0.65, "organic": 0.2, "polish": 0.78, "stability": 0.55, "precision": 0.72},
    "flash": {"speed": 0.9, "flashy": 0.95, "organic": 0.1, "polish": 0.55, "stability": 0.28, "precision": 0.45},
    "glitch": {"speed": 0.85, "flashy": 0.98, "organic": 0.05, "polish": 0.45, "stability": 0.22, "precision": 0.55},
    "blinds": {"speed": 0.6, "flashy": 0.72, "organic": 0.15, "polish": 0.62, "stability": 0.45, "precision": 0.55},
    "spin": {"speed": 0.75, "flashy": 0.88, "organic": 0.1, "polish": 0.55, "stability": 0.3, "precision": 0.45},
    "flip": {"speed": 0.7, "flashy": 0.82, "organic": 0.1, "polish": 0.68, "stability": 0.35, "precision": 0.5},
    "zoom-blur": {"speed": 0.92, "flashy": 0.9, "organic": 0.1, "polish": 0.62, "stability": 0.25, "precision": 0.5},
    "push-left": {"speed": 0.72, "flashy": 0.68, "organic": 0.15, "polish": 0.6, "stability": 0.5, "precision": 0.6},
}


def _clip01(value: float) -> float:
    return max(0.0, min(1.0, value))


def _normalize_text(raw: Any) -> str:
    return str(raw or "").strip()


def _split_terms(text: str) -> list[str]:
    parts = [part.strip() for part in re.split(r"[+＋×*\/／,，、|｜&＆\s]+", text) if part.strip()]
    return parts or ([text.strip()] if text.strip() else [])


def _blank_genes() -> dict[str, float]:
    return {key: 0.5 for key in GENE_KEYS}


def _hash_gene_delta(seed_text: str, strength: float = 0.18) -> dict[str, float]:
    """把完全陌生的词投射成稳定的小幅基因偏移，不回落任何固定风格，也不把基线推到极端。"""
    digest = hashlib.md5(seed_text.lower().encode("utf-8")).hexdigest()
    values = [int(digest[i:i + 2], 16) / 255.0 for i in range(0, 20, 2)]
    return {
        key: (values[index] - 0.5) * 2.0 * strength
        for index, key in enumerate(GENE_KEYS)
    }


def _cue_hits(term: str) -> list[dict[str, Any]]:
    low = term.lower()
    return [cue for cue in _EDIT_CUES if any(word.lower() in low for word in cue["words"])]


def normalize_edit_style(raw: Any) -> str:
    """把任意剪辑描述解析成特征 id；未知词也生成 `gen:` id，不再返回空串。"""
    text = _normalize_text(raw)
    if not text:
        return ""
    keys: list[str] = []
    for term in _split_terms(text):
        hits = _cue_hits(term)
        if hits:
            for cue in hits:
                if cue["key"] not in keys:
                    keys.append(cue["key"])
        else:
            digest = hashlib.md5(term.encode("utf-8")).hexdigest()[:6]
            keys.append("gen:" + digest)
    if len(keys) == 1:
        return keys[0]
    return "mix:" + "+".join(keys)


def infer_edit_style(
    template: str,
    style_id: str,
    style_profile: dict[str, Any] | None = None,
    template_profile: dict[str, Any] | None = None,
) -> str:
    """没写 edit_style 时，按风格 DNA 与片型节奏生成稳定自动 id；不含片型关键词分支。"""
    seed = f"{template}|{style_id}|{json_stable(style_profile or {})}|{json_stable(template_profile or {})}"
    return "auto:" + hashlib.md5(seed.encode("utf-8")).hexdigest()[:10]


def json_stable(value: Any) -> str:
    try:
        import json

        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    except Exception:  # noqa: BLE001
        return str(value)


def _genes_from_style(
    style_profile: dict[str, Any] | None,
    template_profile: dict[str, Any] | None,
) -> dict[str, float]:
    """由视觉特征 token 与片型节奏连续推导剪辑基线，不读取任何成品风格名。"""
    profile = style_profile if isinstance(style_profile, dict) else {}
    tokens = profile.get("tokens") if isinstance(profile.get("tokens"), dict) else {}
    t = lambda key: float(tokens.get(key) or 0.0)  # noqa: E731
    energy = float(profile.get("energy_score") or 0.32)
    type_led = t("type_led")
    paper = t("paper")
    soft = t("soft")
    halftone = t("halftone")
    neon = t("neon")
    scanlines = t("scanlines")
    flicker = t("flicker")
    pixel = 1.0 if tokens.get("pixel") else 0.0
    letterbox = 1.0 if tokens.get("letterbox") else 0.0
    genes = {
        "energy": 0.18 + 0.70 * energy + 0.10 * neon + 0.06 * halftone - 0.10 * type_led,
        "cut_rate": 0.16 + 0.62 * energy + 0.12 * halftone + 0.10 * scanlines - 0.10 * type_led,
        "text_density": 0.18 + 0.62 * type_led + 0.12 * paper + 0.08 * soft - 0.12 * halftone,
        "camera_energy": 0.20 + 0.34 * energy + 0.24 * soft + 0.16 * t("leak") - 0.16 * type_led,
        "beat_affinity": 0.12 + 0.42 * energy + 0.24 * neon + 0.18 * halftone - 0.12 * type_led,
        "organic": 0.24 + 0.28 * t("grain") + 0.20 * paper + 0.16 * soft + 0.10 * flicker,
        "polish": 0.34 + 0.24 * type_led + 0.18 * letterbox + 0.14 * t("sepia") + 0.10 * halftone - 0.10 * flicker,
        "flashy": 0.04 + 0.62 * neon + 0.52 * halftone + 0.38 * scanlines + 0.32 * flicker + 0.22 * pixel - 0.20 * type_led,
        "voice_focus": 0.12 + 0.55 * type_led + 0.10 * paper - 0.10 * halftone,
        "stability": 0.86 - 0.34 * halftone - 0.24 * neon - 0.18 * scanlines - 0.12 * flicker + 0.12 * type_led + 0.08 * paper,
    }
    # 片型节奏：pace 越小代表单镜越短（更快），用连续速度系数修正能量/切镜，不按片型名分支。
    tpl = template_profile if isinstance(template_profile, dict) else {}
    try:
        pace = float(tpl.get("pace") or 1.0)
    except (TypeError, ValueError):
        pace = 1.0
    speed = _clip01((1.0 / max(0.55, pace) - 0.65) / 0.8) - 0.5
    aspect = str(tpl.get("aspect") or "")
    aspect_boost = 0.05 if aspect == "9:16" else (-0.03 if aspect == "16:9" else 0.0)
    genes["energy"] += speed * 0.30
    genes["cut_rate"] += speed * 0.38 + aspect_boost
    genes["beat_affinity"] += speed * 0.20
    genes["camera_energy"] += speed * 0.10
    return {key: round(_clip01(value), 3) for key, value in genes.items()}


def _apply_term_deltas(genes: dict[str, float], terms: list[str], weight: float = 1.0) -> tuple[list[str], list[str]]:
    """把显式剪辑描述词（命中的特征原子或未知词哈希）叠加到基因上。"""
    matched_labels: list[str] = []
    unknown_terms: list[str] = []
    for index, term in enumerate(terms):
        term_weight = weight * max(0.55, 1.0 - index * 0.12)
        hits = _cue_hits(term)
        if hits:
            for cue in hits:
                label = str(cue.get("label") or "")
                if label and label not in matched_labels:
                    matched_labels.append(label)
                for key, amount in (cue.get("deltas") or {}).items():
                    if key in genes:
                        genes[key] = float(genes[key]) + float(amount) * term_weight
        else:
            unknown_terms.append(term)
            delta = _hash_gene_delta(term)
            for key in GENE_KEYS:
                genes[key] = float(genes[key]) + delta[key] * term_weight
    return matched_labels, unknown_terms


def _rank_transitions(genes: dict[str, float]) -> tuple[list[str], list[str]]:
    """按基因亲和度给转场打分：相似度越高越靠前，最低的几项进入 avoid。"""
    target = {
        "speed": genes["cut_rate"],
        "flashy": genes["flashy"],
        "organic": genes["organic"],
        "polish": genes["polish"],
        "stability": genes["stability"],
        "precision": max(genes["text_density"], genes["stability"]),
    }
    scored: list[tuple[float, str]] = []
    for name, traits in _TRANSITION_TRAITS.items():
        dist = sum(abs(traits[key] - target[key]) for key in target)
        score = 1.0 - dist / len(target)
        if name in ("cut", "fade") and genes["stability"] > 0.7:
            score += 0.08
        if name == "cut" and genes["cut_rate"] > 0.75:
            score += 0.1
        scored.append((score, name))
    scored.sort(key=lambda item: (-item[0], item[1]))
    ranked = [name for _, name in scored]
    avoid = [name for _, name in sorted(scored)[:5]]
    return ranked[:6], avoid


def _scene_profile(spec: dict[str, Any]) -> dict[str, Any]:
    scenes = [scene for scene in (spec.get("scenes") or []) if isinstance(scene, dict)]
    types = [str(scene.get("type") or "point") for scene in scenes]
    info_types = {"point", "stat", "chart", "timeline", "compare", "quote"}
    info_count = sum(1 for kind in types if kind in info_types)
    durations = []
    for scene in scenes:
        try:
            durations.append(float(scene.get("duration") or 0))
        except (TypeError, ValueError):
            durations.append(0.0)
    return {
        "count": len(scenes),
        "types": types,
        "info_count": info_count,
        "durations": durations,
        "total": round(sum(durations), 2),
        "montage_count": sum(1 for kind in types if kind == "montage"),
    }


def _compose_profile(
    genes: dict[str, float],
    *,
    explicit_terms: list[str],
    modifiers: list[str],
    unknown_terms: list[str],
    style_profile: dict[str, Any],
    template_profile: dict[str, Any],
    spec: dict[str, Any],
) -> dict[str, Any]:
    energy = genes["energy"]
    energy_label = "high" if energy >= 0.68 else ("medium" if energy >= 0.44 else ("mellow" if energy >= 0.3 else "calm"))
    cut_fast = max(0.55, round(3.1 - genes["cut_rate"] * 2.35 - genes["beat_affinity"] * 0.25, 2))
    cut_slow = max(cut_fast + 0.35, round(cut_fast + 0.65 + (1.0 - genes["beat_affinity"]) * 0.75 + genes["stability"] * 0.35, 2))
    pause = round(0.15 + genes["stability"] * 0.45, 2)
    rhythm_parts = [
        f"镜头 {cut_fast:.2f}–{cut_slow:.2f}s（切镜速率 {genes['cut_rate']:.2f}）",
        f"停顿约 {pause:.2f}s（稳定性 {genes['stability']:.2f}）",
    ]
    if genes["beat_affinity"] >= 0.62:
        rhythm_parts.append(f"强拍权重 {genes['beat_affinity']:.2f}，可按 1–3 拍切镜并保留 ≥{max(1.2, cut_fast):.2f}s 停留")
    elif genes["voice_focus"] >= 0.55:
        rhythm_parts.append(f"语义句读权重 {genes['voice_focus']:.2f} 高于节拍权重 {genes['beat_affinity']:.2f}")
    else:
        rhythm_parts.append(f"节拍权重 {genes['beat_affinity']:.2f}，按内容呼吸切点")
    if genes["energy"] >= 0.68:
        rhythm_parts.append("高能段之间强制插入停顿换气")
    rhythm_core = "；".join(rhythm_parts)

    transitions, avoid = _rank_transitions(genes)
    profile_bits = [
        f"稳定 {genes['stability']:.2f}",
        f"纪实 {genes['organic']:.2f}",
        f"镜头动能 {genes['camera_energy']:.2f}",
        f"炫技 {genes['flashy']:.2f}",
    ]
    if genes["stability"] >= 0.72 and genes["flashy"] < 0.36:
        camera = "固定或极轻推；" + " / ".join(profile_bits)
    elif genes["organic"] >= 0.60 and genes["camera_energy"] >= 0.48:
        camera = "手持呼吸 / 跟拍为主；" + " / ".join(profile_bits)
    elif genes["camera_energy"] >= 0.60 or genes["flashy"] >= 0.58:
        camera = "推拉 / 摇移 / 卡点缩放按段落分配，仅在高潮放开强运镜；" + " / ".join(profile_bits)
    else:
        camera = "轻推 / 慢摇与静态空镜交替，避免同一种运动贯穿；" + " / ".join(profile_bits)

    actual = _scene_profile(spec)
    keywords_min = max(2, int(round(10 - genes["text_density"] * 7)))
    keywords_max = keywords_min + max(2, int(round(4 - genes["text_density"] * 2)))
    if actual["count"]:
        text = (
            f"共 {actual['count']} 镜，其中信息/文字镜 {actual['info_count']} 个；"
            f"字幕密度 {genes['text_density']:.2f} → 关键词 {keywords_min}–{keywords_max} 字/屏，"
            + ("长句拆成短句跟随语义停顿" if genes["text_density"] >= 0.62 else "每屏只留一个主信息，画面留白优先")
        )
    else:
        text = (
            f"未给分镜，按字幕密度 {genes['text_density']:.2f} 预设：关键词 {keywords_min}–{keywords_max} 字/屏，"
            + ("允许主标题 + 副标题层级" if genes["text_density"] >= 0.5 else "少字关键词优先")
        )

    audio = (
        f"人声权重 {genes['voice_focus']:.2f} / 节拍权重 {genes['beat_affinity']:.2f} / 环境权重 {genes['organic']:.2f}："
        + (
            f"人声优先，配乐压低约 {-18 + round(genes['voice_focus'] * 5)}–{-14 + round(genes['voice_focus'] * 4)} dB"
            if genes["voice_focus"] >= 0.55
            else (
                f"重拍切点优先（拍点同步 {genes['beat_affinity']:.2f}），转场前留半拍弱拍"
                if genes["beat_affinity"] >= 0.62
                else (
                    f"保留现场声（环境权重 {genes['organic']:.2f}），旁白出现时音乐让位"
                    if genes["organic"] >= 0.60
                    else f"配乐服务情绪起伏，高潮前留白，避免全程满铺（精致度 {genes['polish']:.2f}）"
                )
            )
        )
    )

    if actual["count"]:
        shown = []
        for index, (kind, dur) in enumerate(zip(actual["types"], actual["durations"])):
            if index >= 10:
                break
            shown.append(f"{kind}({dur:.1f}s)" if dur else kind)
        more = f" …+{actual['count'] - len(shown)} 镜" if actual["count"] > len(shown) else ""
        structure = " → ".join(shown) + more + f"；总时长 {actual['total']:.1f}s"
    else:
        if energy >= 0.66:
            structure = f"高能量 {energy:.2f}：快速钩子 → 信息加速 → 高点 → 短收束"
        elif genes["text_density"] >= 0.58:
            structure = f"信息密度 {genes['text_density']:.2f}：总述 → 分点拆解 → 回扣收束"
        else:
            structure = f"能量 {energy:.2f}：建立场景 → 递进细节 → 高点 → 留白收束"

    if explicit_terms:
        base_label = " × ".join(explicit_terms[:4])
    else:
        base_label = f"{style_profile.get('name') or '自定义视觉'} × {template_profile.get('name') or '自定义片型'} · 自动匹配"
    name = base_label + (("（" + " / ".join(modifiers[:4]) + "）") if modifiers else "")
    return {
        "name": name,
        "energy": energy_label,
        "energy_score": round(energy, 3),
        "genes": dict(genes),
        "seeds": [],
        "explicit_terms": list(explicit_terms),
        "unknown_terms": list(unknown_terms),
        "modifiers": list(modifiers),
        "style_profile": str(style_profile.get("id") or ""),
        "template_profile": str(template_profile.get("name") or ""),
        "cut_rhythm": rhythm_core,
        "transitions": transitions,
        "avoid": avoid,
        "camera": camera,
        "text": text,
        "audio": audio,
        "structure": structure,
    }


def resolve_editing_profile(
    spec: dict[str, Any],
    *,
    template: str,
    style_id: str,
    style_profile: dict[str, Any] | None = None,
    template_profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """读取 spec 里的剪辑描述，融合视觉 DNA 与片型节奏，返回动态剪辑档案。"""
    if not isinstance(style_profile, dict) or not style_profile:
        try:
            from .video_templates import resolve_style_dna

            style_profile = resolve_style_dna(style_id) or {}
        except Exception:  # noqa: BLE001
            style_profile = {}
    if not isinstance(template_profile, dict) or not template_profile:
        try:
            from .video_templates import _template_meta

            template_profile = _template_meta(template) or {}
        except Exception:  # noqa: BLE001
            template_profile = {}
    explicit_raw = _normalize_text(spec.get("edit_style") or spec.get("editing_style") or spec.get("剪辑风格") or "")
    explicit_terms = _split_terms(explicit_raw) if explicit_raw else []
    genes = _genes_from_style(style_profile, template_profile)
    matched_labels, unknown_terms = _apply_term_deltas(genes, explicit_terms, weight=1.0)
    # 补充上下文（tone / mood / 剪辑说明）只作为轻量修饰，不改变显式描述的主权重。
    context_text = _normalize_text(
        " ".join(str(spec.get(key) or "") for key in ("editing_notes", "tone", "mood") if spec.get(key))
    )
    if context_text:
        _apply_term_deltas(genes, _split_terms(context_text), weight=0.45)
    genes = {key: round(_clip01(float(value)), 3) for key, value in genes.items()}
    inferred = not bool(explicit_raw)
    profile_id = normalize_edit_style(explicit_raw) if explicit_raw else infer_edit_style(
        template, style_id, style_profile=style_profile, template_profile=template_profile
    )
    profile = _compose_profile(
        genes,
        explicit_terms=explicit_terms,
        modifiers=matched_labels,
        unknown_terms=unknown_terms,
        style_profile=style_profile,
        template_profile=template_profile,
        spec=spec,
    )
    profile["id"] = profile_id
    profile["inferred"] = inferred
    return profile


#: 兼容旧引用：不再预生成任何固定剪辑风格说明，需要时按实际输入调用 resolve_editing_profile。
EDITING_PROFILES: dict[str, dict[str, Any]] = {}


def editing_summary(spec: dict[str, Any]) -> str:
    """给工具结果/日志用的一句剪辑风格说明。"""
    info = spec.get("editing") or {}
    if not isinstance(info, dict) or not info.get("id"):
        return ""
    head = f"剪辑风格：{info.get('name') or info['id']}"
    if info.get("inferred"):
        head += "（按视觉 DNA 与片型节奏自动生成）"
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