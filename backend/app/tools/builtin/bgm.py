"""按视频内容铺背景音乐：`media.add_bgm`。

## 为什么需要它

此前成片只有旁白 + 极轻的氛围垫音（`media.dub_video`），没有真正的配乐；
模板偶尔能从 `spec.audio` 引用外部音频，但用户得自己准备素材。2026-12-23
用户提出「根据视频内容适当的添加 BGM」：希望做完片子后能按内容气质自动挑一条
合适的配乐，而不是固定塞同一段循环和弦。

## 做法

- 内置 6 条无版权配乐（`backend/app/assets/bgm/*.m4a`，由站内音乐模型生成），
  覆盖温暖治愈 / 科技商务 / 国风 / 轻松明亮 / 活力动感 / 纪录大片；
- `mood="auto"` 时从 `context`（视频文案、镜头概要）+ 片名 + 本轮原话里按关键词
  判断内容气质，挑最贴近的一条；模型也可以直接指定风格；
- 用 ffmpeg 把 BGM 铺在原片音轨下面：原片有人声时走侧链压缩（ducking），
  人声一出来配乐自动让路，话音间隙再托起来；原片无声则直接铺到合适响度；
- 视频流 `copy`，只重编音轨，产物是新 artifact，不改原片。
"""

from __future__ import annotations

import contextlib
import re
from pathlib import Path
from typing import Any

from ...core.subprocess_utils import run_with_tree_kill
from ...domain.enums import ArtifactType
from ...domain.media import KIND_VIDEO
from ..spec import ToolContext, tool

#: 内置配乐库。键会写进产物 extra 与返回结果，保持稳定。
BGM_STYLES: dict[str, dict[str, Any]] = {
    "warm": {
        "name": "温暖治愈",
        "instruments": "钢琴与木吉他，柔和弦乐铺底",
        "file": "warm.m4a",
        "desc": "温暖、舒缓、有陪伴感；适合情感故事、人物、生活、毕业、公益、旅行慢片",
        "keywords": [
            "温暖", "治愈", "情感", "爱情", "亲情", "友情", "家庭", "生活", "人物", "故事",
            "回忆", "怀旧", "毕业", "公益", "节日", "感恩", "陪伴", "旅行", "旅拍", "日记",
            "手作", "咖啡", "民宿", "温柔", "唯美", "慢生活", "成长", "岁月", "温暖治愈",
            "warm", "cozy", "emotional", "family", "story", "nostalgic", "gentle",
        ],
    },
    "tech": {
        "name": "科技商务",
        "instruments": "干净合成器琶音、轻电子鼓点与温暖贝斯",
        "file": "tech.m4a",
        "desc": "现代、克制、有推进感；适合科技产品、发布会、企业宣传、金融、数据汇报、路演",
        "keywords": [
            "科技", "技术", "产品", "发布", "发布会", "商务", "企业", "公司", "品牌", "创新",
            "未来", "数字", "智能", "ai", "人工智能", "互联网", "软件", "金融", "经济",
            "数据", "汇报", "路演", "峰会", "论坛", "新品", "极客", "创业", "效率", "办公",
            "工作", "总结", "报告", "系统", "平台", "解决方案", "光伏", "新能源", "芯片",
            "tech", "startup", "corporate", "business", "product", "digital",
        ],
    },
    "guofeng": {
        "name": "国风雅韵",
        "instruments": "古筝与竹笛为主，配轻柔弦乐和缓鼓点",
        "file": "guofeng.m4a",
        "desc": "悠远、典雅、有东方气韵；适合历史文化、古城古镇、非遗、文旅、茶叶陶瓷、书画诗词",
        "keywords": [
            "国风", "古风", "中国风", "传统", "历史", "文化", "非遗", "文物", "古迹", "古城",
            "古镇", "古都", "洛阳", "长安", "西安", "开封", "敦煌", "江南", "茶", "瓷", "书画",
            "诗词", "汉服", "中医", "节气", "山水", "古典", "古韵", "东方", "古筝", "竹笛",
            "朝代", "博物馆", "文旅", "名胜", "古建", "民俗", "丝绸之路", "黄河", "运河",
            "非物质文化遗产", "传统文化", "chinese", "heritage", "tradition",
        ],
    },
    "light": {
        "name": "轻松明亮",
        "instruments": "尤克里里与木琴为主，配轻快拍手和柔和贝斯",
        "file": "light.m4a",
        "desc": "清新、轻快、不打扰；适合美食、校园、亲子、萌宠、日常 vlog、教程、科普口播",
        "keywords": [
            "美食", "探店", "亲子", "儿童", "孩子", "宠物", "萌宠", "vlog",
            "日常", "好物", "开箱", "种草", "穿搭", "教程", "教学", "讲解", "口播", "轻快",
            "清新", "活泼", "明亮", "露营", "周末", "旅行攻略", "手账", "小技巧", "干货",
            "科普", "知识", "原理", "冷知识", "动物", "自然科普", "英语", "口语", "学习",
            "课程", "培训", "演示", "入门", "读书", "背单词", "语法", "发音", "听写",
            "food", "cooking", "campus", "kids", "tutorial", "study", "sharing",
        ],
    },
    "upbeat": {
        "name": "活力动感",
        "instruments": "明快流行鼓点与跳跃合成器",
        "file": "upbeat.m4a",
        "desc": "有节奏、有冲劲；适合运动健身、赛事、活动快剪、招募、青春、潮流、大促",
        "keywords": [
            "运动", "健身", "跑步", "篮球", "足球", "比赛", "赛事", "青春", "活力", "动感",
            "节奏", "卡点", "快剪", "活动", "招募", "招新", "音乐节", "街舞", "潮流", "时尚",
            "促销", "大促", "挑战", "极限", "冒险", "游戏", "电竞", "能量", "冲刺", "加油",
            "热血", "团建", "招生", "迎新", "校庆", "开学", "校园", "高校", "大学", "学院",
            "高考", "考生", "报考", "志愿", "新生", "社团", "运动会", "体育", "basketball",
            "nba", "party", "sport", "fitness", "energetic", "sale", "promo",
        ],
    },
    "cinematic": {
        "name": "纪录大片",
        "instruments": "开阔弦乐与清澈钢琴，远处定音鼓铺底",
        "file": "cinematic.m4a",
        "desc": "大气、开阔、有纵深；适合纪录片、城市形象片、航拍风光、人文专题、致敬与回顾",
        "keywords": [
            "纪录片", "纪实", "航拍", "风光", "山河", "城市形象", "城市宣传片", "国家形象",
            "自然纪录", "自然风光", "野生动物", "生态纪录", "大气", "史诗", "宏阔", "开阔",
            "人文", "专题", "致敬", "成就", "建设", "发展", "历程", "纪念", "战争", "时代",
            "震撼", "壮丽", "辽远", "星空", "海洋", "山脉", "国家", "家国", "厚重", "年份",
            "近代", "历史进程", "时代变迁",
            "documentary", "epic", "cinematic", "aerial", "landscape", "trailer",
        ],
    },
}

