"""给生成的 .pptx 写入并校验多样化的入场动画与页面切换。

R92 整改（用户反馈：动画不能永远只用淡入淡出）：
- 按内容角色分配入场效果：标题用「擦除」(wipe)，图片/卡片用「缩放」(zoom) 或
  「飞入」(fly-in)，正文与说明用「淡入」(fade)，强调短线/色块用擦除；
- 同页元素保持同一组自动开始（withEffect），仅做最多 0.4 秒的轻微错峰，
  不会出现半页板块迟迟不出的割裂感；
- 页面切换按页轮换：淡入淡出 / 擦除 / 推入 / 缩放；
- 背景大图/整页底色不参与动画，避免先白屏再闪出；
- 时间树骨架参考 GitHub 开源实现：
  * microsoft/Resource2Skill `skills_library/ppt/motions/_motion_helpers.py`
    （tmRoot→mainSeq→clickPar(onBegin tn=2)→withGroup→withEffect 自动播放骨架）；
  * microsoft/presentations `src/presentations/animations.py`
    （统一重排 cTn id 保证唯一）。
"""

from __future__ import annotations

import re
import zipfile
from pathlib import Path
from typing import Any

from lxml import etree

NS_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
NS_P14 = "http://schemas.microsoft.com/office/powerpoint/2010/main"
_SLIDE_RE = re.compile(r"^ppt/slides/slide(\d+)\.xml$")
_SHAPE_TAGS = {
    f"{{{NS_P}}}sp",
    f"{{{NS_P}}}pic",
    f"{{{NS_P}}}graphicFrame",
    f"{{{NS_P}}}grpSp",
    f"{{{NS_P}}}cxnSp",
}

#: PowerPoint 内置入场效果的 presetID：淡入 / 擦除 / 缩放 / 飞入
_PRESET_NAME = {"10": "fade", "22": "wipe", "23": "zoom", "2": "fly"}
_ENTRANCE_PRESETS = set(_PRESET_NAME)
_TRANSITION_TAGS = ("fade", "wipe", "push", "zoom", "dissolve", "cover")


# ---------------------------------------------------------------------------
# 形状识别
# ---------------------------------------------------------------------------
def _slide_size_from_package(zf: zipfile.ZipFile) -> tuple[int, int]:
    """从 presentation.xml 读取幻灯片尺寸（EMU，默认 16:9 12192000×6858000）。"""
    try:
        root = etree.fromstring(zf.read("ppt/presentation.xml"))
        sld_sz = root.find(f"{{{NS_P}}}sldSz")
        if sld_sz is not None:
            cx = int(sld_sz.get("cx") or 0)
            cy = int(sld_sz.get("cy") or 0)
            if cx > 0 and cy > 0:
                return cx, cy
    except Exception:  # noqa: BLE001
        pass
    return 12192000, 6858000


def _shape_specs(root: etree._Element, slide_size: tuple[int, int] = (12192000, 6858000)) -> list[dict[str, Any]]:
    """按文档顺序解析顶层 shape 的 id、文字量、几何尺寸与角色。"""
    cx, cy = slide_size
    sp_tree = root.find(f"{{{NS_P}}}cSld/{{{NS_P}}}spTree")
    if sp_tree is None:
        return []
    specs: list[dict[str, Any]] = []
    seen: set[str] = set()
    for child in sp_tree:
        if child.tag not in _SHAPE_TAGS:
            continue
        c_nv_pr = child.find(f".//{{{NS_P}}}cNvPr")
        if c_nv_pr is None:
            continue
        sid = str(c_nv_pr.get("id") or "").strip()
        if not sid or sid in seen:
            continue
        seen.add(sid)
        text = "".join(t.text or "" for t in child.iter(f"{{{NS_A}}}t")).strip()
        szs: list[int] = []
        for rpr in child.iter(f"{{{NS_A}}}rPr"):
            raw = str(rpr.get("sz") or "").strip()
            if raw.isdigit():
                szs.append(int(raw))
        max_pt = max(szs) / 100.0 if szs else 0.0
        off = next(child.iter(f"{{{NS_A}}}off"), None)
        ext = next(child.iter(f"{{{NS_A}}}ext"), None)
        x = int(off.get("x") or 0) if off is not None else 0
        y = int(off.get("y") or 0) if off is not None else 0
        w = int(ext.get("cx") or 0) if ext is not None else 0
        h = int(ext.get("cy") or 0) if ext is not None else 0
        is_bg = (not text) and w >= cx * 0.82 and h >= cy * 0.82
        is_decor = (not text) and (w <= cx * 0.16 or h <= cy * 0.11)
        is_pic = any(True for _ in child.iter(f"{{{NS_A}}}blip")) and not text
        is_title = bool(text) and len(text) <= 90 and (
            max_pt >= 26 or (y <= cy * 0.24 and w >= cx * 0.30)
        )
        specs.append(
            {
                "id": sid,
                "text": text,
                "x": x,
                "y": y,
                "w": w,
                "h": h,
                "max_pt": max_pt,
                "is_bg": is_bg,
                "is_decor": is_decor,
                "is_pic": is_pic,
                "is_title": is_title,
            }
        )
    return specs


