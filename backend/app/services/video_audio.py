"""成片自动音轨兜底：任何 mp4 都不能无声。

R92（用户反馈：像素动画全程静音，观感很差）：
- 渲染完成后先用 ffmpeg 探测成片是否已有音频流；已有（TSX 里写了 `<Audio>`、
  模板自带配乐、已做配音）则原样保留；
- 没有音频流时，按题材/风格即时合成一段原创免版权氛围配乐（不依赖外部素材、
  不使用任何受版权保护的现成音乐），再无损封装进 mp4；
- 风格映射：pixel → 8-bit 芯片音乐；cyber → 合成器低音；children → 童趣铃音；
  cinematic/documentary → 电影感长音铺底；lecture/数学/知识讲解 → 课堂轻音乐；
  其余 → 温暖氛围配乐。
"""

from __future__ import annotations

import array
import math
import os
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any

_SR = 44100

_MOOD_LABELS = {
    "pixel": "8-bit 像素芯片配乐",
    "cyber": "赛博合成器配乐",
    "playful": "轻快童趣铃音",
    "cinematic": "电影感氛围配乐",
    "lecture": "知识讲解轻音乐",
    "ambient": "原创氛围配乐",
}

_MOOD_CONFIG: dict[str, dict[str, Any]] = {
    "pixel": {
        "bpm": 132, "wave": "square", "pad": 0.035, "bass": 0.10, "lead": 0.115,
        "arp_div": 2, "kick": True, "minor": False, "arp_octave": 1,
    },
    "cyber": {
        "bpm": 108, "wave": "saw", "pad": 0.065, "bass": 0.13, "lead": 0.07,
        "arp_div": 2, "kick": True, "minor": True, "arp_octave": 1,
    },
    "playful": {
        "bpm": 104, "wave": "sine", "pad": 0.05, "bass": 0.06, "lead": 0.095,
        "arp_div": 2, "kick": False, "minor": False, "arp_octave": 1,
    },
    "cinematic": {
        "bpm": 72, "wave": "sine", "pad": 0.11, "bass": 0.07, "lead": 0.025,
        "arp_div": 4, "kick": False, "minor": True, "arp_octave": 1,
    },
    "lecture": {
        "bpm": 76, "wave": "sine", "pad": 0.07, "bass": 0.055, "lead": 0.065,
        "arp_div": 2, "kick": False, "minor": False, "arp_octave": 1,
    },
    "ambient": {
        "bpm": 84, "wave": "sine", "pad": 0.08, "bass": 0.065, "lead": 0.055,
        "arp_div": 2, "kick": False, "minor": False, "arp_octave": 1,
    },
}

# 和弦进行（MIDI）：I–V–vi–IV 与关系小调版本
_PROG_MAJOR = ((60, 64, 67), (55, 59, 62), (57, 60, 64), (53, 57, 60))
_PROG_MINOR = ((57, 60, 64), (53, 57, 60), (60, 64, 67), (55, 59, 62))


def _ffmpeg_exe() -> str:
    try:
        import imageio_ffmpeg

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).is_file():
            return exe
    except Exception:  # noqa: BLE001
        pass
    found = shutil.which("ffmpeg")
    return found or "ffmpeg"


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


def infer_mood(style_hint: str = "", text_hint: str = "") -> str:
    blob = f"{style_hint} {text_hint}".lower()
    if any(k in blob for k in ("pixel", "8bit", "8-bit", "8 bit", "像素", "chiptune", "复古游戏", "红白机", "bit")):
        return "pixel"
    if any(k in blob for k in ("cyber", "赛博", "霓虹", "合成器", "科技", "未来")):
        return "cyber"
    if any(k in blob for k in ("child", "儿童", "绘本", "卡通", "动画", "童趣", "亲子")):
        return "playful"
    if any(k in blob for k in ("cinematic", "电影", "纪实", "documentary", "realistic", "写实", "实拍", "宣传片", "promo")):
        return "cinematic"
    if any(k in blob for k in ("lecture", "math", "calculus", "数学", "微积分", "函数", "物理", "电路", "讲解", "教程", "tutorial", "知识", "学术", "editorial")):
        return "lecture"
    return "ambient"


def _osc(wave_kind: str, phase: float) -> float:
    x = phase % 1.0
    if wave_kind == "square":
        return 0.62 if x < 0.5 else -0.62
    if wave_kind == "saw":
        return 2.0 * x - 1.0
    s = math.sin(2.0 * math.pi * x)
    # 柔和电钢琴/铺底音色：基频 + 一点二次谐波
    return 0.82 * s + 0.18 * math.sin(4.0 * math.pi * x)


def _midi_hz(note: int) -> float:
    return 440.0 * (2.0 ** ((note - 69) / 12.0))


