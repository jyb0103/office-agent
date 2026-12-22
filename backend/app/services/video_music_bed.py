"""R119 原创配乐合成内核：自然、协和、可压在人声下的纯 NumPy 实现。

旧版逐采样纯 Python 合成在长片上既慢，又会出现两个听感问题：
1. 和弦进行里随机插入变化音，铺底容易发涩；
2. 主音直接叠原始锯齿/方波，再加底鼓，听感杂乱、抢人声。

这里只保留「调内三和弦 / 协和铺底 / 柔和拨弦 / 无鼓点旁白床」：
- 和弦按大小调音阶严格取音，不混入调外变化音；
- 波形只用少量低次谐波叠加，听感接近柔和 Pad / 拨弦，不用生硬方波；
- `bed=True`（旁白铺底）强制关闭底鼓、放慢拨弦密度、抬高 Pad；
- 用指数衰减脉冲响应做一次频谱混响，首尾淡入淡出，避免干瘪与硬切。
"""

from __future__ import annotations

import math
import wave
from pathlib import Path
from typing import Any

_SR = 48000
_MAJOR = (0, 2, 4, 5, 7, 9, 11)
_MINOR = (0, 2, 3, 5, 7, 8, 10)


def _midi_hz(note: float) -> float:
    return 440.0 * (2.0 ** ((note - 69.0) / 12.0))


def _rng(seed: int) -> Any:
    import numpy as np

    return np.random.default_rng(int(seed) & 0xFFFFFFFF)


