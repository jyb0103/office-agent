"""R126：让 media.render_video 原工具尽量不失败（预检降误杀 + 渲染瞬时崩溃自动重试）。"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from app.services import media_render, video_preflight

ROOT = Path(__file__).resolve().parents[3]


def _big_scene(name: str, extra_import: str = "", extra_body: str = "") -> dict[str, str]:
    """体量足够（>1000 字节）的 SceneStage 场景，模拟真实 Agent 自写分层场景。"""
    filler = "\n".join(
        f"      <div key={i} style={{{{ fontSize: 24, opacity: 0.8 }}}}>分层图形与数据说明 {i}</div>"
        for i in range(22)
    )
    return {
        "path": f"scene{name}.tsx",
        "content": (
            "import React from 'react';\n"
            "import { AbsoluteFill } from 'remotion';\n"
            f"import {{ SceneStage, Reveal {extra_import} }} from './motion-kit';\n"
            f"{extra_body}"
            f"export default function Scene{name}() {{\n"
            "  return (\n"
            "    <SceneStage theme={{ bg: '#000' }}>\n"
            f"      <div>{filler}</div>\n"
            "    </SceneStage>\n"
            "  );\n"
            "}\n"
        ),
    }


def _root(with_theme: bool = False) -> dict[str, str]:
    theme_line = (
        "import { makeMotionTheme } from './motion-kit';\n"
        "export const THEME = makeMotionTheme({ bg: '#000' });\n"
        if with_theme
        else ""
    )
    return {
        "path": "Root.tsx",
        "content": (
            "import React from 'react';\n"
            "import { Composition } from 'remotion';\n"
            "import { SceneTrack, sceneTrackDuration } from './motion-kit';\n"
            "import Scene1 from './scene1';\n"
            "import Scene2 from './scene2';\n"
            "import Scene3 from './scene3';\n"
            + theme_line
            + "const SCENES = [{ id: 'a', Component: Scene1, duration: 200 }, "
            "{ id: 'b', Component: Scene2, duration: 200 }, { id: 'c', Component: Scene3, duration: 200 }];\n"
            "const TOTAL = sceneTrackDuration(SCENES, 10);\n"
            "const Main = () => <SceneTrack scenes={SCENES} fade={10} />;\n"
            "export const RemotionRoot = () => <Composition id='Promo' component={Main} "
            "durationInFrames={TOTAL} fps={30} width={1920} height={1080} />;\n"
        ),
    }


def _project(scenes: list[dict[str, str]], with_theme: bool = False) -> list[dict[str, str]]:
    return [
        _root(with_theme=with_theme),
        {"path": "motion-kit.tsx", "content": "export const SceneStage = ({children}) => children;"},
        *scenes,
    ]


def test_r126_scenestage_selfbuilt_scenes_not_blocked_by_rich_component_gate() -> None:
    files = _project([_big_scene("1"), _big_scene("2"), _big_scene("3")])
    result = video_preflight.preflight_files(files)
    assert not any("只用了 motion-kit 基础壳" in e for e in result["errors"]), result["errors"]
    assert any("内置场景构图" in w for w in result["warnings"]), result["warnings"]


def test_r126_interpolate_schedule_prevents_false_delay_error() -> None:
    extra = (
        "      <div>{interpolate(frame, [90, 130], [0, 1], { extrapolateLeft: 'clamp' })}</div>\n"
        "      <Reveal delay={20}>早段</Reveal>\n"
    )
    scene = _big_scene("1")
    scene["content"] = scene["content"].replace(
        "export default function Scene1() {",
        "import { interpolate, useCurrentFrame } from 'remotion';\n"
        "export default function Scene1() {\n"
        "  const frame = useCurrentFrame();",
    ).replace("<SceneStage theme={{ bg: '#000' }}>", "<SceneStage theme={{ bg: '#000' }}>\n" + extra)
    # 去掉无意多出的内层 return 结构问题：这里只做预检文本扫描，不跑 TSX
    files = _project([scene, _big_scene("2"), _big_scene("3")])
    result = video_preflight.preflight_files(files)
    assert not any("揭示节拍全部挤在开头" in e for e in result["errors"]), result["errors"]


def test_r126_cycle_with_top_level_theme_use_is_blocked_early() -> None:
    risky = _big_scene(
        "1",
        extra_body="import { THEME } from './Root';\nconst ITEMS = THEME.items;\n",
    )
    files = _project([risky, _big_scene("2"), _big_scene("3")], with_theme=True)
    result = video_preflight.preflight_files(files)
    assert any("循环依赖" in e and "顶层读取" in e for e in result["errors"]), result["errors"]


def test_r126_cycle_without_top_level_use_only_warns() -> None:
    benign = _big_scene(
        "1",
        extra_body="import { THEME } from './Root';\n",
    )
    benign["content"] = benign["content"].replace(
        "<SceneStage theme={{ bg: '#000' }}>", "<SceneStage theme={THEME}>"
    )
    files = _project([benign, _big_scene("2"), _big_scene("3")], with_theme=True)
    result = video_preflight.preflight_files(files)
    assert not any("循环依赖" in e for e in result["errors"]), result["errors"]
    assert any("循环依赖" in w for w in result["warnings"]), result["warnings"]


def test_r126_cycle_single_line_arrow_theme_use_is_not_flagged_as_top_level() -> None:
    arrow_scene = {
        "path": "scene1.tsx",
        "content": (
            "import React from 'react';\n"
            "import { SceneStage } from './motion-kit';\n"
            "import { THEME } from './Root';\n"
            "export default () => <SceneStage theme={THEME}>单行箭头函数组件</SceneStage>;\n"
        ),
    }
    files = _project([arrow_scene, _big_scene("2"), _big_scene("3")], with_theme=True)
    result = video_preflight.preflight_files(files)
    assert not any("循环依赖" in e for e in result["errors"]), result["errors"]
    assert any("循环依赖" in w for w in result["warnings"]), result["warnings"]


def test_r126_render_composition_auto_retries_transient_failure(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(media_render, "_write_project", lambda *a, **k: None)
    monkeypatch.setattr(media_render, "_RENDER_AUTO_RETRIES", 2)
    monkeypatch.setattr(media_render, "_RETRY_DELAY_SEC", 0.0)
    calls = {"n": 0}

    def fake_run_node(payload, timeout_sec):
        calls["n"] += 1
        if calls["n"] == 1:
            raise media_render.RenderError(
                "FFmpeg quit with code 3752568763 while piping frame 78", transient=True
            )
        return {
            "ok": True,
            "composition_id": "Promo",
            "width": 1920,
            "height": 1080,
            "fps": 30,
            "duration_in_frames": 600,
            "elapsed_ms": 1000,
            "available": [],
        }

    monkeypatch.setattr(media_render, "_run_node", fake_run_node)
    result = media_render.render_composition(
        [{"path": "Root.tsx", "content": "x"}],
        output_path=tmp_path / "out.mp4",
        timeout_sec=60,
    )
    assert calls["n"] == 2
    assert result.attempts == 2
    assert result.composition_id == "Promo"


def test_r126_render_composition_does_not_retry_non_transient(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(media_render, "_write_project", lambda *a, **k: None)
    monkeypatch.setattr(media_render, "_RENDER_AUTO_RETRIES", 2)
    monkeypatch.setattr(media_render, "_RETRY_DELAY_SEC", 0.0)
    calls = {"n": 0}

    def fake_run_node(payload, timeout_sec):
        calls["n"] += 1
        raise media_render.RenderError("素材缺失：staticFile('x.png') 404", transient=False)

    monkeypatch.setattr(media_render, "_run_node", fake_run_node)
    with pytest.raises(media_render.RenderError):
        media_render.render_composition(
            [{"path": "Root.tsx", "content": "x"}],
            output_path=tmp_path / "out.mp4",
            timeout_sec=60,
        )
    assert calls["n"] == 1


def test_r126_run_node_no_stdout_epipe_marked_transient(monkeypatch) -> None:
    monkeypatch.setattr(media_render, "runtime_ready", lambda: (True, ""))
    monkeypatch.setattr(media_render, "node_executable", lambda: "node")

    def fake_run(*args, **kwargs):
        return subprocess.CompletedProcess(
            args=[], returncode=1, stdout="", stderr="Error: write EPIPE\nNode.js v22.23.2\n"
        )

    monkeypatch.setattr(media_render, "run_with_tree_kill", fake_run)
    with pytest.raises(media_render.RenderError) as excinfo:
        media_render._run_node({"project_dir": "x", "output": "y"}, 60)
    assert excinfo.value.transient is True


def test_r126_render_mjs_has_memory_and_crash_hardening() -> None:
    text = (ROOT / "backend" / "media_runtime" / "render.mjs").read_text(encoding="utf-8")
    assert "disallowParallelEncoding" in text
    assert "OA_VIDEO_RENDER_CONCURRENCY" in text
    assert "uncaughtException" in text
    assert "unhandledRejection" in text
    assert "transient: isTransient(error)" in text
    assert "Cannot access" in text


def test_r126_render_video_default_timeouts_are_generous() -> None:
    import inspect

    from app.tools.builtin import video

    params = inspect.signature(video.render_video).parameters
    assert params["timeout_sec"].default is None
    assert video._DEFAULT_RENDER_TIMEOUT_SEC >= 900
    assert video._DEFAULT_STILL_TIMEOUT_SEC >= 180
    assert video._DEFAULT_STILL_TIMEOUT_SEC <= video._STILL_MAX_TIMEOUT_SEC