def _add_tone(
    buf: list[float],
    start_sec: float,
    dur_sec: float,
    freq: float,
    amp: float,
    wave_kind: str,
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
        buf[s0 + i] += amp * env * _osc(wave_kind, phase)


def synthesize_bgm(duration_sec: float, mood: str = "ambient", out_path: str | Path | None = None) -> Path:
    """合成一段原创免版权配乐 WAV（立体声 44.1kHz）。"""
    cfg = _MOOD_CONFIG.get(mood) or _MOOD_CONFIG["ambient"]
    dur = max(2.5, float(duration_sec or 20.0))
    # 稍微多留 0.4 秒，封装时由 -shortest 对齐画面时长
    dur = min(300.0, dur + 0.4)
    n_samples = int(dur * _SR)
    buf: list[float] = [0.0] * n_samples
    beat = 60.0 / float(cfg["bpm"])
    chord_beats = 4.0
    chord_sec = beat * chord_beats
    prog = _PROG_MINOR if cfg["minor"] else _PROG_MAJOR
    wave_kind = str(cfg["wave"])

    # 1) 和弦铺底（长音，慢起慢落）
    idx = 0
    t = 0.0
    while t < dur:
        chord = prog[idx % len(prog)]
        seg = min(chord_sec, dur - t)
        for j, note in enumerate(chord):
            _add_tone(
                buf, t, seg, _midi_hz(note), float(cfg["pad"]) * (0.9 if j else 1.0),
                "sine", attack=min(0.35, seg * 0.25), release=min(0.45, seg * 0.3),
            )
        # 低音根音（低八度）
        _add_tone(buf, t, seg, _midi_hz(chord[0] - 12), float(cfg["bass"]), "sine", attack=0.04, release=0.18)
        t += chord_sec
        idx += 1

    # 2) 分解和弦/旋律（八分或十六分音符）
    div = max(1, int(cfg["arp_div"]))
    step_sec = beat / div
    step = 0
    t = 0.0
    while t < dur:
        chord = prog[(int(t / chord_sec)) % len(prog)]
        tones = list(chord) + [chord[0] + 12]
        note = tones[step % len(tones)] + (12 if cfg["arp_octave"] else 0)
        amp = float(cfg["lead"]) * (1.0 if step % 4 == 0 else 0.72)
        _add_tone(
            buf, t, step_sec * (1.6 if mood != "pixel" else 1.15), _midi_hz(note), amp,
            wave_kind, attack=0.006, release=min(0.12, step_sec * 0.5),
            amp_decay=9.0 if mood != "cinematic" else 4.0,
        )
        step += 1
        t += step_sec

    # 3) 节拍：轻微底鼓（仅像素/赛博），不做尖锐噪声
    if cfg["kick"]:
        t = 0.0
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
                    buf[s0 + i] += 0.16 * env * math.sin(phase)
            t += beat * 2.0  # 每两拍一记，避免吵

    # 4) 全局淡入淡出 + 归一化到 -2.2 dBFS 左右
    fade_in = int(0.45 * _SR)
    fade_out = int(0.9 * _SR)
    for i in range(min(fade_in, n_samples)):
        buf[i] *= i / max(1, fade_in)
    for i in range(min(fade_out, n_samples)):
        buf[n_samples - 1 - i] *= i / max(1, fade_out)
    peak = max(1e-6, max(abs(v) for v in buf))
    gain = min(2.2, 0.78 / peak)

    # 写立体声（右声道做 9ms 微延迟与 0.94 衰减，形成轻微空间感，不抖不晃）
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
        tmp = tempfile.NamedTemporaryFile(prefix=f"bgm_{mood}_", suffix=".wav", delete=False)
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
) -> dict[str, Any]:
    """确保成片有声音：已有音轨保留；没有就按风格合成配乐并封装。

    返回 `{has_audio, added, mood, label, ...}`，供工具返回值与摘要使用。
    """
    path = Path(video_path)
    if path.suffix.lower() != ".mp4":
        return {"has_audio": False, "added": False, "skipped": True, "reason": "not_mp4"}
    if has_audio_stream(path):
        return {"has_audio": True, "added": False, "mood": "", "label": "保留成片原声/配乐"}
    mood = infer_mood(style_hint, text_hint)
    bgm: Path | None = None
    try:
        bgm = synthesize_bgm(duration_sec or 20.0, mood)
        ok = mux_audio(path, bgm)
        if not ok:
            return {
                "has_audio": False,
                "added": False,
                "mood": mood,
                "label": "",
                "error": "配乐封装失败（ffmpeg 未成功写入音轨）",
            }
        verified = has_audio_stream(path)
        return {
            "has_audio": verified,
            "added": verified,
            "mood": mood,
            "label": _MOOD_LABELS.get(mood, "原创配乐"),
            "error": "" if verified else "封装后仍未检测到音轨",
        }
    except Exception as exc:  # noqa: BLE001
        return {"has_audio": False, "added": False, "mood": mood, "label": "", "error": f"{type(exc).__name__}: {exc}"}
    finally:
        if bgm is not None:
            try:
                bgm.unlink(missing_ok=True)
            except Exception:  # noqa: BLE001
                pass