def _should_animate(spec: dict[str, Any], slide_size: tuple[int, int] = (12192000, 6858000)) -> bool:
    """只给有意义的内容块做入场：跳过背景、坐标网格/分隔线/小色条及细小标注。

    这些装饰元素数量远多于内容块，逐个做动画会让整页显得杂乱，也会让效果统计被
    擦除占满，播放时反而像默认淡入。"""
    cx, cy = slide_size
    if spec["is_bg"] or spec["is_decor"]:
        return False
    if spec["is_pic"] or spec["is_title"]:
        return True
    if not spec["text"]:
        return spec["w"] >= cx * 0.17 and spec["h"] >= cy * 0.11
    # 文本框：正文/卡片标题/编号标题才动，坐标刻度、页码等短标注不动
    return len(spec["text"]) >= 8 or spec["max_pt"] >= 18


def _animatable_shape_ids(root: etree._Element, slide_size: tuple[int, int] = (12192000, 6858000)) -> list[str]:
    """需要做入场动画的 shape：排除整页背景/整页底图与细小装饰。"""
    return [s["id"] for s in _shape_specs(root, slide_size) if _should_animate(s, slide_size)]


# ---------------------------------------------------------------------------
# 单效果 XML
# ---------------------------------------------------------------------------
def _set_visible(shape_id: str) -> str:
    return (
        '<p:set><p:cBhvr>'
        '<p:cTn id="0" dur="1" fill="hold"><p:stCondLst><p:cond delay="0"/></p:stCondLst></p:cTn>'
        f'<p:tgtEl><p:spTgt spid="{shape_id}"/></p:tgtEl>'
        '<p:attrNameLst><p:attrName>style.visibility</p:attrName></p:attrNameLst>'
        '</p:cBhvr><p:to><p:strVal val="visible"/></p:to></p:set>'
    )


def _fly_anim(shape_id: str, duration_ms: int, direction: str) -> str:
    """飞入：用 ppt_x / ppt_y 的解析相对值，让形状从指定方向轻滑入位。"""
    if direction == "left":
        fx, fy, tx, ty = "#ppt_x-0.16", "#ppt_y", "#ppt_x", "#ppt_y"
    elif direction == "right":
        fx, fy, tx, ty = "#ppt_x+0.16", "#ppt_y", "#ppt_x", "#ppt_y"
    elif direction == "up":
        fx, fy, tx, ty = "#ppt_x", "#ppt_y+0.14", "#ppt_x", "#ppt_y"
    else:
        fx, fy, tx, ty = "#ppt_x", "#ppt_y-0.14", "#ppt_x", "#ppt_y"
    parts: list[str] = []
    for attr, start, end in (("ppt_x", fx, tx), ("ppt_y", fy, ty)):
        if start == end:
            continue
        parts.append(
            '<p:anim calcmode="lin" valueType="num">'
            '<p:cBhvr additive="base">'
            f'<p:cTn id="0" dur="{duration_ms}" fill="hold"/>'
            f'<p:tgtEl><p:spTgt spid="{shape_id}"/></p:tgtEl>'
            f'<p:attrNameLst><p:attrName>{attr}</p:attrName></p:attrNameLst>'
            '</p:cBhvr><p:tavLst>'
            f'<p:tav tm="0"><p:val><p:strVal val="{start}"/></p:val></p:tav>'
            f'<p:tav tm="100000"><p:val><p:strVal val="{end}"/></p:val></p:tav>'
            '</p:tavLst></p:anim>'
        )
    return "".join(parts)


