"""R120 回归：真实 Agent 首跑暴露的质量门禁与稳定性修复。"""

from __future__ import annotations

from pathlib import Path

from app.services import video_preflight, video_project as vp
from app.tools.builtin.video import _auto_kit_wanted

APP_DIR = Path(vp.__file__).resolve().parents[1]
KIT_DIR = APP_DIR / "templates" / "video" / "motion-kit"


def _root_long(extra: str = "", duration: int = 600) -> dict[str, str]:
    return {
        "path": "Root.tsx",
        "content": (
            "import React from 'react';\n"
            "import { Composition, Sequence } from 'remotion';\n"
            f"{extra}\n"
            "export const RemotionRoot = () => (\n"
            f"  <Composition id='Promo' component={{Main}} durationInFrames={{{duration}}} fps={{30}} width={{1920}} height={{1080}} />\n"
            ");\n"
        ),
    }


def _scene(name: str, body: str, delay_line: str = "delay={120}") -> dict[str, str]:
    return {
        "path": f"{name}.tsx",
        "content": (
            "import React from 'react';\n"
            "import { AbsoluteFill } from 'remotion';\n"
            f"import {{ {body} }} from './motion-kit';\n"
            f"export const {name} = () => <AbsoluteFill>{delay_line}</AbsoluteFill>;\n"
        ),
    }


def _plain_scene(name: str, delay: int = 120) -> dict[str, str]:
    return {
        "path": f"{name}.tsx",
        "content": (
            "import React from 'react';\n"
            "import { AbsoluteFill } from 'remotion';\n"
            f"export const {name} = () => <AbsoluteFill><span>delay={{{delay}}}</span></AbsoluteFill>;\n"
        ),
    }


def _scenetrack_root(duration: int = 600) -> dict[str, str]:
    return {
        "path": "Root.tsx",
        "content": (
            "import React from 'react';\n"
            "import { AbsoluteFill, Composition } from 'remotion';\n"
            "import { SceneTrack, sceneTrackDuration, ProgressBar } from './motion-kit';\n"
            "const SCENES = [{ id: 'a', Component: () => null, duration: 200 }, { id: 'b', Component: () => null, duration: 200 }, { id: 'c', Component: () => null, duration: 200 }];\n"
            "const TOTAL = sceneTrackDuration(SCENES, 10);\n"
            "const Main = () => <AbsoluteFill><SceneTrack scenes={SCENES} fade={10} /></AbsoluteFill>;\n"
            f"export const RemotionRoot = () => (<><Main /><Composition id='Promo' component={{Main}} durationInFrames={{{duration}}} fps={{30}} width={{1920}} height={{1080}} /></>);\n"
        ),
    }


def test_scenetrack_timeline_module_exists_exported_and_overlaps_without_scale() -> None:
    timeline = (KIT_DIR / "timeline.tsx").read_text(encoding="utf-8")
    assert "export const SceneTrack" in timeline
    assert "export const sceneTrackDuration" in timeline
    assert "from={from}" in timeline and "durationInFrames={duration}" in timeline
    # 重叠帧：前一场尾部淡出与后一场头部淡入同时叠加（总时长减掉 overlap*(n-1)）
    assert "durations.reduce((sum, d) => sum + d, 0) - safeOverlap * (list.length - 1)" in timeline
    assert "scale(" not in timeline
    index_text = (KIT_DIR / "index.tsx").read_text(encoding="utf-8")
    assert "export * from './timeline'" in index_text
    assert "MOTION_KIT_VERSION = 'r120.0'" in (KIT_DIR / "theme.ts").read_text(encoding="utf-8")


def test_preflight_r120_blocks_long_project_without_builtin_motion_kit() -> None:
    files = [
        _root_long(),
        _plain_scene("SceneA"),
        _plain_scene("SceneB"),
        _plain_scene("SceneC"),
    ]
    result = video_preflight.preflight_files(files)
    assert any("没有复用内置 motion-kit" in e for e in result["errors"]), result["errors"]

    # 16 秒以下的短片不触发长片门禁
    short = [
        _root_long(duration=240),
        _plain_scene("SceneA", 12),
        _plain_scene("SceneB", 12),
        _plain_scene("SceneC", 12),
    ]
    assert not any("motion-kit" in e for e in video_preflight.preflight_files(short)["errors"])


KIT_FILE = {"path": "motion-kit.tsx", "content": "export const ok = true;"}