def diatonic_progression(root: int, major: bool, seed: int, bars: int = 4) -> list[tuple[int, int, int]]:
    """生成严格调内的协和和弦进行（I 起拍，按功能邻接选级数）。"""
    scale = _MAJOR if major else _MINOR
    degree_pc = [root + step for step in scale]
    state = (int(seed) * 2654435761 + int(root) * 40503 + (1 if major else 7)) & 0xFFFFFFFF
    moves = {
        0: [3, 4, 5],
        2: [3, 5, 4],
        3: [4, 5, 0],
        4: [0, 5, 3],
        5: [3, 4, 0],
        6: [0, 3, 4],
    }
    steps = [0]
    for _ in range(max(1, bars) - 1):
        state = (state * 1664525 + 1013904223) & 0xFFFFFFFF
        options = moves.get(steps[-1], [3, 4, 5])
        choice = options[(state >> 16) % len(options)]
        if choice == steps[-1]:
            choice = options[(state >> 12) % len(options)]
        steps.append(choice)
    out: list[tuple[int, int, int]] = []
    base = int(root) - 12  # 铺底落在更温暖的音区
    for deg in steps:
        chord: list[int] = []
        for offset in (0, 2, 4):
            d = deg + offset
            note = base + degree_pc[d % 7] - degree_pc[0] + 12 * (d // 7)
            chord.append(note)
        out.append((chord[0], chord[1], chord[2]))
    return out


def _warm_tone(freq: float, n: int, sr: int, bright: float = 0.0, *, square: float = 0.0) -> Any:
    """少量低次谐波叠加：保留音色差异，但不会像原始锯齿/方波那样刺耳。"""
    import numpy as np

    t = np.arange(n, dtype=np.float64) / sr
    phase = 2.0 * math.pi * freq * t
    out = np.sin(phase)
    out += (0.16 + 0.16 * bright) * np.sin(2 * phase + 0.2)
    out += (0.05 + 0.09 * bright + 0.05 * square) * np.sin(3 * phase + 0.5)
    out += (0.025 + 0.05 * bright) * np.sin(4 * phase + 0.8)
    if bright > 0.35:
        out += 0.03 * np.sin(5 * phase + 1.1)
    return out


def _bell_tone(freq: float, n: int, sr: int, bright: float = 0.0) -> Any:
    import numpy as np

    t = np.arange(n, dtype=np.float64) / sr
    x = 2.0 * math.pi * freq * t
    return np.sin(x) + (0.30 + 0.10 * bright) * np.sin(2 * x + 0.25) + (0.14 + 0.10 * bright) * np.sin(3 * x + 0.55) + 0.06 * np.sin(4 * x + 0.85)


def _cos_env(n: int, attack: int, release_at: int, release: int) -> Any:
    import numpy as np

    env = np.ones(n, dtype=np.float64)
    a = max(1, min(n, attack))
    env[:a] = 0.5 - 0.5 * np.cos(np.linspace(0.0, math.pi, a))
    r0 = max(a, min(n, release_at))
    if r0 < n:
        env[r0:] = 0.5 + 0.5 * np.cos(np.linspace(0.0, math.pi, n - r0))
    return env


def _add_pad(
    left: Any, right: Any, sr: int, start: float, dur: float, notes: list[int],
    amp: float, bright: float, seed: int,
) -> None:
    import numpy as np

    attack, release = 1.1, 1.8
    total = dur + release
    s0 = max(0, int(round(start * sr)))
    n = min(int(round(total * sr)), len(left) - s0)
    if n <= 0:
        return
    env = _cos_env(n, int(attack * sr), int(dur * sr), int(release * sr))
    env *= 0.90 + 0.10 * np.sin(2 * np.pi * 0.13 * np.arange(n) / sr + seed * 0.31)
    for idx, note in enumerate(notes):
        f = _midi_hz(note)
        for detune, gain_l, gain_r in ((-0.0009, 0.78, 0.44), (0.0009, 0.44, 0.78)):
            tone = _warm_tone(f * (1.0 + detune), n, sr, bright * 0.55)
            a = amp * (1.0 if idx == 0 else 0.86) * env
            left[s0:s0 + n] += tone * a * gain_l
            right[s0:s0 + n] += tone * a * gain_r
    # 高八度泛音光晕，让手机外放也有亮度
    halo_f = _midi_hz(notes[-1] + 12)
    halo = _bell_tone(halo_f, n, sr, bright * 0.4) * env * amp * 0.16
    left[s0:s0 + n] += halo * 0.72
    right[s0:s0 + n] += halo * 0.72


def _add_bass(left: Any, right: Any, sr: int, start: float, dur: float, root_note: int, amp: float) -> None:
    import numpy as np

    s0 = max(0, int(round(start * sr)))
    n = min(int(round((dur + 0.8) * sr)), len(left) - s0)
    if n <= 0:
        return
    t = np.arange(n, dtype=np.float64) / sr
    env = _cos_env(n, int(0.28 * sr), int(dur * 0.82 * sr), int(0.8 * sr))
    f = _midi_hz(root_note - 12)
    tone = np.sin(2 * np.pi * f * t) + 0.12 * np.sin(4 * np.pi * f * t + 0.4)
    left[s0:s0 + n] += tone * env * amp
    right[s0:s0 + n] += tone * env * amp


def _add_pluck(left: Any, right: Any, sr: int, at: float, note: int, amp: float, pan: float, decay: float, bright: float) -> None:
    import numpy as np

    s0 = max(0, int(round(at * sr)))
    n = min(int(round(decay * 4.2 * sr)), len(left) - s0)
    if n <= 0:
        return
    t = np.arange(n, dtype=np.float64) / sr
    env = (1.0 - np.exp(-t / 0.012)) * np.exp(-t / max(0.1, decay))
    tone = _bell_tone(_midi_hz(note), n, sr, bright * 0.65) * env * amp
    left[s0:s0 + n] += tone * math.cos(pan * math.pi / 2)
    right[s0:s0 + n] += tone * math.sin(pan * math.pi / 2)


def _add_kick(left: Any, right: Any, sr: int, at: float, amp: float) -> None:
    import numpy as np

    s0 = max(0, int(round(at * sr)))
    n = min(int(0.16 * sr), len(left) - s0)
    if n <= 0:
        return
    t = np.arange(n, dtype=np.float64) / sr
    freq = 52.0 + 68.0 * np.exp(-t * 36.0)
    phase = 2.0 * np.pi * np.cumsum(freq) / sr
    body = np.sin(phase) * np.exp(-t * 22.0) * amp
    left[s0:s0 + n] += body
    right[s0:s0 + n] += body


def _reverb(left: Any, right: Any, sr: int, seed: int, wet: float = 0.28) -> tuple[Any, Any]:
    import numpy as np

    rng = _rng(seed + 977)
    ir_len = int(2.4 * sr)
    t = np.arange(ir_len, dtype=np.float64) / sr
    env = np.exp(-t / 0.68) * np.minimum(1.0, t / 0.022)
    smooth = np.hanning(65)
    smooth /= smooth.sum()

    def make_ir() -> Any:
        ir = np.convolve(rng.standard_normal(ir_len) * env, smooth, mode="same")
        return ir / (np.sqrt(np.sum(ir ** 2)) + 1e-9)

    def convolve(signal: Any, ir: Any) -> Any:
        nfft = 1 << int(math.ceil(math.log2(len(signal) + len(ir))))
        out = np.fft.irfft(np.fft.rfft(signal, nfft) * np.fft.rfft(ir, nfft), nfft)
        return out[:len(signal)]

    wl = convolve(left, make_ir())
    wr = convolve(right, make_ir())
    return left * 0.86 + wl * wet, right * 0.86 + wr * wet


def _master_eq(left: Any, right: Any, sr: int) -> tuple[Any, Any]:
    import numpy as np

    n = len(left)
    freqs = np.fft.rfftfreq(n, 1.0 / sr)
    hp = (freqs / 34.0) ** 2 / (1.0 + (freqs / 34.0) ** 2)
    lp = 1.0 / (1.0 + (freqs / 9800.0) ** 4)
    presence = 1.0 + 0.22 * np.exp(-((freqs - 2300.0) / 1600.0) ** 2)
    eq = hp * lp * presence
    return np.fft.irfft(np.fft.rfft(left) * eq, n), np.fft.irfft(np.fft.rfft(right) * eq, n)


def synthesize_music(
    duration_sec: float,
    genes: dict[str, Any],
    *,
    bed: bool = False,
    sr: int = _SR,
) -> tuple[Any, Any]:
    """返回 (left, right) 浮点立体声数组；时长精确到 duration_sec。"""
    import numpy as np

    dur = max(2.5, min(300.0, float(duration_sec or 20.0)))
    n_samples = int(round(dur * sr))
    left = np.zeros(n_samples, dtype=np.float64)
    right = np.zeros(n_samples, dtype=np.float64)

    bpm = max(48.0, min(188.0, float(genes.get("bpm") or 84.0)))
    if bed:
        bpm = max(68.0, min(96.0, bpm))
    beat = 60.0 / bpm
    chord_sec = beat * 4.0
    major = float(genes.get("major") if genes.get("major") is not None else 0.6) >= 0.55
    seed = int(genes.get("seed") or 0)
    root = int(genes.get("root") or 60)
    waves = genes.get("waves") or {}
    saw = float(waves.get("saw") or 0.0)
    square = float(waves.get("square") or 0.0)
    bright = max(0.0, min(1.0, 0.25 + saw * 0.7 + square * 0.45)) if not bed else min(0.55, 0.15 + saw * 0.4)

    pad_amp = float(genes.get("pad") or 0.06) * (1.55 if bed else 1.0) * 0.55
    bass_amp = float(genes.get("bass") or 0.06) * (0.60 if bed else 0.85)
    lead_amp = float(genes.get("lead") or 0.04) * (0.56 if bed else 0.78)
    decay = max(0.45, min(2.2, float(genes.get("decay") or 6.0) * 0.16))
    sparkle = float(genes.get("sparkle") or 0.0)

    prog = diatonic_progression(root, major, seed, bars=4)
    bar_steps = max(1, int(math.ceil(dur / chord_sec)))

    # 1) Pad + Bass：每个和弦严格取调内音，慢起慢落交叠
    for i in range(bar_steps):
        chord = prog[i % len(prog)]
        start = i * chord_sec
        seg = min(chord_sec, dur - start + 0.6)
        if seg <= 0:
            break
        _add_pad(left, right, sr, start, seg, list(chord) + [chord[0] + 12], pad_amp, bright, seed + i)
        _add_bass(left, right, sr, start, seg, chord[0], bass_amp)

    # 2) 柔和拨弦：旁白床每拍一音且音量克制，普通片按 arp_div 密度
    div = max(1, int(genes.get("arp_div") or 2))
    step_sec = beat if bed else max(beat * 0.5, beat * 2.0 / div)
    if bed:
        step_sec = beat
    rng = _rng(seed + 31)
    pool = [0, 1, 2, 3, 2, 1, 3, 0]
    pool = list(rng.permutation(pool))
    idx = 0
    at = 0.0
    pluck_count = 0
    while at < dur - 0.6:
        chord = prog[int(at / chord_sec) % len(prog)]
        tones = [chord[0] + 12, chord[1] + 12, chord[2] + 12, chord[0] + 24]
        if not (bed and pluck_count % 4 == 3):
            note = tones[pool[idx % len(pool)] % len(tones)]
            accent = 1.0 if pluck_count % 4 == 0 else 0.72
            _add_pluck(left, right, sr, at + 0.01, note, lead_amp * accent, 0.34 if pluck_count % 2 == 0 else 0.66, decay, bright)
        idx += 1
        pluck_count += 1
        at += step_sec

    # 3) 稀疏高音光点
    if sparkle > 0.05:
        for bar in range(0, bar_steps, 2):
            chord = prog[bar % len(prog)]
            _add_pluck(left, right, sr, bar * chord_sec + beat * 2.5, chord[2] + 24, lead_amp * 0.30, 0.5, 1.25, bright * 0.7)

    # 4) 鼓点：旁白床绝不加鼓；只有明确的强节奏才给很轻的低频脉冲
    kick = float(genes.get("kick") or 0.0)
    if not bed and kick >= 0.42:
        every = 1.0 if kick >= 0.78 else 2.0
        at = 0.0
        while at < dur:
            _add_kick(left, right, sr, at, 0.10 * kick)
            at += beat * every

    # 5) 混响、均衡、淡入淡出与峰值归一
    left, right = _reverb(left, right, sr, seed, wet=0.30)
    left, right = _master_eq(left, right, sr)

    fade_in = min(n_samples, int(1.6 * sr))
    fade_out = min(n_samples, int(3.0 * sr))
    env = np.ones(n_samples, dtype=np.float64)
    env[:fade_in] *= np.linspace(0.0, 1.0, fade_in) ** 1.5
    env[-fade_out:] *= np.linspace(1.0, 0.0, fade_out) ** 1.5
    left *= env
    right *= env

    rms = float(np.sqrt(np.mean((left ** 2 + right ** 2) / 2.0))) or 1e-9
    target_rms = 0.075 if bed else 0.092
    scale = target_rms / rms
    peak = max(1e-9, float(max(np.max(np.abs(left)), np.max(np.abs(right)))))
    if peak * scale > 0.62:
        scale = 0.62 / peak
    left *= scale
    right *= scale
    return left, right


def write_stereo_wav(path: str | Path, left: Any, right: Any, sr: int = _SR) -> Path:
    import numpy as np

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    frames = np.empty(len(left) * 2, dtype=np.int16)
    frames[0::2] = np.clip(left * 32767.0, -32767, 32767).astype(np.int16)
    frames[1::2] = np.clip(right * 32767.0, -32767, 32767).astype(np.int16)
    with wave.open(str(target), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(frames.tobytes())
    return target


def synthesize_music_file(
    duration_sec: float,
    genes: dict[str, Any],
    out_path: str | Path,
    *,
    bed: bool = False,
) -> Path:
    left, right = synthesize_music(duration_sec, genes, bed=bed)
    return write_stereo_wav(out_path, left, right)


__all__ = ["diatonic_progression", "synthesize_music", "synthesize_music_file", "write_stereo_wav"]