def _effect_xml(
    shape_id: str,
    effect: str,
    *,
    duration_ms: int = 500,
    delay_ms: int = 0,
    direction: str = "up",
) -> str:
    """构造单个元素的一种入场效果（fade / wipe / zoom / fly）。"""
    direction = direction if direction in ("up", "down", "left", "right") else "up"
    subtype = {"fade": "0", "wipe": "4", "zoom": "16", "fly": "4"}.get(effect, "0")
    preset_id = {"fade": "10", "wipe": "22", "zoom": "23", "fly": "2"}.get(effect, "10")
    inner = [_set_visible(shape_id)]
    if effect == "fade":
        inner.append(
            '<p:animEffect transition="in" filter="fade"><p:cBhvr>'
            f'<p:cTn id="0" dur="{duration_ms}"/>'
            f'<p:tgtEl><p:spTgt spid="{shape_id}"/></p:tgtEl>'
            '</p:cBhvr></p:animEffect>'
        )
    elif effect == "wipe":
        inner.append(
            f'<p:animEffect transition="in" filter="wipe({direction})"><p:cBhvr>'
            f'<p:cTn id="0" dur="{duration_ms}"/>'
            f'<p:tgtEl><p:spTgt spid="{shape_id}"/></p:tgtEl>'
            '</p:cBhvr></p:animEffect>'
        )
    elif effect == "zoom":
        inner.append(
            '<p:animEffect transition="in" filter="fade"><p:cBhvr>'
            f'<p:cTn id="0" dur="{duration_ms}"/>'
            f'<p:tgtEl><p:spTgt spid="{shape_id}"/></p:tgtEl>'
            '</p:cBhvr></p:animEffect>'
        )
        inner.append(
            '<p:animScale><p:cBhvr>'
            f'<p:cTn id="0" dur="{duration_ms}" fill="hold"/>'
            f'<p:tgtEl><p:spTgt spid="{shape_id}"/></p:tgtEl>'
            '</p:cBhvr>'
            '<p:from x="72000" y="72000"/><p:to x="100000" y="100000"/>'
            '</p:animScale>'
        )
    else:  # fly
        inner.append(_fly_anim(shape_id, duration_ms, direction))
    return (
        '<p:par>'
        f'<p:cTn id="0" presetID="{preset_id}" presetClass="entr" presetSubtype="{subtype}" '
        'fill="hold" grpId="0" nodeType="withEffect">'
        f'<p:stCondLst><p:cond delay="{int(delay_ms)}"/></p:stCondLst>'
        f'<p:childTnLst>{"".join(inner)}</p:childTnLst>'
        '</p:cTn></p:par>'
    )