def test_preflight_r120_blocks_kit_shell_only_and_accepts_rich_kit_scenes() -> None:
    shell_only = [
        _root_long(),
        KIT_FILE,
        _scene("SceneA", "Reveal"),
        _scene("SceneB", "Reveal"),
        _scene("SceneC", "Reveal"),
    ]
    shell_result = video_preflight.preflight_files(shell_only)
    assert any("只用了 motion-kit 基础壳" in e for e in shell_result["errors"]), shell_result["errors"]

    rich = [
        _root_long(),
        KIT_FILE,
        _scene("SceneA", "HeroLockup, Reveal"),
        _scene("SceneB", "CodeWindow, FloatingTags, Reveal"),
        _scene("SceneC", "ShowcaseColumns, EndCTA, Reveal"),
    ]
    rich_result = video_preflight.preflight_files(rich)
    assert not rich_result["errors"], rich_result["errors"]


def test_preflight_r120_computed_duration_scenetrack_cannot_bypass_gates() -> None:
    """真实 s3 暴露：durationInFrames={TOTAL} 由 sceneTrackDuration 计算时旧正则跳过整套门禁。"""
    computed_root = {
        "path": "Root.tsx",
        "content": (
            "import React from 'react';\n"
            "import { AbsoluteFill, Composition } from 'remotion';\n"
            "import { SceneTrack, sceneTrackDuration } from './motion-kit';\n"
            "const SCENES = [{ Component: A, duration: 200 }, { Component: B, duration: 200 }, { Component: C, duration: 200 }];\n"
            "const TOTAL = Math.round(sceneTrackDuration(SCENES, 10));\n"
            "const Main = () => <AbsoluteFill><SceneTrack scenes={SCENES} fade={10} /></AbsoluteFill>;\n"
            "export const RemotionRoot = () => <Composition id='Promo' component={Main} durationInFrames={TOTAL} fps={30} width={1920} height={1080} />;\n"
        ),
    }
    shell_only = [
        computed_root,
        KIT_FILE,
        _scene("SceneA", "Reveal"),
        _scene("SceneB", "Reveal"),
        _scene("SceneC", "Reveal"),
    ]
    result = video_preflight.preflight_files(shell_only)
    assert any("只用了 motion-kit 基础壳" in e for e in result["errors"]), result["errors"]

    rich = [
        computed_root,
        KIT_FILE,
        _scene("SceneA", "HeroLockup, CodeWindow", "delay={150}"),
        _scene("SceneB", "ShowcaseColumns, StepFlow", "delay={210}"),
        _scene("SceneC", "StatBoard, EndCTA", "delay={120}"),
    ]
    rich_result = video_preflight.preflight_files(rich)
    assert not rich_result["errors"], rich_result["errors"]


def test_preflight_r120_blocks_touching_sequences_and_early_delays_but_allows_scenetrack() -> None:
    rich = "import { HeroLockup, CodeWindow } from './motion-kit';\n"
    rooted = _root_long(extra=rich)
    rooted["content"] = rooted["content"].replace(
        "export const RemotionRoot = () => (",
        "const Main = () => (<><Sequence from={0} durationInFrames={200}><A /></Sequence>"
        "<Sequence from={200} durationInFrames={200}><B /></Sequence>"
        "<Sequence from={400} durationInFrames={200}><C /></Sequence></>);\n"
        "export const RemotionRoot = () => (",
    )
    touch = [
        rooted,
        KIT_FILE,
        _scene("SceneA", "HeroLockup", "delay={120}"),
        _scene("SceneB", "CodeWindow", "delay={120}"),
        _scene("SceneC", "StepFlow"),
    ]
    touch_result = video_preflight.preflight_files(touch)
    assert any("首尾不重叠" in e for e in touch_result["errors"]), touch_result["errors"]
    assert not any("节拍全部挤在开头" in e for e in touch_result["errors"]), touch_result["errors"]

    early = [
        _scenetrack_root(),
        KIT_FILE,
        _scene("SceneA", "HeroLockup", "delay={20}"),
        _scene("SceneB", "CodeWindow", "delay={48}"),
        _scene("SceneC", "ShowcaseColumns", "delay={60}"),
    ]
    early_result = video_preflight.preflight_files(early)
    assert not any("首尾不重叠" in e for e in early_result["errors"]), early_result["errors"]
    assert any("节拍全部挤在开头" in e for e in early_result["errors"]), early_result["errors"]

    paced = [
        _scenetrack_root(),
        KIT_FILE,
        _scene("SceneA", "HeroLockup", "delay={150}"),
        _scene("SceneB", "CodeWindow", "delay={210}"),
        _scene("SceneC", "ShowcaseColumns", "delay={120}"),
    ]
    paced_result = video_preflight.preflight_files(paced)
    assert not paced_result["errors"], paced_result["errors"]


