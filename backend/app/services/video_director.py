"""视频导演统筹：让技巧服务内容，而不是每镜都炫技。

模板引擎已经具备推拉摇移、翻转/故障/模糊穿越等复杂转场和大面积运镜能力，
但「会这些技巧」不等于「每个镜头都要用」。这个模块在 `normalize_spec` 之后做
一次轻量导演校验，只约束明显过量的情况，不把片子做成固定格式：

- 炫技类转场（翻转/旋转/模糊穿越/故障/闪白/百叶窗/对角擦除/整屏推挤）：短片
  （<12 秒或 <6 个镜头）全片最多 1 个；长篇表现型风格最多 2 个且不相邻；
  多候选时优先把唯一名额留给快剪/画面页，而不是文字页或片尾；
- 顶层复杂转场不再套用到全片，只保留给一个最合适的段落作为全片记忆点；
- 快剪内部的炫技小转场长篇表现型最多 1 个，短片克制型默认不用；
- 文字/数据/图表这类信息页不叠加手持、环绕、大幅摇镜等强运镜，保持稳定；
- 全片 `orbit` / `handheld` 这类强运镜长篇最多 1–2 次，短片最多 1 次；
- 所有被改掉的项记录到 `director.notes`，方便上层在工具结果里如实说明。

表现型/克制型只是能量档位，不是固定模板；模型不写转场时仍由 TSX 按镜头语义
给出克制的默认转场。
"""

from __future__ import annotations

from typing import Any

#: 明显抢戏的转场（能保留，但要限量）。
FLASHY_TRANSITIONS: frozenset[str] = frozenset(
    {
        "flip",
        "spin",
        "zoom-blur",
        "glitch",
        "blinds",
        "flash",
        "diagonal",
        "push-left",
        "push-right",
        "push-up",
        "push-down",
    }
)

#: 文字/数据/图表页：默认画面稳定，强运镜在这里会放大文字抖动，很刻意。
TEXT_HEAVY_TYPES: frozenset[str] = frozenset({"point", "stat", "chart", "timeline", "compare", "quote"})

#: 强运镜（只在情绪需要时用一两次）。
EXPRESSIVE_CAMERA: frozenset[str] = frozenset({"orbit", "handheld"})

#: 风格能量只从 style_profile / DNA 连续打分，不维护任何「风格名 → 分数」白名单。
#: 直接调用本模块且没传 profile 时，按需解析风格 DNA；仍解析不了才用稳定哈希兜底。

#: 每个镜头的最短停留（秒）：画面要看得清、字幕要读得完。
#: 该快的地方（快剪内部）仍比信息镜头快一截，但不允许压到一闪而过。
MIN_SCENE_HOLD: dict[str, float] = {
    "cover": 2.0,
    "outro": 1.6,
    "split": 2.4,
    "point": 2.4,
    "stat": 2.4,
    "chart": 2.8,
    "compare": 2.6,
    "timeline": 2.8,
    "quote": 2.2,
    "image": 2.0,
    "video": 2.2,
    "montage": 2.4,
}

#: 快剪内部单段素材的最短停留：低于 ~1 秒观众来不及认出换了什么。
MONTAGE_CLIP_MIN_HOLD = 1.2


def pacing_summary(spec: dict[str, Any]) -> str:
    """把节奏校准结果压成一句人话，给工具结果和交付说明用。"""
    pacing = spec.get("pacing") or {}
    if not isinstance(pacing, dict) or not pacing.get("adjusted"):
        return ""
    notes = [str(item) for item in pacing.get("notes") or [] if item]
    total = pacing.get("total_seconds")
    head = "已按快慢并进校准节奏"
    if total:
        head += f"（总时长 {float(total):.1f} 秒）"
    return f"{head}：" + "；".join(notes) if notes else head