def _plan_slide_effects(specs: list[dict[str, Any]], slide_index: int) -> list[dict[str, Any]]:
    """按内容角色与页序分配入场效果，避免全册只靠淡入/擦除。

    四种主题轮换：
    - 0：标题擦除、面板擦除、图片缩放、正文淡入；
    - 1：标题缩放、面板缩放、图片飞入、正文交替擦除；
    - 2：标题飞入、面板交替飞入、图片缩放、正文淡入；
    - 3：标题擦除、面板缩放、图片飞入、正文交替擦除。
    每页保持自动同组播放，元素只做 0–0.45 秒轻微错峰。"""
    animatable = [s for s in specs if _should_animate(s)]
    theme = slide_index % 4
    plan: list[dict[str, Any]] = []
    order = 0
    for spec in animatable:
        sid = spec["id"]
        effect = "fade"
        direction = "up"
        if spec["is_title"]:
            if theme == 0:
                effect, direction = "wipe", "right"
            elif theme == 1:
                effect, direction = "zoom", "up"
            elif theme == 2:
                effect, direction = "fly", "up"
            else:
                effect, direction = "wipe", "down"
        elif spec["is_pic"]:
            if theme == 0:
                effect, direction = "zoom", "up"
            elif theme == 1:
                effect, direction = "fly", ("left" if order % 2 == 0 else "right")
            elif theme == 2:
                effect, direction = "zoom", "up"
            else:
                effect, direction = "fly", ("up" if order % 2 == 0 else "down")
        elif not spec["text"]:
            # 卡片底板/深色面板等大块容器
            if theme == 0:
                effect, direction = "wipe", ("right" if order % 2 == 0 else "up")
            elif theme == 1:
                effect, direction = "zoom", "up"
            elif theme == 2:
                effect, direction = "fly", ("left" if order % 2 == 0 else "right")
            else:
                effect, direction = "zoom", "up"
        elif spec["max_pt"] >= 19:
            # 卡片标题 / 指标数字 / 大公式
            if theme in (0, 2):
                effect, direction = "wipe", ("right" if order % 2 == 0 else "up")
            elif theme == 1:
                effect, direction = "zoom", "up"
            else:
                effect, direction = "fly", "up"
        else:
            # 正文与说明文字：淡入为主，但在主题 1/3 中交替擦除，避免整册清一色 fade
            if theme == 1 and order % 2 == 1:
                effect, direction = "wipe", "up"
            elif theme == 3 and order % 2 == 1:
                effect, direction = "wipe", "right"
            else:
                effect, direction = "fade", "up"
        delay = 0 if spec["is_title"] else min(450, 60 + order * 55)
        plan.append(
            {
                "id": sid,
                "effect": effect,
                "direction": direction,
                "delay_ms": delay,
                "duration_ms": 560 if spec["is_title"] else 440,
            }
        )
        order += 1
    return plan


def _timing_xml(plan: list[dict[str, Any]]) -> str:
    """构造标准 timing 时间树：所有效果自动开始（withEffect），轻微错峰。"""
    if not plan:
        return ""
    effects = "".join(
        _effect_xml(
            item["id"],
            item["effect"],
            duration_ms=int(item["duration_ms"]),
            delay_ms=int(item["delay_ms"]),
            direction=str(item["direction"]),
        )
        for item in plan
    )
    xml = (
        f'<p:timing xmlns:p="{NS_P}" xmlns:a="{NS_A}"><p:tnLst><p:par>'
        '<p:cTn id="0" dur="indefinite" restart="never" nodeType="tmRoot"><p:childTnLst>'
        '<p:seq concurrent="1" nextAc="seek"><p:cTn id="0" dur="indefinite" nodeType="mainSeq">'
        '<p:childTnLst>'
        '<p:par><p:cTn id="0" fill="hold" nodeType="clickPar"><p:stCondLst>'
        '<p:cond delay="indefinite"/>'
        '<p:cond evt="onBegin" delay="0"><p:tn val="2"/></p:cond>'
        '</p:stCondLst><p:childTnLst>'
        '<p:par><p:cTn id="0" fill="hold" nodeType="withGroup"><p:stCondLst>'
        '<p:cond delay="0"/></p:stCondLst><p:childTnLst>'
        f'{effects}'
        '</p:childTnLst></p:cTn></p:par>'
        '</p:childTnLst></p:cTn></p:par>'
        '</p:childTnLst></p:cTn>'
        '<p:prevCondLst><p:cond evt="onPrev" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:prevCondLst>'
        '<p:nextCondLst><p:cond evt="onNext" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:nextCondLst>'
        '</p:seq></p:childTnLst></p:cTn></p:par></p:tnLst></p:timing>'
    )
    timing_el = etree.fromstring(xml.encode())
    # 统一重排 cTn id（1..N），保证唯一，结构参照 microsoft/presentations 的做法
    for ctn_id, ctn in enumerate(timing_el.iter(f"{{{NS_P}}}cTn"), start=1):
        ctn.set("id", str(ctn_id))
    return etree.tostring(timing_el, encoding="unicode")


