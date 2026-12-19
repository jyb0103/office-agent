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


def _synthesize_edge(body: str, voice_name: str, rate: int, target: Path) -> str:
    """用 edge-tts 合成到 `target`（48kHz 单声道 wav）。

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
    with tempfile.TemporaryDirectory() as tmp:
        mp3 = Path(tmp) / "line.mp3"
        try:
            done = run_with_tree_kill(
                [
                    sys.executable,
                    "-m",
                    "edge_tts",
                    "--voice",
                    voice_name,
                    f"--rate={pace}",
                    "--text",
                    body,
                    "--write-media",
                    str(mp3),
                ],
                capture_output=True,
                timeout=120,
            )
        except subprocess.TimeoutExpired:
            return "edge-tts 超时"
        except OSError as exc:
            return f"edge-tts 调不起来：{exc}"
        if not mp3.is_file() or mp3.stat().st_size < 1024:
            detail = (done.stderr or b"").decode("utf-8", "ignore")[:200].strip()
            return f"edge-tts 没有产出（可能没网）：{detail or '空文件'}"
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
    "混完会自动做一遍音效处理（响度归一到 -15 LUFS、切低频去浑浊、提清晰度、"
    "垫一层很轻的氛围和弦），不用另外调。"
    "clips 传 [{file, at}]，file 是 media.synthesize_voice 返回的 file，at 是这句从第几秒开始；"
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
    # 混完再走一道「提亮」：只拼不加处理出来的音轨是 -22 LUFS 单声道，
    # 手机外放听着闷、远、糊在底下。四步：
    # 85Hz 以下切掉（隆隆声）→ 380Hz 挖 2.5dB（浑浊的来源）→
    # 3kHz 提 3.5dB（清晰度）→ 8kHz 提 1.5dB（空气感），再归一到 -15 LUFS。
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
        "highpass=f=85,"
        "equalizer=f=380:width_type=o:width=1.2:g=-2.5,"
        "equalizer=f=3000:width_type=o:width=1.4:g=3.5,"
        "equalizer=f=8000:width_type=o:width=1.2:g=1.5,"
        "acompressor=threshold=-18dB:ratio=2.5:attack=8:release=180:makeup=1,"
        "aformat=channel_layouts=stereo,"
        "loudnorm=I=-15:TP=-1.5:LRA=9[voice]"
    )

    # 垫一层很轻的和弦（A 小调 A2/E3/A3/C#4）：只有人声、前后纯静音的片子
    # 会显得干，垫到人声的百分之几就够，低通 900Hz 只留厚度不抢字。
    span = _video_seconds(source) or 20.0
    pad = (
        f"sine=frequency=110:duration={span:.2f}[p0];"
        f"sine=frequency=164.81:duration={span:.2f}[p1];"
        f"sine=frequency=220:duration={span:.2f}[p2];"
        f"sine=frequency=277.18:duration={span:.2f}[p3];"
        "[p0][p1][p2][p3]amix=inputs=4:normalize=0,"
        "volume=0.05,"
        "lowpass=f=900,"
        "tremolo=f=0.16:d=0.35,"
        "aformat=channel_layouts=stereo,"
        "aecho=0.7:0.6:180|320:0.25|0.15[pad]"
    )

    graph = (
        voice
        + ";"
        + pad
        + ";[voice][pad]amix=inputs=2:normalize=0:duration=longest,"
        # echo 的尾巴会超出片长，截到画面长度，免得容器里音频比视频长
        + f"atrim=0:{span:.2f}[aout]"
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
        "_summary": f"已把 {len(entries)} 段旁白混进《{target_name}》（已提亮并归一响度）",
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
    "把一段中文文案合成为人声旁白，返回可以直接塞进 Remotion 的 "
    "`<Audio src>` 的 url。给视频配讲解、口播时先用它出旁白，再在合成里引用这个 url。"
    "默认走在线神经音色（自然，失败自动退回本机离线音色）；"
    "voice 可选 female（默认）/ female2 / male / male2；rate 是 -10～10 的语速档，0 为正常。",
    risk="low",
)
def synthesize_voice(
    ctx: ToolContext,
    text: str,
    voice: str = "female",
    rate: int = 0,
) -> dict[str, Any]:
    body = (text or "").strip()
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

    # R89：同一段文案 + 音色 + 语速生成唯一缓存文件，避免模型多轮/多镜重复
    # 合成同一句旁白（R88 控制科普视频曾 23 次重复 TTS 空转 550 秒）。
    fingerprint = hashlib.sha1(f"{key}|{safe_rate}|{body}".encode("utf-8")).hexdigest()[:16]
    name = f"voice_{fingerprint}"
    target = _media_dir() / f"{name}.wav"
    public_copy = _public_dir() / f"{name}.wav"
    if target.is_file() and target.stat().st_size >= 1024:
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
        return {
            "ok": True,
            "url": f"http://127.0.0.1:8000/media/{target.name}",
            "file": target.name,
            "path": str(target),
            "seconds": seconds,
            "voice": EDGE_VOICES.get(key) or voice_name,
            "engine": "edge-tts" if (key in EDGE_VOICES and str(target).endswith(".wav")) else "sapi",
            "chars": len(body),
            "cached": True,
            "_summary": f"旁白复用缓存 {seconds or '?'} 秒（{target.name}）",
        }

    # 先用神经音色（自然）；没网/没装才退回本机 SAPI（离线、机械，但一定有声音）
    engine = "sapi"
    edge_name = EDGE_VOICES.get(key)
    if edge_name and not _synthesize_edge(body, edge_name, safe_rate, target):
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
            "error": f"没有生成音频文件。{detail or '可能是这个音色没装、且 edge-tts 也不可用。'}",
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

    return {
        "ok": True,
        "url": f"http://127.0.0.1:8000/media/{target.name}",
        "file": target.name,
        "path": str(target),
        "seconds": seconds,
        "voice": voice_name,
        "engine": engine,
        "chars": len(body),
        "_summary": f"旁白已合成 {seconds or '?'} 秒（{voice_name}，{engine}）",
    }