#: 用户 / 模型可能直接说出的风格词，统一映射到库里的键。
_STYLE_ALIASES: dict[str, str] = {
    "warm": "warm", "温暖": "warm", "治愈": "warm", "情感": "warm", "舒缓": "warm",
    "温柔": "warm", "温情": "warm", "生活": "warm", "钢琴": "warm", "民谣": "warm",
    "tech": "tech", "科技": "tech", "商务": "tech", "企业": "tech", "现代": "tech",
    "电子": "tech", "发布会": "tech", "产品": "tech", "科技感": "tech",
    "guofeng": "guofeng", "国风": "guofeng", "古风": "guofeng", "中国风": "guofeng",
    "古典": "guofeng", "传统": "guofeng", "古筝": "guofeng", "东方": "guofeng", "国韵": "guofeng",
    "light": "light", "轻快": "light", "清新": "light", "明亮": "light", "轻松": "light",
    "活泼": "light", "轻音乐": "light", "acoustic": "light", "folk": "light", "小清新": "light",
    "upbeat": "upbeat", "活力": "upbeat", "动感": "upbeat", "欢快": "upbeat", "热情": "upbeat",
    "运动": "upbeat", "节奏": "upbeat", "pop": "upbeat", "energetic": "upbeat",
    "cinematic": "cinematic", "大片": "cinematic", "电影感": "cinematic", "史诗": "cinematic",
    "记录片": "cinematic", "纪录": "cinematic", "纪录片": "cinematic", "大气": "cinematic",
    "orchestral": "cinematic", "documentary": "cinematic", "epic": "cinematic",
}

_AUTO_TOKENS = {"", "auto", "自动", "智能", "auto-select", "automatic", "default", "匹配", "自动匹配"}
#: 无法判断内容气质时的兜底：轻松明亮、不抢人声，比默认铺「大片弦乐」更不容易出错。
_FALLBACK_STYLE = "light"


def bgm_asset_dir() -> Path:
    """内置 BGM 的存放目录（随 backend.app 一起打包）。"""
    return Path(__file__).resolve().parents[2] / "assets" / "bgm"