def _transition_xml(slide_index: int) -> str:
    """页面切换按页轮换：淡入淡出 / 推入 / 擦除 / 缩放 / 溶解 / 覆盖。"""
    kind = ("fade", "push", "wipe", "zoom", "dissolve", "cover")[slide_index % 6]
    if kind == "fade":
        child = "<p:fade/>"
    elif kind == "push":
        child = f'<p:push dir="{"u" if slide_index % 12 < 6 else "l"}"/>'
    elif kind == "wipe":
        child = f'<p:wipe dir="{"l" if slide_index % 12 < 6 else "u"}"/>'
    elif kind == "zoom":
        child = "<p:zoom/>"
    elif kind == "dissolve":
        child = "<p:dissolve/>"
    else:
        child = '<p:cover dir="l"/>'
    return (
        f'<p:transition xmlns:p="{NS_P}" xmlns:p14="{NS_P14}" spd="med" p14:dur="600">'
        f"{child}</p:transition>"
    )


def _rewrite_slide(
    xml_bytes: bytes,
    *,
    slide_index: int = 0,
    slide_size: tuple[int, int] = (12192000, 6858000),
) -> tuple[bytes, int, list[str]]:
    root = etree.fromstring(xml_bytes)
    specs = _shape_specs(root, slide_size)
    animatable = [s for s in specs if _should_animate(s, slide_size)]
    shape_ids = [s["id"] for s in animatable]
    for tag in ("timing", "transition"):
        for el in root.findall(f"{{{NS_P}}}{tag}"):
            root.remove(el)

    # schema 顺序：cSld, clrMapOvr, transition, timing, extLst
    insert_at = len(root)
    ext = root.find(f"{{{NS_P}}}extLst")
    if ext is not None:
        insert_at = list(root).index(ext)
    trans = etree.fromstring(_transition_xml(slide_index))
    root.insert(insert_at, trans)
    insert_at += 1
    if animatable:
        plan = _plan_slide_effects(specs, slide_index)
        time_el = etree.fromstring(_timing_xml(plan))
        root.insert(insert_at, time_el)
    return (
        etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True),
        len(shape_ids),
        shape_ids,
    )


