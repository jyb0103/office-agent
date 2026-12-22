"""R119 回归：对照 R115 长片标准补齐主视觉/逐条叙事组件、旁白铺底配乐与长片预检。"""

from __future__ import annotations

from pathlib import Path

from app.services import video_preflight, video_project as vp
from app.services.video_audio import resolve_music_genes, synthesize_bgm
from app.services.video_music_bed import diatonic_progression, synthesize_music

KIT_DIR = Path(vp.__file__).resolve().parents[1] / "templates" / "video" / "motion-kit"


def test_r119_kit_adds_hero_lockup_and_chapter_primitives() -> None:
    hero = (KIT_DIR / "hero.tsx").read_text(encoding="utf-8")
    assert "export const HeroLockup" in hero and "export const Watermark" in hero
    primitives = (KIT_DIR / "primitives.tsx").read_text(encoding="utf-8")
    assert "export const ChapterHeader" in primitives
    assert "marker?: 'icon' | 'number' | 'none'" in primitives
    visuals = (KIT_DIR / "visuals.tsx").read_text(encoding="utf-8")
    for symbol in ("export const FloatingTags", "tiltY?: number", "headerRight?: string", "footerLeft?: string"):
        assert symbol in visuals, f"visuals 缺少 R119 能力：{symbol}"
    for symbol in ("allActiveAt?: number", "bulletSchedule?: number[]", "watermark?: boolean", "children?: React.ReactNode"):
        assert symbol in visuals, f"visuals 缺少逐条叙事/叠数能力：{symbol}"
    assert "export * from './hero'" in (KIT_DIR / "index.tsx").read_text(encoding="utf-8")
    assert "export * from './timeline'" in (KIT_DIR / "index.tsx").read_text(encoding="utf-8")
    assert "MOTION_KIT_VERSION = 'r120.0'" in (KIT_DIR / "theme.ts").read_text(encoding="utf-8")


def test_floating_tags_avoid_scaled_pill_raster_stall() -> None:
    """实渲踩坑：非整数 scale + 圆角胶囊 + 圆角阴影会让软件光栅单帧卡死 >120s。"""
    visuals = (KIT_DIR / "visuals.tsx").read_text(encoding="utf-8")
    start = visuals.index("export const FloatingTags")
    end = visuals.index("ShowcaseColumns", start)
    section = visuals[start:end]
    assert "scale(" not in section, "FloatingTags 外层的入场缩放会触发 Chromium 光栅卡死，应只用 translateY + opacity"
    assert "translateY(" in section


def test_diatonic_progression_stays_strictly_in_scale() -> None:
    for major in (True, False):
        scale = (0, 2, 4, 5, 7, 9, 11) if major else (0, 2, 3, 5, 7, 8, 10)
        for seed in (1, 7, 42, 2026):
            prog = diatonic_progression(60, major, seed, bars=4)
            assert len(prog) == 4
            assert prog[0][0] == 48  # 从主和弦起拍（root - 1 octave）
            for chord in prog:
                for note in chord:
                    assert (note - 48) % 12 in scale, f"出现调外音：{chord}"


def test_narration_bed_genes_and_synthesis_are_calm_and_safe() -> None:
    genes = resolve_music_genes("极简 舒缓 科技", bed=True)
    assert genes["kick"] == 0.0
    assert 68.0 <= genes["bpm"] <= 96.0
    assert genes["lead"] <= 0.038 and genes["pad"] >= 0.07
    assert genes["label"].startswith("旁白铺底")
    assert genes["waves"]["saw"] <= 0.1 and genes["waves"]["square"] <= 0.1

    left, right = synthesize_music(4.0, genes, bed=True)
    assert len(left) == len(right) == 4 * 48000
    peak = max(abs(float(left.max())), abs(float(left.min())), abs(float(right.max())), abs(float(right.min())))
    assert 0.02 < peak <= 0.63, f"旁白床峰值越界：{peak}"
    rms = float(((left ** 2 + right ** 2) / 2).mean()) ** 0.5
    assert 0.03 < rms < 0.13, f"旁白床响度异常：{rms}"
    assert float(abs(left[0])) < 0.005 and float(abs(left[-1])) < 0.005, "首尾应淡入淡出到接近静音"


def test_dub_video_uses_bed_mode() -> None:
    voice_src = Path(vp.__file__).resolve().parents[1] / "tools" / "builtin" / "voice.py"
    text = voice_src.read_text(encoding="utf-8")
    assert "resolve_music_genes(hint, bed=True)" in text
    assert "synthesize_bgm(span, genes=genes, out_path=bgm_path, bed=True)" in text
    assert "无鼓点柔和氛围铺底" in text


def test_preflight_warns_for_short_scene_count_and_image_carousel() -> None:
    root = {
        "path": "Root.tsx",
        "content": "export const RemotionRoot = () => null; export const C = <Composition id='a' component={A} durationInFrames={600} />;",
    }
    kit = {"path": "motion-kit.tsx", "content": "export * from './motion-kit/index';"}
    scene = {"path": "Scene.tsx", "content": "export const Scene = () => null;"}
    result = video_preflight.preflight_files([root, kit, scene])
    assert any("业务源码不足 3 个场景文件" in item for item in result["warnings"]), result["warnings"]

    imgs = {"path": "Slides.tsx", "content": "".join(f"<Img src='a{i}.jpg'/>" for i in range(5))}
    carousel = video_preflight.preflight_files([root, imgs])
    assert any("图片轮播" in item for item in carousel["warnings"]), carousel["warnings"]

    kit_scene = {"path": "Scene.tsx", "content": "import { Reveal } from './motion-kit'; export const Scene = () => <Reveal>x</Reveal>;"}
    ok = video_preflight.preflight_files([root, kit, kit_scene, {"path": "Scene2.tsx", "content": "export const B = () => null;"}, {"path": "Scene3.tsx", "content": "export const D = () => null;"}])
    assert not any("图片轮播" in item or "业务源码不足" in item for item in ok["warnings"]), ok["warnings"]


def test_prompts_and_skill_registry_describe_r119_longform_hero_and_bed() -> None:
    app_dir = Path(vp.__file__).resolve().parents[1]
    skill = (app_dir / "skills" / "remotion-guide" / "SKILL.md").read_text(encoding="utf-8")
    catalog = (app_dir / "skills_catalog" / "remotion-guide" / "SKILL.md").read_text(encoding="utf-8")
    for text in (skill, catalog):
        for symbol in ("HeroLockup", "ChapterHeader", "FloatingTags", "allActiveAt", "bulletSchedule", "tiltY", "R119"):
            assert symbol in text, f"remotion-guide 缺少 R119 说明：{symbol}"
    audio = (app_dir / "skills" / "remotion-audio" / "SKILL.md").read_text(encoding="utf-8")
    audio_catalog = (app_dir / "skills_catalog" / "remotion-audio" / "SKILL.md").read_text(encoding="utf-8")
    assert "R119" in audio and "bed=True" in audio and audio == audio_catalog
    system_prompt = (app_dir / "prompts" / "system.md").read_text(encoding="utf-8")
    assert "HeroLockup" in system_prompt
    pack = (app_dir / "prompts" / "packs" / "video-production.md").read_text(encoding="utf-8")
    assert "HeroLockup" in pack and "无鼓点协和原创氛围" in pack
    assert len(pack) < 3600, f"video-production pack 超过 3600 字符：{len(pack)}"