def bgm_file(style_id: str) -> Path:
    info = BGM_STYLES.get(style_id) or BGM_STYLES[_FALLBACK_STYLE]
    return bgm_asset_dir() / str(info["file"])


def _scores(text: str) -> dict[str, int]:
    haystack = (text or "").lower()
    scores: dict[str, int] = {}
    for style_id, info in BGM_STYLES.items():
        score = 0
        for keyword in info.get("keywords") or []:
            word = str(keyword).lower()
            if not word:
                continue
            # 中文按出现次数累积；英文按词边界匹配，避免 "ai" 命中 "train"
            if re.fullmatch(r"[a-z0-9 ]+", word):
                hits = len(re.findall(rf"\b{re.escape(word)}\b", haystack))
            else:
                hits = haystack.count(word)
            score += hits
        if score:
            scores[style_id] = score
    return scores


def _explicit_style_id(mood: str) -> str:
    """把显式风格说法（键、别名或夹着别名的一句话）映射到曲库键，认不出返回空串。"""
    requested = str(mood or "").strip()
    if not requested:
        return ""
    lowered = requested.lower()
    if lowered in BGM_STYLES:
        return lowered
    if lowered in _STYLE_ALIASES:
        return _STYLE_ALIASES[lowered]
    if requested in _STYLE_ALIASES:
        return _STYLE_ALIASES[requested]
    for alias in sorted(_STYLE_ALIASES, key=len, reverse=True):
        if alias and (alias in lowered or alias in requested):
            return _STYLE_ALIASES[alias]
    return ""


def _style_mentioned(style_id: str, text: str) -> bool:
    """用户原话里是否明确点名了某个配乐风格（避免把「科技视频」误当「要科技风配乐」）。"""
    raw = str(text or "").strip()
    if not raw:
        return False
    lowered = raw.lower()
    candidates = [style_id, str((BGM_STYLES.get(style_id) or {}).get("name") or "")]
    candidates.extend(alias for alias, mapped in _STYLE_ALIASES.items() if mapped == style_id)
    for token in candidates:
        token = str(token or "").strip()
        if not token:
            continue
        low = token.lower()
        if re.fullmatch(r"[a-z0-9 ]+", low):
            if re.search(rf"(?<![a-z0-9]){re.escape(low)}(?![a-z0-9])", lowered):
                return True
        elif token in raw or low in lowered:
            return True
    return False


def select_bgm(mood: str = "auto", context: str = "") -> tuple[str, str]:
    """按 `mood` 与内容文本选一条 BGM，返回 `(风格键, 选择理由)`。

    - 显式风格（warm / 古风 / 欢快…）：直接命中，理由说明是显式指定；
    - auto：把 context 里各风格的关键词打分，取最高分；没有线索时落回轻松明亮。
    """
    requested = str(mood or "").strip()
    lowered = requested.lower()
    if lowered and lowered not in _AUTO_TOKENS:
        # 1) 完全相同的键或别名，或一句话里夹着风格词（例如「温暖一点的钢琴」）
        style = _explicit_style_id(requested)
        if not style:
            # 2) 识别不出来时就把它当作内容描述，跟 context 一起参与推断
            inferred, reason = _infer_style(f"{requested} {context}")
            if inferred != _FALLBACK_STYLE:
                return inferred, reason
            return inferred, f"未识别出明确风格，选用百搭的「{BGM_STYLES[inferred]['name']}」"
        info = BGM_STYLES[style]
        return style, f"按指定风格「{info['name']}」选用（{info['instruments']}）"

    inferred, reason = _infer_style(context)
    return inferred, reason


def choose_bgm(
    mood: str = "auto", context: str = "", user_message: str = ""
) -> tuple[str, str]:
    """面向工具调用的最终选曲入口。

    模型经常「好心」替用户把 mood 猜成 cinematic / tech，结果所有视频都铺同一条。
    这里加一道闸：**只有用户原话确实点名了某种风格，才采纳具体 mood**；否则一律
    按 context（视频主题/文案/镜头概要）+ 片名 + 用户原话重新做内容匹配。
    """
    requested = str(mood or "").strip()
    user_text = str(user_message or "").strip()
    if requested and requested.lower() not in _AUTO_TOKENS:
        explicit = _explicit_style_id(requested)
        if explicit and (not user_text or _style_mentioned(explicit, user_message)):
            return select_bgm(requested, context)
        # 模型自行指定的风格不作数：合并原话一起按内容重选，避免全站都是同一条 BGM。
    merged = " ".join(part for part in (context, user_text) if part).strip()
    return select_bgm("auto", merged)