def apply_deck_animations(path: str | Path, *, duration_ms: int = 500) -> dict[str, Any]:
    """对已保存的 pptx 就地重写每页动画与切换，返回校验统计。"""
    path = Path(path)
    with zipfile.ZipFile(path, "r") as zf:
        slide_size = _slide_size_from_package(zf)
        entries = [(info, zf.read(info.filename)) for info in zf.infolist()]

    replaced = 0
    anim_count = 0
    out_entries: list[tuple[zipfile.ZipInfo, bytes]] = []
    slide_seq = 0
    for info, data in entries:
        if _SLIDE_RE.match(info.filename):
            new_data, count, _ids = _rewrite_slide(
                data,
                slide_index=slide_seq,
                slide_size=slide_size,
            )
            slide_seq += 1
            out_entries.append((info, new_data))
            replaced += 1
            anim_count += count
        else:
            out_entries.append((info, data))

    tmp = path.with_suffix(path.suffix + ".animtmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as out:
        for info, data in out_entries:
            out.writestr(info, data)
    tmp.replace(path)
    report = inspect_deck_animations(path)
    report["rewritten_slides"] = replaced
    report["expected_animations"] = anim_count
    return report


# ---------------------------------------------------------------------------
# 校验
# ---------------------------------------------------------------------------
def _effect_delays_ms(root: etree._Element) -> list[int]:
    """读取每个入场效果上的延迟（毫秒）。"""
    delays: list[int] = []
    for ctn in root.findall(f".//{{{NS_P}}}cTn"):
        if ctn.get("presetClass") != "entr":
            continue
        cond = ctn.find(f"{{{NS_P}}}stCondLst/{{{NS_P}}}cond")
        if cond is None:
            continue
        try:
            delays.append(int(cond.get("delay") or 0))
        except ValueError:
            delays.append(-1)
    return delays


def _entrance_report(root: etree._Element, shape_ids: set[str]) -> dict[str, Any]:
    """逐个入场效果校验：类型、目标、内部结构是否合法。"""
    effect_types: dict[str, int] = {}
    targets: set[str] = set()
    invalid: list[str] = []
    motion_animations = 0
    fade_nodes = 0
    for ctn in root.findall(f".//{{{NS_P}}}cTn"):
        if ctn.get("presetClass") != "entr":
            continue
        preset = str(ctn.get("presetID") or "")
        name = _PRESET_NAME.get(preset, f"preset-{preset}")
        effect_types[name] = effect_types.get(name, 0) + 1
        spids = {
            str(tgt.get("spid") or "")
            for tgt in ctn.findall(f".//{{{NS_P}}}spTgt")
            if str(tgt.get("spid") or "")
        }
        targets |= spids
        if not spids or any(sid not in shape_ids for sid in spids):
            invalid.append(f"{name}:bad_target")
        anim_fx = ctn.findall(f".//{{{NS_P}}}animEffect")
        fade_nodes += sum(
            1 for e in anim_fx if (e.get("filter") or "").lower() == "fade" and (e.get("transition") or "") == "in"
        )
        if preset == "10":
            if not any((e.get("filter") or "").lower() == "fade" for e in anim_fx):
                invalid.append("fade:missing_animEffect")
        elif preset == "22":
            if not any((e.get("filter") or "").lower().startswith("wipe(") for e in anim_fx):
                invalid.append("wipe:missing_animEffect")
        elif preset == "23":
            if ctn.find(f".//{{{NS_P}}}animScale") is None:
                invalid.append("zoom:missing_animScale")
        elif preset == "2":
            anims = ctn.findall(f".//{{{NS_P}}}anim")
            if not anims:
                invalid.append("fly:missing_anim")
            motion_animations += len(anims)
        else:
            invalid.append(f"unsupported:{preset}")
    # 不在任何入场效果里的伪动画节点：一律判非法，避免漏网
    total_anim = len(root.findall(f".//{{{NS_P}}}anim"))
    if total_anim != motion_animations:
        invalid.append("anim:outside_entrance")
    return {
        "effect_types": effect_types,
        "targets": targets,
        "invalid_effects": invalid,
        "motion_animations": motion_animations,
        "fade_nodes": fade_nodes,
    }


def _transition_info(root: etree._Element) -> tuple[int, list[str], list[str]]:
    """返回 (切换数量, 切换类型列表, 切换方向列表)。"""
    transitions = root.findall(f"{{{NS_P}}}transition")
    kinds: list[str] = []
    dirs: list[str] = []
    for trans in transitions:
        found = "none"
        for child in trans:
            local = etree.QName(child).localname if isinstance(child.tag, str) else ""
            if local in _TRANSITION_TAGS:
                found = local
                dirs.append(str(child.get("dir") or ""))
                break
        kinds.append(found)
    return len(transitions), kinds, dirs


def _slide_ok(slide: dict[str, Any]) -> bool:
    return (
        (slide["shapes"] == 0 or slide["timing"] >= 1)
        and slide["transitions"] >= 1
        and slide["transition_valid"]
        and slide["anim_effects"] >= 1
        and slide["all_shapes_animated"]
        and not slide["invalid_targets"]
        and not slide["invalid_effects"]
        and not slide["duplicate_ids"]
    )


def inspect_deck_animations(path: str | Path) -> dict[str, Any]:
    """真实读取 pptx 内部 XML，校验动画类型、目标覆盖与页面切换。"""
    path = Path(path)
    slides: list[dict[str, Any]] = []
    with zipfile.ZipFile(path, "r") as zf:
        slide_size = _slide_size_from_package(zf)
        names = sorted(
            (n for n in zf.namelist() if _SLIDE_RE.match(n)),
            key=lambda n: int(_SLIDE_RE.match(n).group(1)),  # type: ignore[union-attr]
        )
        for name in names:
            root = etree.fromstring(zf.read(name))
            specs = _shape_specs(root, slide_size)
            animatable_ids = _animatable_shape_ids(root, slide_size)
            shape_ids = set(animatable_ids)
            timings = root.findall(f"{{{NS_P}}}timing")
            ent = _entrance_report(root, shape_ids)
            transitions, trans_kinds, trans_dirs = _transition_info(root)
            transition_valid = bool(trans_kinds) and all(k in _TRANSITION_TAGS for k in trans_kinds)
            invalid_targets = sorted(t for t in ent["targets"] if t not in shape_ids)
            ctn_ids = [str(c.get("id")) for c in root.findall(f".//{{{NS_P}}}cTn")]
            duplicate_ids = len(ctn_ids) != len(set(ctn_ids))
            delays = _effect_delays_ms(root)
            max_delay_ms = max(delays) if delays else 0
            simultaneous = bool(delays) and all(d == 0 for d in delays)
            all_shapes_animated = (not animatable_ids) or shape_ids.issubset(ent["targets"])
            anim_count = sum(ent["effect_types"].values())
            slides.append(
                {
                    "slide": name.rsplit("/", 1)[-1],
                    "shapes": len(animatable_ids),
                    "total_shapes": len(specs),
                    "timing": len(timings),
                    "anim_effects": anim_count,
                    "fade_effects": ent["effect_types"].get("fade", 0),
                    "fade_nodes": ent["fade_nodes"],
                    "effect_types": ent["effect_types"],
                    "animated_targets": len(ent["targets"] & shape_ids),
                    "transitions": transitions,
                    "transition_types": trans_kinds,
                    "transition_dirs": trans_dirs,
                    "transition_fade": "fade" in trans_kinds,
                    "transition_valid": transition_valid,
                    "motion_animations": ent["motion_animations"],
                    "invalid_targets": invalid_targets,
                    "invalid_effects": ent["invalid_effects"],
                    "duplicate_ids": duplicate_ids,
                    "max_delay_ms": max_delay_ms,
                    "simultaneous": simultaneous,
                    "all_shapes_animated": all_shapes_animated,
                    "effects_used": sorted(ent["effect_types"].keys()),
                }
            )
            slides[-1]["valid"] = _slide_ok(slides[-1])

    effect_totals: dict[str, int] = {}
    transition_totals: dict[str, int] = {}
    for s in slides:
        for k, v in s["effect_types"].items():
            effect_totals[k] = effect_totals.get(k, 0) + v
        for k in s["transition_types"]:
            transition_totals[k] = transition_totals.get(k, 0) + 1
    ok_slides = [s for s in slides if s["valid"]]
    non_fade_effects = sum(v for k, v in effect_totals.items() if k != "fade")
    non_fade_transitions = sum(v for k, v in transition_totals.items() if k != "fade")
    variety_ok = (
        len({k for k in effect_totals if k != "fade"}) >= 2
        and non_fade_effects >= 2
        and non_fade_transitions >= 1
    )
    return {
        "slides": len(slides),
        "animated_slides": len(ok_slides),
        "anim_effects": sum(s["anim_effects"] for s in slides),
        "fade_effects": sum(s["fade_effects"] for s in slides),
        "motion_animations": sum(s["motion_animations"] for s in slides),
        "transitions": sum(s["transitions"] for s in slides),
        "transition_fade": all(s["transition_fade"] for s in slides) if slides else False,
        "effect_types": effect_totals,
        "transition_types": transition_totals,
        "variety_ok": variety_ok,
        "invalid_targets": sorted({t for s in slides for t in s["invalid_targets"]}),
        "invalid_effects": sorted({e for s in slides for e in s["invalid_effects"]}),
        "all_shapes_animated": all(s["all_shapes_animated"] for s in slides) and len(slides) > 0,
        "simultaneous": all(s["simultaneous"] for s in slides) and len(slides) > 0,
        "max_delay_ms": max((s["max_delay_ms"] for s in slides), default=0),
        "all_valid": len(ok_slides) == len(slides) and len(slides) > 0 and variety_ok,
        "per_slide": slides,
    }


def verify_animations(path: str | Path | dict[str, Any]) -> dict[str, Any]:
    report = path if isinstance(path, dict) else inspect_deck_animations(path)
    if not report["all_valid"]:
        bad = [
            f"{s['slide']}(shapes={s['shapes']}, targets={s['animated_targets']}, "
            f"delay={s['max_delay_ms']}, effects={s.get('effects_used')}, "
            f"trans={s.get('transition_types')}, invalid={s.get('invalid_effects')})"
            for s in report.get("per_slide", [])
            if not s.get("valid")
        ]
        reason = f"{report['animated_slides']}/{report['slides']} 页动画校验通过"
        if not report.get("variety_ok", False):
            reason += (
                f"；整册动画类型过于单一 effects={report.get('effect_types')} "
                f"transitions={report.get('transition_types')}（需混用擦除/缩放/飞入等）"
            )
        raise RuntimeError(f"PPTX 动画校验失败：{reason}，问题页 {bad[:5]}")
    return report