"""离线人声：`media.synthesize_voice`。

## 为什么需要它

2026-12-12 用户提了一句「这个视频虽然有字幕，但是没声音啊……我说的声音是那种附带
讲解的人声」。查下来后端全量 grep `tts|synthesiz|speech` 零命中——agent 只能把已有
的 `<Audio src>` 塞进 Remotion，自己造不出一句旁白，所以那支 15 秒片只有垫音。

本机（Windows）的 `System.Speech` 自带 5 个音色，其中中文有三个：
`Microsoft Huihui Desktop`（女）、`Microsoft Yaoyao`（女）、`Microsoft Kangkang`（男）。
调它合成不联网、不花钱、也不依赖 `code.run_python`（那个还是停用状态）。

## 产物落到哪儿

写到 `frontend/dist/media/`，靠 SPA 的兜底路由以 `/media/<name>.wav` 提供——
Remotion 渲染时会去 `http://127.0.0.1:8000/media/xxx.wav` 取，和之前手搓的
`bgm.wav` 走同一条路。不建 artifact：它是渲染的中间素材，不该出现在产物卡里。

注意 `vite build` 会清空 dist，所以这些 wav 只保证当次可用；真要长期留，得在
`frontend/public/media/` 里也放一份（那是构建时复制过去的）。
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

from ...core.subprocess_utils import run_with_tree_kill
from ...domain.enums import ArtifactType
from ...domain.media import KIND_VIDEO
from ..spec import ToolContext, tool

# 一条旁白 300 字 ≈ 60 秒；再长就不该用「一次合成」了
MAX_CHARS = 600

VOICES = {
    "female": "Microsoft Huihui Desktop",
    "female2": "Microsoft Yaoyao",
    "male": "Microsoft Kangkang",
}

# edge-tts 的神经音色比 SAPI 自然得多——用户 2026-12-12 的原话是「声音很粗糙，
# 很机械，不柔和」，那是拼接式 SAPI 的天花板，靠调 rate 补不回来。
# 它走微软在线语音、免费、不消耗模型额度；没网或没装时自动退回 SAPI，
# 保证断网也有声音，只是音质降一档。
#
# 2026-12-22：用户反馈成片旁白仍然生硬。查到本机 .venv 根本没装 edge-tts，
# 每次都静默退回 SAPI；而且英文稿也套中文音色（Huihui/Kangkang 念英文），
# 双重失真。现在按文案语言选母语音色，并把 edge-tts 写进 media 依赖。
EDGE_VOICES: dict[str, dict[str, str]] = {
    "zh": {
        "female": "zh-CN-XiaoxiaoNeural",  # 自然温和，口播/讲解首选
        "female2": "zh-CN-XiaoyiNeural",
        "male": "zh-CN-YunxiNeural",  # 年轻男声，偏口语
        "male2": "zh-CN-YunjianNeural",  # 纪录片/宣传片旁白，沉稳有力
    },
    "en": {
        "female": "en-US-AvaNeural",  # 最接近真人对话的语气
        "female2": "en-US-EmmaNeural",
        "male": "en-US-AndrewNeural",
        "male2": "en-US-BrianNeural",
    },
}

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_LATIN_RE = re.compile(r"[A-Za-z]")
# 念出来会显得「机器念稿」的标记：markdown 强调、标题井号、链接语法、表情符号
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_MD_MARKS_RE = re.compile(r"[*_`#>|]")
_EMOJI_RE = re.compile(
    "[\U0001f000-\U0001faff\U00002600-\U000027bf\U0000fe0f\U0001f1e6-\U0001f1ff]"
)


def clean_for_speech(text: str) -> str:
    """把文案整理成适合朗读的纯文本：去 markdown 标记/表情，别让 TTS 把符号念出来。"""
    value = _MD_LINK_RE.sub(r"\1", text or "")
    value = _MD_MARKS_RE.sub("", value)
    value = _EMOJI_RE.sub("", value)
    # 行首的列表符号和多余空行会让朗读节奏断成一口一口的，收成正常停顿
    value = re.sub(r"(?m)^\s*[-+•]\s+", "", value)
    value = re.sub(r"[ \t]+", " ", value)
    value = re.sub(r"\n{3,}", "\n\n", value)
    return value.strip()


def detect_language(text: str) -> str:
    """按字符占比判语言：中文稿沿用中文音色，纯英文稿换母语音色。"""
    cjk = len(_CJK_RE.findall(text or ""))
    latin = len(_LATIN_RE.findall(text or ""))
    if latin > 0 and latin >= cjk * 2:
        return "en"
    return "zh"


def pick_edge_voice(text: str, voice_key: str = "female") -> tuple[str, str]:
    """返回 (语言, edge-tts 音色名)。未知音色键回退回该语言下最自然的默认女声。"""
    lang = detect_language(text)
    key = (voice_key or "female").strip().lower()
    table = EDGE_VOICES[lang]
    return lang, table.get(key, table["female"])


def split_sentences(text: str) -> list[str]:
    """把一段文案切成句子，用来控制句与句之间的「呼吸」。

    2026-12-22 用户第二轮反馈：声音要更真实，一句话读完不要戛然而止、减少 AI 味。
    整段丢给 TTS 时句间停顿完全由模型决定，往往一口气念完、句尾干净得像被剪断。
    按句子分开合成、句间插一段带轻微抖动的停顿（0.42～0.56s），句尾再留气口，
    才有真人播讲的节奏。
    """
    parts: list[str] = []
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        # 中文标点直接断句；英文的 .!? 后面得跟空白或行尾才算句末（别把 1.53 拆开）
        chunks = re.findall(r".+?(?:[。！？；…]+|[.!?]+(?=\s|$))|.+$", line)
        parts.extend(chunk.strip() for chunk in chunks if chunk.strip())
    return parts or ([text.strip()] if (text or "").strip() else [])


def _edge_mp3(
    text: str, voice_name: str, pace: str, tone: str, mp3: Path, python_exe: str
) -> str:
    """调一次 edge-tts 把 `text` 写进 `mp3`。成功返回空串，否则返回失败原因。"""
    last_reason = ""
    # 在线合成偶发超时/断连：再试一次再退回 SAPI，别一次抖动就掉回机械音
    for _ in range(2):
        mp3.unlink(missing_ok=True)
        try:
            done = run_with_tree_kill(
                [
                    python_exe,
                    "-m",
                    "edge_tts",
                    "--voice",
                    voice_name,
                    f"--rate={pace}",
                    f"--pitch={tone}",
                    "--text",
                    text,
                    "--write-media",
                    str(mp3),
                ],
                capture_output=True,
                timeout=120,
            )
        except subprocess.TimeoutExpired:
            last_reason = "edge-tts 超时"
            continue
        except OSError as exc:
            return f"edge-tts 调不起来：{exc}"
        if mp3.is_file() and mp3.stat().st_size >= 1024:
            return ""
        detail = (done.stderr or b"").decode("utf-8", "ignore")[:200].strip()
        last_reason = f"edge-tts 没有产出（可能没网）：{detail or '空文件'}"
    return last_reason or "edge-tts 没有产出"


def _read_wav_frames(path: Path) -> tuple[int, bytes]:
    """读 16bit PCM 单声道 wav 的采样率与帧数据。"""
    import wave

    with wave.open(str(path), "rb") as reader:
        rate = reader.getframerate()
        channels = reader.getnchannels()
        frames = reader.readframes(reader.getnframes())
    if channels > 1:
        # 只取第一声道：edge-tts 转出来固定单声道，这里只是兜底
        step = channels * 2
        frames = b"".join(frames[i : i + 2] for i in range(0, len(frames), step))
    return rate, frames


def _trim_edge_silence(frames: bytes, rate_hz: int) -> bytes:
    """剪掉 edge-tts 合成开头/结尾自带的静音。

    神经音色每段开头约有 0.15～0.25s 的空白，原样按 `at` 秒贴进时间线，人声就会比
    画面/字幕晚半拍。这里按短时峰值找到第一个和最后一个有声音的采样点：开头只留
    20ms 起音（不切辅音），结尾留 100ms 收尾，后面的呼吸停顿和余韵由拼接时补。
    """
    import array

    if len(frames) < 4:
        return frames
    pcm = array.array("h")
    pcm.frombytes(frames)
    peak = max(max(pcm), -min(pcm))
    if peak < 200:  # 几乎全静音，别乱剪
        return frames
    threshold = max(350, int(peak * 0.03))
    step = max(1, rate_hz // 1000)  # 1ms 一档

    def loud(i: int) -> bool:
        chunk = pcm[i : i + step]
        return max(chunk) >= threshold or -min(chunk) >= threshold

    first = next((i for i in range(0, len(pcm), step) if loud(i)), None)
    last = None
    for i in range(len(pcm) - step, -1, -step):
        if loud(i):
            last = i + step
            break
    if first is None or last is None:
        return frames
    start = max(0, first - int(rate_hz * 0.02))
    end = min(len(pcm), last + int(rate_hz * 0.10))
    if end - start < rate_hz * 0.1:
        return frames
    return pcm[start:end].tobytes()


def _synthesize_edge(
    body: str, voice_name: str, rate: int, target: Path, pitch: int = 0
) -> str:
    """用 edge-tts 合成到 `target`（48kHz 单声道 wav）。

    按句合成再拼接：句间加自然的呼吸停顿，句尾留一点衰减尾巴（轻混响 + 淡出），
    避免整段平铺直叙、念完就「啪」地断掉。
    返回空串表示成功；否则返回失败原因，调用方据此退回 SAPI。
    """
    try:
        import edge_tts  # noqa: F401
    except Exception:
        return "没有装 edge-tts"
    import sys

    from .media import _ffmpeg_exe

    # edge-tts 的 rate 是百分比字符串；SAPI 的 -10～10 档按一档 5% 换算。
    # 必须用 `--rate=-5%` 这种等号写法：`-5%` 以短横线开头，argparse 会把它
    # 当成另一个选项，直接抛 usage 错误（实测踩过）。
    # 默认再放慢 4%：神经音色原速偏「播音腔」，稍慢一点更像真人娓娓道来。
    pace = f"{max(-50, min(50, int(rate) * 5 - 4)):+d}%"
    # pitch 每档 2Hz（-10～10 档 = ±20Hz），小一点就够：略降更沉稳，别做成变声器
    safe_pitch = max(-10, min(10, int(pitch or 0)))
    tone = f"{safe_pitch * 2:+d}Hz"

    sentences = split_sentences(body)
    if not sentences:
        return "没有可朗读的文本"

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        # 1) 逐句合成 mp3 → wav（48k/16bit/单声道），拿到 PCM
        clips: list[tuple[int, bytes, str]] = []
        for index, sentence in enumerate(sentences):
            mp3 = tmp_dir / f"s{index}.mp3"
            wav = tmp_dir / f"s{index}.wav"
            reason = _edge_mp3(
                sentence, voice_name, pace, tone, mp3, sys.executable
            )
            if reason:
                return reason
            try:
                run_with_tree_kill(
                    [
                        _ffmpeg_exe(),
                        "-hide_banner",
                        "-loglevel",
                        "error",
                        "-i",
                        str(mp3),
                        "-ar",
                        "48000",
                        "-ac",
                        "1",
                        "-c:a",
                        "pcm_s16le",
                        "-y",
                        str(wav),
                    ],
                    capture_output=True,
                    timeout=120,
                )
            except Exception as exc:
                return f"转 wav 失败：{exc}"
            if not wav.is_file() or wav.stat().st_size < 1024:
                return "转码后没有产物"
            rate_hz, frames = _read_wav_frames(wav)
            # 剪掉神经音色自带的头尾静音：保证 `at` 秒那一刻就是开口的第一个字
            frames = _trim_edge_silence(frames, rate_hz)
            clips.append((rate_hz, frames, sentence))

        # 2) 拼 PCM：句间留呼吸停顿（带一点不规则抖动，免得像节拍器），句尾留衰减尾巴
        out_rate = clips[0][0]
        silence_unit = b"\x00\x00"
        buffer = bytearray()
        for index, (rate_hz, frames, sentence) in enumerate(clips):
            buffer.extend(frames)
            if index < len(clips) - 1:
                # 0.42 ~ 0.56s：句子越短越像说完一个意思，气口略长一点；问句/感叹句收尾略停
                jitter = ((index * 37) % 13) / 100.0
                gap_sec = 0.42 + jitter
                if len(sentence) <= 8:
                    gap_sec += 0.1
                if sentence[-1] in "？！?!":
                    gap_sec += 0.06
                buffer.extend(silence_unit * int(rate_hz * gap_sec))
        # 结尾 0.38s 的余韵：让混响尾巴和淡出有地方落，不贴着最后一字掐断
        tail_sec = 0.38
        buffer.extend(silence_unit * int(out_rate * tail_sec))

        joined = tmp_dir / "joined.wav"
        import wave

        with wave.open(str(joined), "wb") as writer:
            writer.setnchannels(1)
            writer.setsampwidth(2)
            writer.setframerate(out_rate)
            writer.writeframes(bytes(buffer))

        # 3) 收尾润色：一点很轻的房间反射（短延迟、低衰减）给声音「空气感」，
        #    末尾淡出 0.26s，保证收尾是渐弱而不是硬切。
        total_sec = len(buffer) / 2 / out_rate
        fade_start = max(0.0, total_sec - 0.26)
        filters = (
            "highpass=f=65,"
            # 两级短反射：约 32ms / 70ms，衰减 -19dB / -24dB 左右，只让声音不那么「干」
            "aecho=0.9:0.9:32|70:0.11|0.06,"
            f"afade=t=in:st=0:d=0.015,"
            f"afade=t=out:st={fade_start:.3f}:d=0.26"
        )
        try:
            run_with_tree_kill(
                [
                    _ffmpeg_exe(),
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-i",
                    str(joined),
                    "-af",
                    filters,
                    "-ar",
                    "48000",
                    "-ac",
                    "1",
                    "-c:a",
                    "pcm_s16le",
                    "-y",
                    str(target),
                ],
                capture_output=True,
                timeout=120,
            )
        except Exception as exc:
            return f"收尾处理失败：{exc}"
    if target.is_file() and target.stat().st_size > 1024:
        return ""
    return "转码后没有产物"


def _media_dir() -> Path:
    """`frontend/dist/media`：SPA 兜底路由会从这里取文件，给浏览器预览用。"""
    repo = Path(__file__).resolve().parents[4]
    target = repo / "frontend" / "dist" / "media"
    target.mkdir(parents=True, exist_ok=True)
    return target


def _public_dir() -> Path:
    """`backend/media_runtime/template/public`：Remotion 渲染时由 `staticFile()` 取。

    走这条路是因为 `<Audio src="http://...">` 在渲染器里是跨域取音频，实测会被
    静默丢弃——渲染成功、时长正常，但 mp4 里一条 audio stream 都没有。放进
    public 后由 bundle 自己 serve，同源，才真的混得进去。
    """
    repo = Path(__file__).resolve().parents[4]
    target = repo / "backend" / "media_runtime" / "template" / "public"
    target.mkdir(parents=True, exist_ok=True)
    return target


def _wav_seconds(path: Path) -> float:
    try:
        import av

        with av.open(str(path)) as container:
            stream = container.streams.audio[0]
            if stream.duration is not None and stream.time_base is not None:
                return round(float(stream.duration * stream.time_base), 2)
            if container.duration is not None:
                return round(float(container.duration / av.time_base), 2)
    except Exception:
        pass
    return 0.0


@tool(
    "media.dub_video",
    "给已经渲染好的视频配上人声讲解：按每条旁白的起点把 wav 叠到音轨上，画面原样保留。"
    "混完会自动做一遍轻度润色（响度归一到 -16 LUFS、切低频、轻提清晰度、"
    "垫一层很轻的氛围和弦），不用另外调。"
    "clips 传 [{file, at}]，file 是 media.synthesize_voice 返回的 file，at 是这句从第几秒开始开口"
    "（用 Remotion 分镜里对应镜头的起始帧换算成秒，旁白开口会精确落在 at 上，别再往后留空拍）；"
    "混完要配乐时再调 media.add_bgm 按内容铺一条 BGM（会自动避让人声）。"
    "video 传文件名或 artifact_id，不传则取本会话最近一个视频。",
    risk="low",
)
def dub_video(
    ctx: ToolContext,
    clips: str,
    video: str = "",
    output_name: str = "",
) -> dict[str, Any]:
    """按起点把多条旁白混进视频音轨。

    ## 为什么不交给 Remotion 的 `<Audio>`

    Remotion 那条路试过三种写法（根级 `<Audio>`、`<Sequence>` 包 `<Audio>`、
    `staticFile` + 显式 `publicDir`）：小样能出 aac 音轨，但换成真实的 18 秒
    多场景合成时，渲染照常成功、时长照常、画面照常，ffprobe 里却一条 audio
    stream 都没有——排查成本远超收益。ffmpeg 的 `adelay` + `amix` 是纯命令行、
    结果确定，所以人声走这里。
    """
    from .media import _ffmpeg_exe, _resolve_upload, _save_artifact

    raw = (clips or "").strip()
    if not raw:
        return {"ok": False, "error": "clips 是空的，没有可混的旁白。", "_summary": "没有旁白可混"}
    try:
        parsed = json.loads(raw) if isinstance(raw, str) else raw
    except json.JSONDecodeError as exc:
        return {
            "ok": False,
            "error": f"clips 不是合法 JSON：{exc}。应形如 [{{\"file\":\"voice_x.wav\",\"at\":0.6}}]",
            "_summary": "clips 解析失败",
        }
    if not isinstance(parsed, list) or not parsed:
        return {"ok": False, "error": "clips 要是数组，且至少一条。", "_summary": "clips 格式不对"}

    upload = _resolve_upload(ctx, video, kinds={KIND_VIDEO})
    source = Path(upload.path)
    if not source.is_file():
        return {"ok": False, "error": f"找不到视频 {source.name}。", "_summary": "源视频不存在"}

    media_dir = _public_dir()
    entries: list[tuple[Path, int]] = []
    for item in parsed:
        if not isinstance(item, dict):
            continue
        name = str(item.get("file") or "").strip()
        if not name:
            continue
        candidate = media_dir / Path(name).name
        if not candidate.is_file():
            candidate = _media_dir() / Path(name).name
        if not candidate.is_file():
            return {
                "ok": False,
                "error": f"找不到旁白文件 {name}。先用 media.synthesize_voice 合成，再把返回的 file 填进来。",
                "_summary": f"缺少旁白 {name}",
            }
        delay_ms = max(0, int(round(float(item.get("at") or 0) * 1000)))
        entries.append((candidate, delay_ms))

    if not entries:
        return {"ok": False, "error": "没有一条能用的旁白。", "_summary": "没有可混的旁白"}

    target_name = (output_name or "").strip() or f"{source.stem}_配音.mp4"
    if not target_name.lower().endswith(".mp4"):
        target_name += ".mp4"
    target = ctx.storage.new_artifact_path(target_name)

    # 每条旁白先各自按起点延迟，再一次混起来。normalize=0 保住原音量——
    # 默认的 amix 会把每条除以输入数，三条一起就只剩三分之一，人声听着像耳语。
    #
    # 混完只做很轻的「润色」：神经音色频响本身均衡，再猛提 3k/8k 会把齿音和
    # 金属味顶出来，反而像机器播报。所以：
    # 65Hz 以下切掉 → 180Hz 加一点暖度 → 320Hz 轻挖 1.2dB（去闷）→
    # 3.2kHz 只提 1.2dB（咬字清楚不刺）→ 压缩比降到 1.8:1（留住说话起伏）→
    # -16 LUFS、LRA 放到 13（更接近真人录制，不压成一条直线）。
    chains = []
    labels = []
    for index, (_, delay_ms) in enumerate(entries, start=1):
        chains.append(f"[{index}:a]adelay={delay_ms}|{delay_ms}[v{index}]")
        labels.append(f"[v{index}]")
    voice = (
        ";".join(chains)
        + f";{''.join(labels)}amix=inputs={len(entries)}:duration=longest:normalize=0,"
        # 兜底的 SAPI 出的是 22050Hz 单声道，混完不重采样会得到一条很闷的音轨
        "aresample=48000,"
        "highpass=f=65,"
        "equalizer=f=180:width_type=o:width=1.0:g=0.8,"
        "equalizer=f=320:width_type=o:width=1.2:g=-1.2,"
        "equalizer=f=3200:width_type=o:width=1.6:g=1.2,"
        "acompressor=threshold=-18dB:ratio=1.8:attack=18:release=240:makeup=1,"
        "aformat=channel_layouts=stereo,"
        "loudnorm=I=-16:TP=-1.5:LRA=13[voice]"
    )

    # 垫一层极轻的和弦（A 小调 A2/E3/A3/C#4）：只有人声、前后纯静音的片子
    # 会显得干，垫到人声的百分之二就够，低通 800Hz 只留厚度不抢字；首尾淡入淡出，
    # 免得片头片尾被一刀切。
    span = _video_seconds(source) or 20.0
    pad_out = max(0.0, span - 1.6)
    pad = (
        f"sine=frequency=110:duration={span:.2f}[p0];"
        f"sine=frequency=164.81:duration={span:.2f}[p1];"
        f"sine=frequency=220:duration={span:.2f}[p2];"
        f"sine=frequency=277.18:duration={span:.2f}[p3];"
        "[p0][p1][p2][p3]amix=inputs=4:normalize=0,"
        "volume=0.018,"
        "lowpass=f=800,"
        "tremolo=f=0.16:d=0.30,"
        "aformat=channel_layouts=stereo,"
        "aecho=0.7:0.6:180|320:0.22|0.12,"
        f"afade=t=in:st=0:d=1.5,afade=t=out:st={pad_out:.2f}:d=1.6[pad]"
    )

    # 再垫一层几乎听不见的「房间底噪」（粉噪 -50dB 左右）：真录音里没有绝对数字静音，
    # 句子之间的停顿有空气感，听起来不像合成器里插播的人声。
    room = (
        f"anoisesrc=color=pink:sample_rate=48000:amplitude=0.003:duration={span:.2f},"
        "lowpass=f=900,"
        "aformat=channel_layouts=stereo,"
        "afade=t=in:st=0:d=0.8[room]"
    )

    fade_out_start = max(0.0, span - 1.4)
    graph = (
        voice
        + ";"
        + pad
        + ";"
        + room
        + ";[voice][pad][room]amix=inputs=3:normalize=0:duration=longest,"
        # echo 的尾巴会超出片长，截到画面长度，免得容器里音频比视频长
        + f"atrim=0:{span:.2f},"
        # 片尾整体淡出：声音渐弱收住，而不是在最后一帧被硬切。
        # 注意不要给整条混音加片头淡入：垫音和底噪各自已经淡入，整轨再淡 0.6s
        # 会把开口靠前的第一句旁白压掉半截，听起来就像人声起晚、音画不同步。
        + f"afade=t=out:st={fade_out_start:.2f}:d=1.4[aout]"
    )

    command = [_ffmpeg_exe(), "-y", "-i", str(source)]
    for wav_path, _ in entries:
        command += ["-i", str(wav_path)]
    command += [
        "-filter_complex",
        graph,
        "-map",
        "0:v",
        "-map",
        "[aout]",
        "-c:v",
        "copy",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        # loudnorm 内部会把采样率抬到 96k，不锁回来会得到一条 96kHz 的音轨
        "-ar",
        "48000",
        "-ac",
        "2",
        # 不要 -shortest：旁白比画面短的时候它会把整片截到旁白的长度
        # （18.4 秒的片子混完只剩 17.36 秒），片尾直接被切掉。
        str(target),
    ]

    done = run_with_tree_kill(command, capture_output=True, timeout=300)  # noqa: S603
    if not target.is_file() or target.stat().st_size < 4096:
        detail = (done.stderr or b"").decode("utf-8", "ignore")[-400:].strip()
        return {
            "ok": False,
            "error": f"混音失败。{detail or 'ffmpeg 没有产出文件。'}",
            "_summary": "混音失败",
        }

    artifact = _save_artifact(
        ctx,
        path=target,
        artifact_type=ArtifactType.VIDEO,
        filename=target_name,
        content_type="video/mp4",
        extra={"engine": "ffmpeg", "voiceover": True, "clips": len(entries)},
    )
    return {
        "ok": True,
        "artifact_id": artifact.id,
        "filename": artifact.filename,
        "seconds": _video_seconds(target),
        "clips": len(entries),
        "polished": True,
        "_summary": f"已把 {len(entries)} 段旁白混进《{target_name}》（轻度润色并归一响度）",
    }


def _video_seconds(path: Path) -> float:
    try:
        import av

        with av.open(str(path)) as container:
            if container.duration is not None:
                return round(float(container.duration / av.time_base), 2)
    except Exception:
        pass
    return 0.0


@tool(
    "media.synthesize_voice",
    "把一段文案合成为像真人说话的人声旁白，返回可以直接塞进 Remotion 的 "
    "`<Audio src>` 的 url。给视频配讲解、口播时先用它出旁白，再在合成里引用这个 url。"
    "默认走在线神经音色（自然，失败自动退回本机离线音色）；会按文案语言自动选音色："
    "中文稿用中文神经音色，英文稿自动切英文母语音色（别用中文音色念英文）。"
    "voice 可选 female（默认）/ female2 / male / male2；rate 是 -10～10 的语速档，0 为正常；"
    "pitch 是 -10～10 的音高微调档，0 为正常（旁白想更沉稳可给 -1～-3，别调大）。",
    risk="low",
)
def synthesize_voice(
    ctx: ToolContext,
    text: str,
    voice: str = "female",
    rate: int = 0,
    pitch: int = 0,
) -> dict[str, Any]:
    raw_body = (text or "").strip()
    body = clean_for_speech(raw_body)
    if not body:
        return {"ok": False, "error": "没有要给旁白的文案。", "_summary": "旁白文案是空的"}
    if len(body) > MAX_CHARS:
        return {
            "ok": False,
            "error": f"文案 {len(body)} 字，超过单次合成的 {MAX_CHARS} 字上限，请拆成几段分别合成。",
            "_summary": f"旁白文案超长（{len(body)} 字）",
        }

    key = (voice or "female").strip().lower()
    voice_name = VOICES.get(key, VOICES["female"])
    # SAPI 的 Rate 是 -10～10 的整数档，越界会直接抛异常，这里先夹住
    safe_rate = max(-10, min(10, int(rate)))
    safe_pitch = max(-10, min(10, int(pitch or 0)))

    stamp = time.strftime("%H%M%S")
    name = f"voice_{stamp}_{uuid.uuid4().hex[:6]}"
    target = _media_dir() / f"{name}.wav"
    public_copy = _public_dir() / f"{name}.wav"

    # 先用神经音色（自然，按语言选母语音色）；没网/没装才退回本机 SAPI
    engine = "sapi"
    lang, edge_name = pick_edge_voice(body, key)
    edge_error = _synthesize_edge(body, edge_name, safe_rate, target, pitch=safe_pitch)
    if not edge_error:
        engine = "edge-tts"
        voice_name = edge_name

    done = None
    if engine == "sapi":
        tmp = tempfile.mkdtemp(prefix="oa_voice_")
        tmp_dir = Path(tmp)
        txt_path = tmp_dir / "line.txt"
        ps1_path = tmp_dir / "speak.ps1"
        txt_path.write_text(body, encoding="utf-8")
        # PowerShell 5.1 读 .ps1 认 BOM，中文才不会变问号
        ps1_path.write_text(
            "Add-Type -AssemblyName System.Speech\n"
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer\n"
            f"$s.SelectVoice('{voice_name}')\n"
            f"$s.Rate = {safe_rate}\n"
            f"$s.SetOutputToWaveFile('{target}')\n"
            "$s.Speak([IO.File]::ReadAllText('" + str(txt_path) + "', [Text.Encoding]::UTF8))\n"
            "$s.Dispose()\n",
            encoding="utf-8-sig",
        )
        try:
            done = run_with_tree_kill(
                [
                    "powershell",
                    "-NoProfile",
                    "-NonInteractive",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(ps1_path),
                ],
                capture_output=True,
                timeout=180,
            )
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": "合成超时（180 秒），文案可能太长。", "_summary": "旁白合成超时"}
        except OSError as exc:
            return {"ok": False, "error": f"调不起本机语音引擎：{exc}", "_summary": "旁白合成失败"}

    if not target.is_file() or target.stat().st_size < 1024:
        detail = (
            ((done.stderr or b"") if done is not None else b"")
            .decode("utf-8", "ignore")[:300]
            .strip()
        )
        return {
            "ok": False,
            "error": (
                f"没有生成音频文件。{detail or edge_error or '可能是这个音色没装、且 edge-tts 也不可用。'}"
            ),
            "_summary": "旁白没有生成出来",
        }

    seconds = _wav_seconds(target)
    # 再放一份到渲染器的 public：`<Audio src={staticFile(...)}>` 同源取，才混得进去
    try:
        shutil.copyfile(target, public_copy)
    except OSError:
        pass
    try:
        if str(target) not in ctx.audio_outputs:
            ctx.audio_outputs.append(str(target))
    except Exception:
        pass

    engine_label = "在线神经音色" if engine == "edge-tts" else f"本机离线音色，{edge_error or '未启用在线音色'}"
    return {
        "ok": True,
        "url": f"http://127.0.0.1:8000/media/{target.name}",
        "file": target.name,
        "path": str(target),
        "seconds": seconds,
        "voice": voice_name,
        "language": lang,
        "engine": engine,
        "chars": len(body),
        "_summary": f"旁白已合成 {seconds or '?'} 秒（{voice_name}，{engine_label}）",
    }