def _infer_style(context: str) -> tuple[str, str]:
    text = (context or "").strip()
    if not text:
        info = BGM_STYLES[_FALLBACK_STYLE]
        return _FALLBACK_STYLE, f"没有内容线索，先用百搭的「{info['name']}」垫乐"
    scores = _scores(text)
    if not scores:
        info = BGM_STYLES[_FALLBACK_STYLE]
        return _FALLBACK_STYLE, f"内容里没有明显风格线索，选用百搭的「{info['name']}」"
    # 同分时按库里的声明顺序取靠前的，保证结果稳定
    order = list(BGM_STYLES)
    style = max(scores, key=lambda key: (scores[key], -order.index(key)))
    info = BGM_STYLES[style]
    matched = [
        str(word)
        for word in info.get("keywords") or []
        if str(word).lower() in text.lower()
    ][:4]
    hint = f"内容提到「{'、'.join(matched)}」" if matched else "内容气质相符"
    return style, f"{hint}，选用「{info['name']}」（{info['instruments']}）"


def _probe_video(path: Path) -> tuple[float, bool]:
    """返回 `(时长秒, 是否带音轨)`。"""
    try:
        import av

        with av.open(str(path)) as container:
            duration = 0.0
            if container.duration is not None:
                duration = float(container.duration / av.time_base)
            has_audio = len(container.streams.audio) > 0
            if duration <= 0:
                for stream in container.streams:
                    if stream.duration is not None and stream.time_base is not None:
                        duration = max(duration, float(stream.duration * stream.time_base))
            return round(duration, 2), has_audio
    except Exception:
        return 0.0, False


def mix_bgm(
    source: Path,
    target: Path,
    style_id: str,
    *,
    span: float,
    has_audio: bool,
    gain: float | None = None,
) -> str:
    """把内置 BGM 混进 `source` 写到 `target`。成功返回空串，失败返回原因。"""
    from .media import _ffmpeg_exe

    ffmpeg = _ffmpeg_exe()
    if not ffmpeg:
        return "本机找不到 ffmpeg，没法混背景音乐。"
    track = bgm_file(style_id)
    if not track.is_file():
        return f"内置配乐文件缺失：{track.name}"

    span = max(1.0, float(span or 0.0))
    if gain is None or gain <= 0:
        # 有人声时压到人声下面（-12dB 左右），由侧链压缩继续闪避；
        # 纯画面片则铺到正常听感，近似 -18 LUFS。
        gain = 0.26 if has_audio else 0.85
    gain = max(0.02, min(1.5, float(gain)))

    fade_in = min(1.6, max(0.2, span * 0.12))
    fade_out_dur = min(2.4, max(0.4, span * 0.16))
    fade_out_start = max(0.0, span - fade_out_dur)
    trim = f"atrim=0:{span:.3f},asetpts=PTS-STARTPTS"

    if has_audio:
        # 原片有音轨（通常是旁白或现场声）：BGM 压低后走侧链压缩，
        # 人声一出现配乐自动让路，话音间隙再托起来，避免盖住字。
        graph = (
            f"[1:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"{trim},volume={gain:.3f},"
            f"afade=t=in:st=0:d={fade_in:.2f},"
            f"afade=t=out:st={fade_out_start:.3f}:d={fade_out_dur:.2f}[bg];"
            f"[0:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"apad,{trim}[voice];"
            "[voice]asplit=2[voice_mix][voice_sc];"
            "[bg][voice_sc]sidechaincompress="
            "threshold=0.025:ratio=4:attack=20:release=300:makeup=1[bg_duck];"
            f"[voice_mix][bg_duck]amix=inputs=2:duration=longest:normalize=0,"
            f"alimiter=limit=0.95,{trim}[aout]"
        )
    else:
        # 没有原音轨：BGM 直接铺满全片，首尾淡入淡出并统一到 -18 LUFS。
        graph = (
            f"[1:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"{trim},volume={gain:.3f},"
            "loudnorm=I=-18:TP=-1.5:LRA=11,aresample=48000,"
            f"afade=t=in:st=0:d={fade_in:.2f},"
            f"afade=t=out:st={fade_out_start:.3f}:d={fade_out_dur:.2f},"
            f"{trim}[aout]"
        )

    command = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(source),
        "-stream_loop",
        "-1",
        "-i",
        str(track),
        "-filter_complex",
        graph,
        "-map",
        "0:v:0",
        "-map",
        "[aout]",
        "-c:v",
        "copy",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-ar",
        "48000",
        "-ac",
        "2",
        "-t",
        f"{span:.3f}",
        "-movflags",
        "+faststart",
        str(target),
    ]
    try:
        done = run_with_tree_kill(command, capture_output=True, timeout=300)
    except Exception as exc:
        return f"混音失败：{exc}"
    if not target.is_file() or target.stat().st_size < 4096:
        detail = (done.stderr or b"").decode("utf-8", "ignore")[-400:].strip()
        return f"混音失败。{detail or 'ffmpeg 没有产出文件。'}"
    return ""


