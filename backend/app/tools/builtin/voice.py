"""离线人声：`media.synthesize_voice`。

## 为什么需要它

2026-12-12 用户提了一句「这个视频虽然有字幕，但是没声音啊……我说的声音是那种附带
讲解的人声」。查下来后端全量 grep `tts|synthesiz|speech` 零命中——agent 只能把已有
的 `<Audio src>` 塞进 Remotion，自己造不出一句旁白，所以那支 15 秒片只有垫音。

本机（Windows）的 `System.Speech` 只是断网兜底：优先走 edge-tts 在线神经音色
（晓晓 / 云希等，自然、免费、不消耗模型额度），连接失败最多重试 3 次，仍失败
才退回 SAPI，并在返回值里带 warning 提示机械感风险。合成后统一做轻度人声润色
与响度归一，并按「文案 + 音色 + 语速 + 音高 + 管线版本」缓存，避免复用旧版机械音。

## 产物落到哪儿

写到 `frontend/dist/media/`，靠 SPA 的兜底路由以 `/media/<name>.wav` 提供——
Remotion 渲染时会去 `http://127.0.0.1:8000/media/xxx.wav` 取，和之前手搓的
`bgm.wav` 走同一条路。不建 artifact：它是渲染的中间素材，不该出现在产物卡里。

注意 `vite build` 会清空 dist，所以这些 wav 只保证当次可用；真要长期留，得在
`frontend/public/media/` 里也放一份（那是构建时复制过去的）。
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import hashlib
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

# 缓存版本：文案预处理 / 音色参数 / 润色链路变化时递增，避免复用旧版机械音。
VOICE_PIPELINE_VERSION = "2026-12-21.smooth1"

# edge-tts 的神经音色比 SAPI 自然得多——用户 2026-12-12 的原话是「声音很粗糙，
# 很机械，不柔和」，那是拼接式 SAPI 的天花板，靠调 rate 补不回来。
# 它走微软在线语音、免费、不消耗模型额度；没网或没装时自动退回 SAPI，
# 保证断网也有声音，只是音质降一档。
EDGE_VOICES = {
    "female": "zh-CN-XiaoxiaoNeural",
    "female2": "zh-CN-XiaoyiNeural",
    "male": "zh-CN-YunxiNeural",
    "male2": "zh-CN-YunyangNeural",
}

EDGE_VOICE_HINTS = {
    "female": "晓晓，自然偏暖，默认首选",
    "female2": "晓伊，年轻活泼",
    "male": "云希，自然口语，男声首选",
    "male2": "云扬，新闻播报腔，宣传片正式旁白可选",
}

_SENTENCE_END = "。！？!?…"
_SPEECH_REPLACEMENTS = (
    ("——", "，"),
    ("—", "，"),
    ("；", "。"),
    ("：", "，"),
    ("→", "，"),
    ("&", "和"),
    ("|", "，"),
    ("···", "，"),
    ("…", "，"),
    ("·", "，"),
)


def _prepare_speech_text(text: str) -> str:
    """把书面排版整理成更适合朗读的文本，减少平铺直叙的机器感。

    只做安全的标点与空白整理：去掉 Markdown 装饰，把分号/冒号/破折号/间隔号
    换成短停顿，按行切句并补句号；不修改原文事实，也不擅自删字。
    """
    raw = str(text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not raw:
        return ""
    # Markdown 链接只留可读文字；粗体/标题/行内代码符号不读出来
    raw = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", raw)
    raw = re.sub(r"[*_`#]+", "", raw)
    # 先临时保护网址，再把中文语境里的斜杠读成顿号（AI/Web → AI、Web）
    urls: list[str] = []

    def _stash_url(match: re.Match[str]) -> str:
        urls.append(match.group(0))
        return f"\x00{len(urls) - 1}\x00"

    raw = re.sub(r"(?:https?://|www\.)[^\s，。；！？、]+", _stash_url, raw)
    raw = re.sub(r"\s*/\s*", "、", raw)
    for i, url in enumerate(urls):
        raw = raw.replace(f"\x00{i}\x00", url)
    for old, new in _SPEECH_REPLACEMENTS:
        raw = raw.replace(old, new)
    raw = re.sub(r"\s*([，。！？、])\s*", r"\1", raw)
    raw = re.sub(r"[ \t\u3000]+", " ", raw)
    lines: list[str] = []
    for line in raw.split("\n"):
        line = line.strip(" ，,、;；")
        if not line:
            continue
        if line[-1] not in _SENTENCE_END:
            line += "。"
        lines.append(line)
    return "\n".join(lines)


def _voice_fingerprint(key: str, voice_name: str, rate: int, pitch: int, body: str) -> str:
    seed = f"{VOICE_PIPELINE_VERSION}|{key}|{voice_name}|{rate}|{pitch}|{body}"
    return hashlib.sha1(seed.encode("utf-8")).hexdigest()[:16]


def _voice_meta_path(target: Path) -> Path:
    return target.with_suffix(".json")


def _write_voice_meta(target: Path, meta: dict[str, Any]) -> None:
    try:
        _voice_meta_path(target).write_text(
            json.dumps(meta, ensure_ascii=False), encoding="utf-8"
        )
    except Exception:
        pass


def _read_voice_meta(target: Path) -> dict[str, Any]:
    try:
        data = json.loads(_voice_meta_path(target).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _delivered_voice_engine(path: Path) -> str:
    """查旁白文件实际使用的引擎；public 副本没有 sidecar 时回查 media 原文件。"""
    meta = _read_voice_meta(path)
    if not meta:
        original = _media_dir() / path.name
        if original != path and original.is_file():
            meta = _read_voice_meta(original)
    return str(meta.get("engine") or "").strip().lower()


def _allow_mechanical_voice() -> bool:
    """显式环境变量放行时才允许把离线 SAPI 机械音混进成片（默认拒绝）。"""
    return os.environ.get("OA_ALLOW_SAPI_DELIVERY", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def _synthesize_edge(
    body: str,
    voice_name: str,
    rate: int,
    target: Path,
    pitch: int = 0,
) -> str:
    """用 edge-tts 合成到 `target`（48kHz 单声道 wav，已做轻度人声润色）。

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
    pace = f"{max(-50, min(50, int(rate) * 5)):+d}%"
    pitch_text = f"{max(-20, min(20, int(pitch))):+d}Hz"
    with tempfile.TemporaryDirectory() as tmp:
        mp3 = Path(tmp) / "line.mp3"
        last_error = ""
        # edge-tts 走微软在线 websocket，偶发连接中断或限流；单次失败就退回
        # 本机 SAPI 会让人声突然变机械。这里最多连试 4 次（间隔 1.2s / 2.5s / 5s），
        # 仍失败才交给调用方降级，并在 warning / summary 里醒目标注可重试。
        for attempt, wait_sec in enumerate((0.0, 1.2, 2.5, 5.0), start=1):
            if wait_sec:
                time.sleep(wait_sec)
            try:
                mp3.unlink(missing_ok=True)
            except OSError:
                pass
            try:
                done = run_with_tree_kill(
                    [
                        sys.executable,
                        "-m",
                        "edge_tts",
                        "--voice",
                        voice_name,
                        f"--rate={pace}",
                        f"--pitch={pitch_text}",
                        "--no-progress",
                        "--text",
                        body,
                        "--write-media",
                        str(mp3),
                    ],
                    capture_output=True,
                    timeout=120,
                )
            except subprocess.TimeoutExpired:
                last_error = f"edge-tts 第 {attempt} 次超时"
                continue
            except OSError as exc:
                last_error = f"edge-tts 调不起来：{exc}"
                break
            if mp3.is_file() and mp3.stat().st_size >= 1024:
                last_error = ""
                break
            detail = (done.stderr or b"").decode("utf-8", "ignore")[-240:].strip()
            # 去掉 edge-tts 报错里的连接 URL（带 TrustedClientToken），只留可读原因
            detail = re.sub(r"loud/edge/v1\?[^\s）)]*", "loud/edge/v1", detail)
            detail = re.sub(r"(?:wss?|https?)://[^\s）)]+", "[url]", detail)
            last_error = f"edge-tts 没有产出（可能没网或限流）：{detail or '空文件'}"
        if last_error:
            return last_error
        if not mp3.is_file() or mp3.stat().st_size < 1024:
            return last_error or "edge-tts 没有产出音频"
        try:
            # 轻度润色：切掉低频浑浊、收一点齿音、补一点清晰度与胸腔厚度，
            # 轻压缩 + 限幅 + 响度归一。不做变调/回声，避免二次机械感。
            polish = (
                "highpass=f=65,"
                "equalizer=f=240:width_type=o:width=1.2:g=-1.4,"
                "equalizer=f=2400:width_type=o:width=1.2:g=0.8,"
                "equalizer=f=3000:width_type=o:width=1.3:g=1.1,"
                "equalizer=f=6500:width_type=o:width=1.2:g=-1.2,"
                "acompressor=threshold=-20dB:ratio=2.0:attack=15:release=200:makeup=1,"
                "loudnorm=I=-17:TP=-2:LRA=8,"
                "alimiter=limit=0.891:level=false,"
                "aresample=48000"
            )
            run_with_tree_kill(
                [
                    _ffmpeg_exe(),
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-i",
                    str(mp3),
                    "-af",
                    polish,
                    "-ar",
                    "48000",
                    "-ac",
                    "1",
                    "-y",
                    str(target),
                ],
                capture_output=True,
                timeout=120,
            )
        except Exception as exc:  # noqa: BLE001
            return f"转 wav 失败：{exc}"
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
    "混音会自动做柔和的人声处理（响度 -16 LUFS、轻压缩、去低频浑浊、收齿音、补清晰度），"
    "并默认垫一层按文案情绪即时合成的极轻原创氛围配乐；配乐比人声低约 14 LU，不会抢字。"
    "clips 传 [{file, at}]，file 是 media.synthesize_voice 返回的 file，at 是这句从第几秒开始；"
    "music 可写情绪提示（如「极简 舒缓 科技」「温暖 钢琴」），传 \"none\" 则输出纯旁白不垫配乐；"
    "video 传文件名或 artifact_id，不传则取本会话最近一个视频。",
    risk="low",
)
def dub_video(
    ctx: ToolContext,
    clips: str,
    video: str = "",
    output_name: str = "",
    music: str = "",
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
    mechanical: list[str] = []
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
        if _delivered_voice_engine(candidate) == "sapi":
            mechanical.append(Path(name).name)
        delay_ms = max(0, int(round(float(item.get("at") or 0) * 1000)))
        entries.append((candidate, delay_ms))

    if mechanical and not _allow_mechanical_voice():
        return {
            "ok": False,
            "code": "mechanical_voice_rejected",
            "retryable": True,
            "clips": mechanical,
            "error": (
                f"有 {len(mechanical)} 条旁白仍是离线机械音色（sapi：{'、'.join(mechanical[:4])}），"
                "不要用它混音交付——成片人机感会非常重。"
                "请用完全相同的文案 / voice / rate 重新调用 media.synthesize_voice 拿到 "
                "edge-tts 神经音色，再把新的 file 填进 clips 重新混音；"
                "若连续重试仍拿不到神经音色，就如实告诉用户当前环境拿不到自然语音，不要降级交成品。"
            ),
            "_summary": "拒绝把离线机械音色（sapi）混进成片，请重新合成神经音色",
        }

    if not entries:
        return {"ok": False, "error": "没有一条能用的旁白。", "_summary": "没有可混的旁白"}

    target_name = (output_name or "").strip() or f"{source.stem}_配音.mp4"
    if not target_name.lower().endswith(".mp4"):
        target_name += ".mp4"
    target = ctx.storage.new_artifact_path(target_name)

    # 每条旁白先各自按起点延迟，再一次混起来。normalize=0 保住原音量——
    # 默认的 amix 会把每条除以输入数，三条一起就只剩三分之一，人声听着像耳语。
    #
    # 人声走柔和润色，而不是往 3kHz 硬提 3.5dB 的广播腔：
    # 75Hz 以下切掉 → 240Hz 挖 1.5dB 去浑浊 → 2.4k/3.2k 轻提清晰度 →
    # 6.5kHz 收 1.2dB 齿音 → 轻压缩 + stereo + 归一到 -16 LUFS。
    chains = []
    labels = []
    for index, (_, delay_ms) in enumerate(entries, start=1):
        chains.append(f"[{index}:a]adelay={delay_ms}|{delay_ms}[v{index}]")
        labels.append(f"[v{index}]")
    voice = (
        ";".join(chains)
        + f";{''.join(labels)}amix=inputs={len(entries)}:duration=longest:normalize=0,"
        # SAPI 出的是 22050Hz 单声道，混完不重采样会得到一条很闷的音轨
        "aresample=48000,"
        "highpass=f=75,"
        "equalizer=f=240:width_type=o:width=1.2:g=-1.5,"
        "equalizer=f=2400:width_type=o:width=1.2:g=0.8,"
        "equalizer=f=3200:width_type=o:width=1.3:g=1.4,"
        "equalizer=f=6500:width_type=o:width=1.2:g=-1.2,"
        "acompressor=threshold=-19dB:ratio=2.2:attack=12:release=200:makeup=1,"
        "aformat=channel_layouts=stereo,"
        "loudnorm=I=-16:TP=-1.5:LRA=8[voice]"
    )

    # 配乐改成按情绪即时合成，不再写死一组 A 小调和弦：不同题材用不同调式/速度/
    # 密度，且始终压在人声下面。用户明确要纯旁白时传 music="none"。
    span = _video_seconds(source) or 20.0
    music_hint = (music or "").strip()
    mute_music = music_hint.lower() in {"none", "off", "无", "关闭", "纯旁白", "不要配乐", "静音"}
    bgm_path: Path | None = None
    bgm_tmp: str | None = None
    music_info: dict[str, Any] = {"enabled": False, "mode": "纯旁白" if mute_music else "未启用"}
    if not mute_music:
        try:
            from ...services.video_audio import resolve_music_genes, synthesize_bgm

            hint = music_hint or "极简 舒缓 旁白 平稳铺陈"
            genes = resolve_music_genes(hint, bed=True)
            bgm_tmp = tempfile.mkdtemp(prefix="oa_dub_")
            bgm_path = Path(bgm_tmp) / "bed.wav"
            synthesize_bgm(span, genes=genes, out_path=bgm_path, bed=True)
            if not bgm_path.is_file() or bgm_path.stat().st_size < 1024:
                bgm_path = None
            music_info = {
                "enabled": bgm_path is not None,
                "mode": "无鼓点柔和氛围铺底（协和铺底+稀疏拨弦，压在人声下）",
                "hint": hint,
                "bpm": genes.get("bpm"),
                "major": genes.get("major"),
                "seed": genes.get("seed"),
            }
        except Exception as exc:  # noqa: BLE001
            bgm_path = None
            music_info = {"enabled": False, "mode": "纯旁白（配乐合成失败已回退）", "error": str(exc)[:120]}

    command = [_ffmpeg_exe(), "-y", "-i", str(source)]
    for wav_path, _ in entries:
        command += ["-i", str(wav_path)]
    if bgm_path is not None:
        bed_index = len(entries) + 1
        command += ["-i", str(bgm_path)]
        fade_out_at = max(0.0, span - 2.8)
        bed = (
            f"[{bed_index}:a]aresample=48000,"
            f"atrim=0:{span:.2f},"
            "highpass=f=35,lowpass=f=9000,"
            "loudnorm=I=-30:TP=-6:LRA=7,"
            "afade=t=in:st=0:d=1.6,"
            f"afade=t=out:st={fade_out_at:.2f}:d=2.6[bed]"
        )
        graph = (
            voice
            + ";"
            + bed
            + ";[voice][bed]amix=inputs=2:normalize=0:duration=longest,"
            + "alimiter=limit=0.891:level=false,"
            + f"aresample=48000,atrim=0:{span:.2f}[aout]"
        )
    else:
        graph = voice + ";" + f"[voice]aresample=48000,atrim=0:{span:.2f},alimiter=limit=0.891:level=false[aout]"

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

    try:
        done = run_with_tree_kill(command, capture_output=True, timeout=300)  # noqa: S603
    finally:
        if bgm_tmp:
            shutil.rmtree(bgm_tmp, ignore_errors=True)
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
        extra={
            "engine": "ffmpeg",
            "voiceover": True,
            "clips": len(entries),
            "music": music_info,
            "voice_polish": VOICE_PIPELINE_VERSION,
        },
    )
    music_note = "，已垫极轻原创氛围铺底" if music_info.get("enabled") else "，纯旁白无配乐"
    return {
        "ok": True,
        "artifact_id": artifact.id,
        "filename": artifact.filename,
        "seconds": _video_seconds(target),
        "clips": len(entries),
        "polished": True,
        "music": music_info,
        "_summary": f"已把 {len(entries)} 段旁白混进《{target_name}》（人声已润色并归一响度{music_note}）",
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
    "把一段中文文案合成为人声旁白，返回可直接放进 Remotion `<Audio src>` 的 url 与真实时长 seconds。"
    "默认走在线神经音色并做轻度人声润色（切低频浑浊、轻压缩、响度归一，不靠变调/回声硬修）；"
    "失败才退回离线音色，并在 warning 里明确提示机械感风险。"
    "voice：female=晓晓（自然偏暖，默认）/ female2=晓伊（年轻）/ male=云希（自然口语）/ "
    "male2=云扬（新闻播报腔）；讲解、宣传片旁白优先 female 或 male，rate 取 -2～0，不要用 +6 以上赶时长；"
    "pitch 为 -12～12 的微调档（默认 0，0 最自然）；文案自动整理标点与停顿，建议按场景拆成 5～9 句口语短句分别合成。",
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
    body = _prepare_speech_text(raw_body)
    if not body:
        return {"ok": False, "error": "没有要给旁白的文案。", "_summary": "旁白文案是空的"}
    if len(body) > MAX_CHARS:
        return {
            "ok": False,
            "error": f"文案 {len(body)} 字，超过单次合成的 {MAX_CHARS} 字上限，请拆成几段分别合成。",
            "_summary": f"旁白文案超长（{len(body)} 字）",
        }

    raw_voice = (voice or "female").strip()
    key = raw_voice.lower()
    voice_name = VOICES.get(key, VOICES["female"])
    # SAPI 的 Rate 是 -10～10 的整数档，越界会直接抛异常，这里先夹住
    safe_rate = max(-10, min(10, int(rate)))
    safe_pitch = max(-12, min(12, int(pitch)))
    # 允许直接传 edge 神经音色名（如 zh-CN-XiaoxiaoNeural），未知别名仍回退默认
    edge_name = EDGE_VOICES.get(key) or (
        raw_voice if key.startswith("zh-cn-") and key.endswith("neural") else ""
    )

    # 同一段文案 + 音色 + 语速 + 音高 + 润色版本生成唯一缓存文件，避免重复合成；
    # 版本号保证旧版未经润色的缓存不会被继续复用。
    fingerprint = _voice_fingerprint(key, edge_name or voice_name, safe_rate, safe_pitch, body)
    name = f"voice_{fingerprint}"
    target = _media_dir() / f"{name}.wav"
    public_copy = _public_dir() / f"{name}.wav"
    if target.is_file() and target.stat().st_size >= 1024:
        meta = _read_voice_meta(target)
        cached_engine = str(meta.get("engine") or ("edge-tts" if edge_name else "sapi"))
        # 离线 SAPI 降级结果不长期缓存：下次网络恢复时要重新尝试神经音色，
        # 不能因为一次断网就让同一句文案永远复用机械音。
        if cached_engine != "sapi":
            try:
                shutil.copyfile(target, public_copy)
            except OSError:
                pass
            try:
                if str(target) not in ctx.audio_outputs:
                    ctx.audio_outputs.append(str(target))
            except Exception:
                pass
            seconds = _wav_seconds(target)
            resolved_voice = str(meta.get("voice") or edge_name or voice_name)
            return {
                "ok": True,
                "url": f"http://127.0.0.1:8000/media/{target.name}",
                "file": target.name,
                "path": str(target),
                "seconds": seconds,
                "voice": resolved_voice,
                "engine": cached_engine,
                "chars": len(body),
                "polished": cached_engine == "edge-tts",
                "cached": True,
                "_summary": f"旁白复用缓存 {seconds or '?'} 秒（{resolved_voice}，{cached_engine}）",
            }

    # 先用神经音色（自然）；没网/没装才退回本机 SAPI（离线、机械，但一定有声音）
    engine = "sapi"
    edge_error = ""
    if edge_name:
        edge_error = _synthesize_edge(body, edge_name, safe_rate, target, pitch=safe_pitch)
        if not edge_error:
            engine = "edge-tts"
            voice_name = edge_name
    else:
        edge_error = f"未知神经音色 {key}"

    done = None
    if engine == "sapi":
        try:
            target.unlink(missing_ok=True)
        except OSError:
            pass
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
            "error": f"没有生成音频文件。{detail or edge_error or '可能是这个音色没装、且 edge-tts 也不可用。'}",
            "_summary": "旁白没有生成出来",
        }

    seconds = _wav_seconds(target)
    _write_voice_meta(
        target,
        {
            "engine": engine,
            "voice": voice_name,
            "rate": safe_rate,
            "pitch": safe_pitch,
            "pipeline": VOICE_PIPELINE_VERSION,
            "chars": len(body),
        },
    )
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

    out: dict[str, Any] = {
        "ok": True,
        "url": f"http://127.0.0.1:8000/media/{target.name}",
        "file": target.name,
        "path": str(target),
        "seconds": seconds,
        "voice": voice_name,
        "engine": engine,
        "rate": safe_rate,
        "pitch": safe_pitch,
        "chars": len(body),
        "polished": engine == "edge-tts",
        "_summary": f"旁白已合成 {seconds or '?'} 秒（{voice_name}，{engine}{'，已润色' if engine == 'edge-tts' else ''}）",
    }
    if engine == "sapi":
        reason = re.sub(r"(?:wss?|https?)://[^\s）)]+", "[url]", str(edge_error or "edge-tts 不可用"))
        reason = re.sub(r"loud/edge/v1\?[^\s）)]*", "loud/edge/v1", reason)
        out["retryable"] = True
        out["warning"] = (
            "神经音色连续 4 次失败，已退回离线机械音色（机械感明显）；"
            "不要用它调用 media.dub_video 混音（会被拒绝），"
            f"请立即用完全相同的文案、voice、rate 再调一次 media.synthesize_voice 拿自然音色。原因：{reason[:160]}"
        )
        out["_summary"] = (
            f"⚠ 旁白已退回离线机械音色 {seconds or '?'} 秒（{voice_name}，sapi，机械感明显，建议重试同一句）"
        )
    return out