def test_auto_kit_only_for_long_multi_file_projects() -> None:
    long_files = [
        {"path": "Root.tsx", "content": "<Composition durationInFrames={1800} />"},
        {"path": "scene_a.tsx", "content": "x"},
        {"path": "scene_b.tsx", "content": "y"},
    ]
    assert _auto_kit_wanted(long_files) is True
    assert _auto_kit_wanted([long_files[0], long_files[1]]) is False
    assert _auto_kit_wanted([{"path": "Root.tsx", "content": "<Composition durationInFrames={240} />"}, *long_files[1:]]) is False
    assert _auto_kit_wanted([{"path": "Root.tsx", "content": "const TOTAL = sceneTrackDuration(SCENES);"}, *long_files[1:]]) is True


def test_voice_r120_retries_more_and_flags_sapi_as_retryable() -> None:
    voice_src = (APP_DIR / "tools" / "builtin" / "voice.py").read_text(encoding="utf-8")
    assert "enumerate((0.0, 1.2, 2.5, 5.0), start=1)" in voice_src
    assert 'out["retryable"] = True' in voice_src
    assert "离线机械音色" in voice_src and "建议重试同一句" in voice_src
    assert 'loud/edge/v1\\?[^\\s）)]*' in voice_src


def test_prompts_and_skills_document_r120_gates() -> None:
    skill = (APP_DIR / "skills" / "remotion-guide" / "SKILL.md").read_text(encoding="utf-8")
    catalog = (APP_DIR / "skills_catalog" / "remotion-guide" / "SKILL.md").read_text(encoding="utf-8")
    audio = (APP_DIR / "skills" / "remotion-audio" / "SKILL.md").read_text(encoding="utf-8")
    audio_catalog = (APP_DIR / "skills_catalog" / "remotion-audio" / "SKILL.md").read_text(encoding="utf-8")
    assert skill == catalog and audio == audio_catalog
    for text in (skill,):
        for token in ("SceneTrack", "sceneTrackDuration", "SceneStage", "retryable", "首次建项同时出静帧", "不要自写简化 kit"):
            assert token in text, f"remotion-guide 缺少 R120 说明：{token}"
    assert "retryable" in audio
    system_prompt = (APP_DIR / "prompts" / "system.md").read_text(encoding="utf-8")
    for token in ("SceneTrack", "sceneTrackDuration", "retryable", "报名已开启", "2.3.23"):
        assert token in system_prompt, f"system.md 缺少 R120 说明：{token}"
    pack = (APP_DIR / "prompts" / "packs" / "video-production.md").read_text(encoding="utf-8")
    for token in ("SceneTrack", "retryable", "当前日期", "报名已开启"):
        assert token in pack, f"video-production 缺少 R120 说明：{token}"
    assert len(pack) < 3600, f"video-production pack 超过 3600 字符：{len(pack)}"


def test_preflight_r122_blocks_main_composition_entering_after_two_seconds() -> None:
    late = {
        "path": "SceneA.tsx",
        "content": (
            "import { FeatureGrid } from './motion-kit';\n"
            "export default () => <FeatureGrid delay={92} items={[]} />;\n"
        ),
    }
    early = {
        "path": "SceneA.tsx",
        "content": (
            "import { FeatureGrid } from './motion-kit';\n"
            "export default () => <FeatureGrid delay={30} items={[]} />;\n"
        ),
    }
    kit = {"path": "motion-kit.tsx", "content": "export const ok = true;"}
    late_result = video_preflight.preflight_files([_root_long(), kit, late])
    assert any("主构图 <FeatureGrid>" in e and "92" in e for e in late_result["errors"]), late_result["errors"]
    early_result = video_preflight.preflight_files([_root_long(), kit, early])
    assert not any("主构图" in e for e in early_result["errors"]), early_result["errors"]


def test_chapter_header_right_array_renders_one_line_per_item() -> None:
    primitives = (KIT_DIR / "primitives.tsx").read_text(encoding="utf-8")
    assert "right?: React.ReactNode | React.ReactNode[]" in primitives
    assert "Array.isArray(right)" in primitives and "right.map((line, i)" in primitives