def apply_pacing_guard(spec: dict[str, Any]) -> dict[str, Any]:
    """把过短的镜头托到可读停留之上，守住「快慢并进」而不是全程碎切。

    不改变已经合理的镜头；只有被压得太短的镜头才补时长，并记录在 spec["pacing"]。
    快剪仍是全片最快段落（单段 ≥1.2s），信息页/封面/片尾获得更长的呼吸时间。
    """
    scenes = spec.get("scenes") or []
    notes: list[str] = []
    adjusted = False
    for index, scene in enumerate(scenes):
        if not isinstance(scene, dict):
            continue
        scene_type = str(scene.get("type") or "point")
        try:
            current = float(scene.get("duration") or 0)
        except (TypeError, ValueError):
            current = 0.0
        min_hold = MIN_SCENE_HOLD.get(scene_type, 2.0)
        if scene_type == "montage":
            clips = scene.get("clips")
            clip_count = len(clips) if isinstance(clips, list) and clips else 1
            min_hold = max(min_hold, round(clip_count * MONTAGE_CLIP_MIN_HOLD, 2))
        if current < min_hold - 0.001:
            scene["duration"] = round(min_hold, 2)
            adjusted = True
            label = {"montage": f"快剪 {len(scene.get('clips') or []) or 1} 段"}.get(scene_type, scene_type)
            notes.append(
                f"镜头 {index + 1}（{label}）{current:.2f}s → {min_hold:.2f}s（保证画面停留可读，避免过快切镜）"
            )
    durations = [
        float(scene.get("duration") or 0) for scene in scenes if isinstance(scene, dict)
    ]
    pacing: dict[str, Any] = {
        "principle": "fast_and_slow_in_alternation",
        "adjusted": adjusted,
        "min_scene_hold": dict(MIN_SCENE_HOLD),
        "montage_clip_min": MONTAGE_CLIP_MIN_HOLD,
        "rhythm": [round(value, 2) for value in durations],
        "total_seconds": round(sum(durations), 2),
        "notes": notes,
    }
    spec["pacing"] = pacing
    return pacing


def style_energy_score(style_id: str, style_profile: dict[str, Any] | None = None) -> float:
    """把任意风格名/组合词/DNA 压成 0~1 的能量分；未知风格由 DNA 哈希生成，不回落白名单。"""
    if isinstance(style_profile, dict):
        for key in ("energy_score", "style_energy_score", "energy"):
            value = style_profile.get(key)
            if isinstance(value, (int, float)):
                return max(0.0, min(1.0, float(value)))
    blob = str(style_id or "").strip()
    if not blob:
        return 0.28
    try:
        from .video_templates import resolve_style_dna

        dna = resolve_style_dna(blob)
        value = dna.get("energy_score") if isinstance(dna, dict) else None
        if isinstance(value, (int, float)):
            return max(0.0, min(1.0, float(value)))
    except Exception:  # noqa: BLE001
        pass
    seed = int(__import__("hashlib").md5(blob.lower().encode("utf-8")).hexdigest()[:8], 16)
    return 0.22 + (seed % 1000) / 1000.0 * 0.46


def _is_expressive(style_id: str, style_profile: dict[str, Any] | None = None) -> bool:
    return style_energy_score(style_id, style_profile) >= 0.5


def _is_long_form(duration_sec: float, scene_count: int) -> bool:
    """长篇才配多留一个炫技名额；10 秒上下的短片一个记忆点已经足够。"""
    return scene_count >= 6 and duration_sec >= 12.0


def transition_budget(style_id: str, duration_sec: float = 0.0, scene_count: int = 0, style_profile: dict[str, Any] | None = None) -> int:
    """全片允许保留的炫技转场数量：按能量分与片长连续推导，不靠风格白名单。"""
    if _is_long_form(duration_sec, scene_count):
        score = style_energy_score(style_id, style_profile)
        if score >= 0.75 and duration_sec >= 35:
            return 3
        if score >= 0.5:
            return 2
    return 1


def camera_budget(style_id: str, duration_sec: float = 0.0, scene_count: int = 0, style_profile: dict[str, Any] | None = None) -> int:
    """全片允许保留的强运镜（orbit/handheld）数量。"""
    if _is_long_form(duration_sec, scene_count):
        score = style_energy_score(style_id, style_profile)
        if score >= 0.75 and duration_sec >= 35:
            return 3
        if score >= 0.5:
            return 2
    return 1