@tool(
    "media.add_bgm",
    "根据视频内容铺一条合适的背景音乐（BGM）并自动混音。"
    "**做视频时用户没有明确说「不要配乐 / 保持静音」时，成片后默认用本工具按内容配一条**，"
    "不用等用户开口；用户明确说不要配乐、只要现场声时才跳过。"
    "**mood 默认传 auto，不要自己替用户判断成 cinematic/tech 等具体风格；**"
    "只有用户原话明确说了配乐风格（如「国风配乐」「科技感」「轻快一点」「动感」「治愈」「大片感」）时才传对应 mood。"
    "后端会按 context（视频主题/文案/镜头概要）+ 片名 + 用户原话自动挑选风格；"
    "可选值：warm 温暖治愈 / tech 科技商务 / guofeng 国风雅韵 / light 轻松明亮 / "
    "upbeat 活力动感 / cinematic 纪录大片。"
    "context 写清这条片子在讲什么、什么气质（如「老虎习性科普短片，轻松讲解动物知识」）；"
    "不要只写「宣传片」「视频」这类空词，否则容易选偏。"
    "已有旁白时会自动压低 BGM 并在说话时侧链闪避（ducking），不会盖住人声；"
    "无声视频则直接铺到合适响度。BGM 自动循环补足时长、首尾淡入淡出；画面原样保留，"
    "产物是新的 mp4，原片不动。video 传文件名或 artifact_id，不传取本会话最近一个视频。"
    "用户想换一种感觉时改 mood 或传更准确的 context 再调一次即可；volume 一般不用传。",
    risk="low",
)
def add_bgm(
    ctx: ToolContext,
    video: str = "",
    mood: str = "auto",
    context: str = "",
    volume: float = 0.0,
    output_name: str = "",
) -> dict[str, Any]:
    from .media import _resolve_upload, _save_artifact

    try:
        upload = _resolve_upload(ctx, video, kinds={KIND_VIDEO})
    except ValueError as exc:
        return {"ok": False, "error": str(exc), "_summary": "没有可加配乐的视频"}
    source = Path(upload.path)
    if not source.is_file():
        return {"ok": False, "error": f"找不到视频 {source.name}。", "_summary": "源视频不存在"}

    span, has_audio = _probe_video(source)
    if span <= 0:
        return {"ok": False, "error": f"读不到视频 {source.name} 的时长。", "_summary": "视频时长未知"}

    # 自动挑风格时把能拿到内容线索都算上：显式 context 为主，片名和用户原话兜底
    context_text = " ".join(part for part in (context, source.stem) if part).strip()
    user_message = str(getattr(ctx, "message", "") or "")
    style_id, reason = choose_bgm(mood, context_text, user_message)
    info = BGM_STYLES[style_id]

    stem = source.stem
    target_name = (output_name or "").strip() or f"{stem}_配乐.mp4"
    if not target_name.lower().endswith(".mp4"):
        target_name += ".mp4"
    target = ctx.storage.new_artifact_path(target_name)

    error = mix_bgm(
        source,
        target,
        style_id,
        span=span,
        has_audio=has_audio,
        gain=(float(volume) if volume and volume > 0 else None),
    )
    if error:
        with contextlib.suppress(OSError):
            target.unlink(missing_ok=True)
        return {"ok": False, "error": error, "_summary": "BGM 混音失败"}

    artifact = _save_artifact(
        ctx,
        path=target,
        artifact_type=ArtifactType.VIDEO,
        filename=target_name,
        content_type="video/mp4",
        extra={
            "engine": "ffmpeg",
            "bgm": style_id,
            "bgm_name": info["name"],
            "bgm_source": "builtin",
            "ducked": has_audio,
        },
    )
    mode_note = "已在人声下自动闪避" if has_audio else "按画面片铺到标准响度"
    return {
        "ok": True,
        "artifact_id": artifact.id,
        "filename": artifact.filename,
        "seconds": span,
        "bgm": style_id,
        "bgm_name": info["name"],
        "bgm_instruments": info["instruments"],
        "reason": reason,
        "ducked": has_audio,
        "_summary": f"已为《{target_name}》配上「{info['name']}」BGM（{mode_note}）",
    }