def _calm_transition(
    template: str,
    style_id: str,
    scene_type: str,
    style_profile: dict[str, Any] | None = None,
    template_profile: dict[str, Any] | None = None,
) -> str:
    """把多余的炫技转场换成贴合内容的基础转场，而不是再换一种花活。"""
    if scene_type in {"stat", "chart", "timeline", "compare"}:
        return "slide-up"
    if scene_type in {"image", "video"}:
        return "zoom"
    if scene_type == "montage":
        return "cut" if _is_expressive(style_id, style_profile) else "fade"
    meta = template_profile if isinstance(template_profile, dict) else {}
    try:
        pace = float(meta.get("pace") or 1.0)
    except (TypeError, ValueError):
        pace = 1.0
    fast_layout = pace <= 0.92 or str(meta.get("aspect") or "") == "9:16"
    if fast_layout and scene_type in {"cover", "point"}:
        return "slide-up"
    return "fade"


def _pick_peak_scene(scenes: list[dict[str, Any]]) -> int | None:
    """在去掉封面后，挑一个最适合承载全片记忆点的段落（快剪/蒙太奇优先）。"""
    candidates = list(range(1, len(scenes)))
    if not candidates:
        return None
    for index in candidates:
        if scenes[index].get("type") == "montage":
            return index
    for index in candidates:
        if scenes[index].get("type") in {"image", "video", "split"}:
            return index
    return candidates[len(candidates) // 2]


def apply_director_guard(
    spec: dict[str, Any],
    *,
    template: str,
    style_id: str,
    style_profile: dict[str, Any] | None = None,
    template_profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """就地收敛过量的炫技转场与强运镜，返回导演元数据（写入 spec["director"]）。

    只改「明显有多余技巧」的项，不会自动增加花活，也不改变文案与镜头顺序。
    """
    scenes: list[dict[str, Any]] = spec.get("scenes") or []
    duration_sec = sum(float(scene.get("duration") or 0) for scene in scenes if isinstance(scene, dict))
    energy_score = style_energy_score(style_id, style_profile)
    expressive = energy_score >= 0.5
    budget = transition_budget(style_id, duration_sec, len(scenes), style_profile)
    cam_budget = camera_budget(style_id, duration_sec, len(scenes), style_profile)
    notes: list[str] = []
    kept_transitions: list[str] = []

    def _downgrade_scene(index: int, scene: dict[str, Any], reason: str) -> None:
        old = str(scene.get("transition") or "")
        if not old:
            return
        new = _calm_transition(
            template,
            style_id,
            str(scene.get("type") or "point"),
            style_profile,
            template_profile,
        )
        scene["transition"] = new
        notes.append(f"镜头 {index + 1} 的「{old}」转为「{new}」（{reason}）")

    # 1) 顶层复杂转场：原本会被 TSX 套到所有没写 transition 的镜头上，
    #    改成只留给一个高潮段落，其余回到各自的克制默认。
    root_old = str(spec.get("transition") or "").strip().lower()
    peak_index: int | None = None
    chosen: list[int] = []
    if root_old in FLASHY_TRANSITIONS:
        spec.pop("transition", None)
        peak_index = _pick_peak_scene(scenes)
        if peak_index is not None:
            scenes[peak_index]["transition"] = root_old
            chosen.append(peak_index)
            kept_transitions.append(f"scene{peak_index + 1}:{root_old}")
            notes.append(f"顶层复杂转场「{root_old}」不再全片套用，只保留在镜头 {peak_index + 1} 作为全片记忆点")
        else:
            notes.append(f"顶层复杂转场「{root_old}」无合适落点，改为克制默认")

    # 2) 逐镜头炫技转场：先按「镜头语义」排序选名额（快剪/画面页优先，
    #    文字页与片尾靠后），再统一限量、不相邻；多余的降级为克制转场。
    candidates: list[tuple[int, str]] = []
    for index, scene in enumerate(scenes):
        if not isinstance(scene, dict) or index == 0:
            continue
        raw = str(scene.get("transition") or "").strip().lower()
        if raw not in FLASHY_TRANSITIONS:
            continue
        if peak_index is not None and index == peak_index:
            continue
        candidates.append((index, raw))

    def _peak_priority(index: int, scene: dict[str, Any]) -> float:
        scene_type = str(scene.get("type") or "point")
        score = {
            "montage": 100.0,
            "image": 80.0,
            "video": 80.0,
            "split": 70.0,
            "outro": 20.0,
            "cover": 5.0,
        }.get(scene_type, 45.0)
        if index == len(scenes) - 1:
            score -= 8.0  # 片尾优先收束，不抢正文的记忆点
        return score

    for index, _raw in sorted(candidates, key=lambda item: (-_peak_priority(item[0], scenes[item[0]]), item[0])):
        if len(chosen) >= budget:
            break
        if any(abs(index - kept) < 2 for kept in chosen):
            continue
        chosen.append(index)

    for index, raw in candidates:
        if index in chosen:
            kept_transitions.append(f"scene{index + 1}:{raw}")
            continue
        if len(chosen) >= budget:
            reason = f"全片炫技转场预算 {budget} 个已满（按风格能量 {energy_score:.2f} 与片长推导，短片最多 1 个）"
        else:
            reason = "与已保留的炫技转场相邻，避免连续强刺激"
        _downgrade_scene(index, scenes[index], reason)

    # 3) 快剪内部的小转场：短片一律硬切/轻推；长篇表现型全片最多 1 个。
    clip_budget = 1 if (expressive and _is_long_form(duration_sec, len(scenes))) else 0
    clip_kept = 0
    for s_index, scene in enumerate(scenes):
        if not isinstance(scene, dict) or scene.get("type") != "montage":
            continue
        clips = scene.get("clips") or []
        for c_index, clip in enumerate(clips):
            if not isinstance(clip, dict):
                continue
            raw = str(clip.get("transition") or "").strip().lower()
            if raw not in FLASHY_TRANSITIONS:
                continue
            if clip_kept < clip_budget:
                clip_kept += 1
                kept_transitions.append(f"scene{s_index + 1}.clip{c_index + 1}:{raw}")
                continue
            clip.pop("transition", None)
            notes.append(
                f"镜头 {s_index + 1} 快剪第 {c_index + 1} 段去掉炫技转场「{raw}」（快剪内部以硬切/轻推保持节奏）"
            )

    # 4) 运镜：文字/信息页不压强运镜；全片 orbit/handheld 限量。
    strong_cam_kept = 0
    for index, scene in enumerate(scenes):
        if not isinstance(scene, dict):
            continue
        camera = str(scene.get("camera") or "").strip().lower()
        if not camera or camera == "static":
            continue
        scene_type = str(scene.get("type") or "point")
        if scene_type in TEXT_HEAVY_TYPES and camera in (EXPRESSIVE_CAMERA | {"pulse", "pan-left", "pan-right", "tilt-up", "tilt-down"}):
            scene["camera"] = "static"
            notes.append(f"镜头 {index + 1} 是信息页，强运镜「{camera}」改为固定镜头（保持文字稳定）")
            continue
        if camera == "pulse":
            # 卡点缩放只服务快剪/卡拍段落；放到普通叙事或信息镜头上会变成廉价呼吸特效。
            if scene_type == "montage":
                kept_transitions.append(f"scene{index + 1}:camera-pulse")
            else:
                scene["camera"] = "push-in" if scene_type in {"cover", "image", "video"} else "static"
                notes.append(
                    f"镜头 {index + 1} 的卡点缩放「pulse」改为「{scene['camera']}」（pulse 只用于快剪卡拍）"
                )
            continue
        if camera in EXPRESSIVE_CAMERA:
            if strong_cam_kept < cam_budget:
                strong_cam_kept += 1
                kept_transitions.append(f"scene{index + 1}:camera-{camera}")
            else:
                scene["camera"] = "push-in" if scene_type in {"cover", "image", "video"} else "static"
                notes.append(
                    f"镜头 {index + 1} 的强运镜「{camera}」改为「{scene['camera']}」（全片强运镜预算 {cam_budget} 次）"
                )

    director = {
        "principle": "technique_serves_story",
        "style_energy": "expressive" if expressive else "restrained",
        "style_energy_score": round(energy_score, 3),
        "transition_budget": budget,
        "camera_budget": cam_budget,
        "kept": kept_transitions,
        "notes": notes,
        "adjusted": bool(notes),
    }
    spec["director"] = director
    return director


def director_summary(spec: dict[str, Any]) -> str:
    """给工具结果/日志用的一句人话说明。"""
    info = spec.get("director") or {}
    if not isinstance(info, dict):
        return ""
    notes = info.get("notes") or []
    if not notes:
        return "镜头与转场节奏克制，无过量炫技需要收敛"
    shown = "；".join(str(item) for item in notes[:3])
    tail = f" 等 {len(notes)} 项" if len(notes) > 3 else ""
    return f"导演统筹已收敛过量技巧：{shown}{tail}"