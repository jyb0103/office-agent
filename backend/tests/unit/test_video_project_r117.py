"""R117 回归：视频项目句柄、内置 motion-kit 与渲染前预检。"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from app.services import video_project as vp
from app.tools.builtin.video import list_project_compositions, render_video


def _root(import_kit: bool = False, import_scene: str = "./scene_a", extra: str = "") -> str:
    kit_import = "import { Backdrop, ProgressBar, makeMotionTheme } from './motion-kit';\n" if import_kit else ""
    kit_use = "const T = makeMotionTheme({ bg: '#101820' });\nconst Overlay = () => (<><Backdrop theme={T} /><ProgressBar theme={T} /></>);\n" if import_kit else ""
    overlay_jsx = "<Overlay />" if import_kit else ""
    return f"""
import React from 'react';
import {{ Composition }} from 'remotion';
import {{ SceneA }} from '{import_scene}';
{kit_import}{kit_use}{extra}
export const RemotionRoot: React.FC = () => (
  <Composition id="Promo" component={{SceneA}} durationInFrames={{48}} fps={{24}} width={{1280}} height={{720}} />
);
export default () => <>{overlay_jsx}</>;
""".strip()


def _scene_plain() -> str:
    return """
import React from 'react';
import { AbsoluteFill } from 'remotion';
export const SceneA: React.FC = () => <AbsoluteFill>第一幕</AbsoluteFill>;
""".strip()


def _scene_a() -> str:
    return """
import React from 'react';
import { AbsoluteFill } from 'remotion';
import { Reveal, Headline, makeMotionTheme } from './motion-kit';
const T = makeMotionTheme({ accent: '#56D6C9' });
export const SceneA: React.FC = () => (
  <AbsoluteFill>
    <Reveal><Headline theme={T} title={['第一幕']} /></Reveal>
  </AbsoluteFill>
);
""".strip()


class _FakeRepo:
    def __init__(self) -> None:
        self.items: list[Any] = []

    def add(self, artifact: Any) -> None:
        self.items.append(artifact)


class _Ctx:
    def __init__(self, tmp_path: Path, thread_id: str = "th_1") -> None:
        from app.core.config import Settings
        from app.infra.storage import LocalFileStorage

        settings = Settings(
            database_url=f"sqlite:///{tmp_path / 'db.sqlite'}",
            artifact_dir=str(tmp_path / "artifacts"),
            upload_dir=str(tmp_path / "uploads"),
        )
        settings.ensure_dirs()
        self.thread_id = thread_id
        self.run_id = "run_1"
        self.trace_id = "tr_1"
        self.settings = settings
        self.storage = LocalFileStorage(settings)
        self.artifacts = _FakeRepo()
        self.artifact_ids: set[str] = set()
        self.uploads: list[Any] = []

    def register_artifact(self, artifact: Any) -> None:
        self.artifact_ids.add(artifact.id)


# ---------------------------------------------------------------------------
# 纯函数：项目名、合并、kit 注入
# ---------------------------------------------------------------------------


def test_project_name_is_sanitized_and_reserved_names_prefixed() -> None:
    assert vp.normalize_project_name("传智杯 宣传片/v2") == "传智杯-宣传片-v2"
    assert vp.normalize_project_name("../../evil") == "evil"
    assert vp.normalize_project_name("CON") == "video-CON"
    assert len(vp.normalize_project_name("长" * 80)) == 40
    assert vp.normalize_project_name("   ") == ""


def test_merge_project_files_merges_or_replaces() -> None:
    existing = [
        {"path": "Root.tsx", "content": "root-old"},
        {"path": "scene_a.tsx", "content": "a-old"},
    ]
    updates = [
        {"path": "scene_a.tsx", "content": "a-new"},
        {"path": "scene_b.tsx", "content": "b"},
    ]
    merged = vp.merge_project_files(existing, updates, "merge")
    assert [item["path"] for item in merged] == ["Root.tsx", "scene_a.tsx", "scene_b.tsx"]
    assert merged[1]["content"] == "a-new"
    replaced = vp.merge_project_files(existing, updates, "replace")
    assert [item["path"] for item in replaced] == ["scene_a.tsx", "scene_b.tsx"]


def test_apply_builtin_kit_injects_next_to_root_and_respects_custom_kit() -> None:
    files = [{"path": "src/Root.tsx", "content": "x"}]
    injected, rel = vp.apply_builtin_kit(files, True)
    assert rel == "src/motion-kit.tsx"
    assert injected[0]["path"] == "src/motion-kit.tsx"
    assert "export * from './motion-kit/index'" in injected[0]["content"]
    by_path = {item["path"]: item for item in injected}
    assert "src/motion-kit/index.tsx" in by_path
    assert "src/motion-kit/backdrop.tsx" in by_path
    assert "export const Backdrop" in by_path["src/motion-kit/backdrop.tsx"]["content"]
    assert injected[-1]["path"] == "src/Root.tsx"

    custom = [{"path": "motion-kit.tsx", "content": "export const Mine = 1;"}]
    unchanged, rel2 = vp.apply_builtin_kit(custom, True)
    assert rel2 == ""
    assert unchanged == custom

    custom_dir = [{"path": "src/motion-kit/index.tsx", "content": "export const Mine = 1;"}]
    unchanged_dir, rel3 = vp.apply_builtin_kit(custom_dir, True)
    assert rel3 == ""
    assert unchanged_dir == custom_dir


def test_project_save_load_list_and_size_limit(tmp_path: Path) -> None:
    ctx = _Ctx(tmp_path)
    files = [{"path": "Root.tsx", "content": _root()}, {"path": "scene_a.tsx", "content": _scene_a()}]
    assert vp.save_project(ctx, "第一部", files) == "第一部"
    loaded = vp.load_project(ctx, "第一部")
    assert loaded is not None and [f["path"] for f in loaded] == ["Root.tsx", "scene_a.tsx"]
    assert vp.list_project_names(ctx) == ["第一部"]

    other = _Ctx(tmp_path, thread_id="th_2")
    assert vp.load_project(other, "第一部") is None
    assert vp.list_project_names(other) == []

    with pytest.raises(ValueError):
        vp.save_project(ctx, "超大", [{"path": "Root.tsx", "content": "x" * (vp.MAX_PROJECT_BYTES + 10)}])


# ---------------------------------------------------------------------------
# 渲染前预检
# ---------------------------------------------------------------------------


def test_preflight_catches_hard_errors() -> None:
    no_root = vp.preflight_files([{"path": "Card.tsx", "content": "export const Card = () => null;"}])
    assert any("Root.tsx" in item for item in no_root["errors"])

    no_export = vp.preflight_files([{"path": "Root.tsx", "content": "export const X = 1;"}])
    assert any("RemotionRoot" in item for item in no_export["errors"])

    malformed = vp.preflight_files([
        {"path": "Root.tsx", "content": "export const RemotionRoot = () => null;"},
        {"path": "scene.tsx", "content": "import { X } from 'framer-motion'; export const Y = <Composition />;"},
    ])
    joined = " | ".join(malformed["errors"])
    assert "framer-motion" in joined
    assert "本地模块 './missing'" in " | ".join(
        vp.preflight_files([
            {"path": "Root.tsx", "content": "export const RemotionRoot = () => null; import { A } from './missing'; export const Z = <Composition />;"},
        ])["errors"]
    )
    static_missing = vp.preflight_files([
        {"path": "Root.tsx", "content": "export const RemotionRoot = () => null; const x = staticFile('assets/a.png'); export const Z = <Composition />;"},
    ])
    assert any("staticFile" in item for item in static_missing["errors"])
    static_ok = vp.preflight_files(
        [{"path": "Root.tsx", "content": "export const RemotionRoot = () => null; const x = staticFile('assets/a.png'); export const Z = <Composition />;"}],
        assets=[{"path": "assets/a.png", "source": "x"}],
    )
    assert static_ok["errors"] == []


def test_preflight_warns_spring_and_long_single_file() -> None:
    long_root = (
        "import { spring } from 'remotion';\n"
        "export const RemotionRoot = () => null;\n"
        "const x = spring({ frame: 1, fps: 24 });\n"
        "export const Z = <Composition durationInFrames={600} />;\n"
    )
    result = vp.preflight_files([{"path": "Root.tsx", "content": long_root}])
    assert result["errors"] == []
    joined = " | ".join(result["warnings"])
    assert "spring()" in joined
    assert "多文件工程" in joined


def test_preflight_ignores_comments_and_warns_register_root() -> None:
    commented = """
import React from 'react';
// import { motion } from 'framer-motion';
// const x = staticFile('assets/missing.png');
/* spring({ frame: 1, fps: 24 }); */
export const RemotionRoot = () => null;
export const Z = <Composition id="A" durationInFrames={60} />;
""".strip()
    result = vp.preflight_files([{"path": "Root.tsx", "content": commented}])
    assert result["errors"] == []
    assert result["warnings"] == []

    with_register = """
import { registerRoot } from 'remotion';
export const RemotionRoot = () => null;
registerRoot(RemotionRoot);
export const Z = <Composition id="A" durationInFrames={60} />;
""".strip()
    warned = vp.preflight_files([{"path": "Root.tsx", "content": with_register}])
    assert any("registerRoot" in item for item in warned["warnings"])


def test_render_video_project_persists_assets_for_later_calls(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls: list[dict[str, Any]] = []
    _fake_render(monkeypatch, calls)
    ctx = _Ctx(tmp_path)
    logo = tmp_path / "logo.png"
    logo.write_bytes(b"png")
    ctx.uploads = [SimpleNamespace(path=str(logo), filename="logo.png", ext="png", artifact_id="u1")]
    root = _root().replace(
        "export const RemotionRoot",
        "const logo = staticFile('assets/logo.png');\nexport const RemotionRoot",
    )
    created = render_video(
        ctx,
        files=[{"path": "Root.tsx", "content": root}, {"path": "scene_a.tsx", "content": _scene_plain()}],
        assets={"logo.png": "logo.png"},
        project="带素材项目",
        still=True,
        frame=12,
    )
    assert created["ok"] is True, created.get("error")
    assert created["asset_map"]["logo.png"] == "logo.png"
    assert vp.load_project_assets(ctx, "带素材项目") == [{"path": "assets/logo.png", "source": str(logo)}]

    # 后续只传 project，不传 assets，也能通过 staticFile 预检并把素材传给渲染器
    again = render_video(ctx, project="带素材项目", still=True, frame=24)
    assert again["ok"] is True, again.get("error")
    assert calls[-1]["assets"] == [{"path": "assets/logo.png", "source": str(logo)}]


def test_preflight_accepts_valid_multi_file_kit_project() -> None:
    files = [
        {"path": "Root.tsx", "content": _root(import_kit=True)},
        {"path": "scene_a.tsx", "content": _scene_a()},
    ]
    files, rel = vp.apply_builtin_kit(files, True)
    assert rel == "motion-kit.tsx"
    result = vp.preflight_files(files)
    assert result["errors"] == [], result["errors"]
    assert result["warnings"] == []


# ---------------------------------------------------------------------------
# media.render_video 项目句柄流转
# ---------------------------------------------------------------------------


def _fake_render(monkeypatch: pytest.MonkeyPatch, calls: list[dict[str, Any]]) -> None:
    from app.tools.builtin import media as media_mod
    from app.services import media_render

    def render_composition(files: list[dict[str, Any]], **kwargs: Any) -> SimpleNamespace:
        calls.append({"files": files, **kwargs})
        out = Path(kwargs["output_path"])
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"fake-png" if kwargs.get("still") else b"fake-mp4")
        return SimpleNamespace(
            output_path=out,
            composition_id=kwargs.get("composition_id") or "Promo",
            width=1280,
            height=720,
            fps=24,
            duration_in_frames=48,
            duration_sec=2.0,
            elapsed_ms=12,
            available=[{"id": "Promo", "width": 1280, "height": 720, "fps": 24, "duration_in_frames": 48}],
        )

    monkeypatch.setattr(media_render, "runtime_ready", lambda: (True, ""))
    monkeypatch.setattr(media_render, "render_composition", render_composition)
    monkeypatch.setattr(media_mod, "_save_artifact", lambda ctx, **kwargs: SimpleNamespace(id="art_1"))


def test_render_video_project_handle_create_reuse_merge_and_replace(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls: list[dict[str, Any]] = []
    _fake_render(monkeypatch, calls)
    ctx = _Ctx(tmp_path)

    created = render_video(
        ctx,
        files=[{"path": "Root.tsx", "content": _root(import_kit=True)}, {"path": "scene_a.tsx", "content": _scene_a()}],
        project="传智杯宣传片",
        kit=True,
        still=True,
        frame=12,
    )
    assert created["ok"] is True, created.get("error")
    assert created["project"] == "传智杯宣传片"
    assert created["project_source"] == "created"
    assert created["kit_injected"] == "motion-kit.tsx"
    expected_files = [
        "motion-kit.tsx",
        "motion-kit/backdrop.tsx",
        "motion-kit/charts.tsx",
        "motion-kit/chrome.tsx",
        "motion-kit/hero.tsx",
        "motion-kit/icons.tsx",
        "motion-kit/index.tsx",
        "motion-kit/layout.tsx",
        "motion-kit/motion.ts",
        "motion-kit/primitives.tsx",
        "motion-kit/theme.ts",
        "motion-kit/timeline.tsx",
        "motion-kit/visuals.tsx",
        "Root.tsx",
        "scene_a.tsx",
    ]
    assert created["project_files"] == expected_files
    assert any("视频项目" in created["_summary"] for _ in [0])
    assert calls[-1]["still"] is True and calls[-1]["frame"] == 12

    # 只传 project：加载存档，不重发源码；kit 已在存档里，不重复注入
    loaded = render_video(ctx, project="传智杯宣传片", still=True, frame=24)
    assert loaded["ok"] is True, loaded.get("error")
    assert loaded["project_source"] == "loaded"
    assert loaded["project_files"] == expected_files
    assert calls[-1]["files"] == calls[-2]["files"]

    # 只改一个场景：默认 merge，其余文件保留
    scene_a_v2 = _scene_a().replace("第一幕", "第一幕·改")
    updated = render_video(
        ctx,
        project="传智杯宣传片",
        files=[{"path": "scene_a.tsx", "content": scene_a_v2}],
        still=True,
        frame=24,
    )
    assert updated["ok"] is True, updated.get("error")
    assert updated["project_source"] == "updated"
    by_path = {item["path"]: item["content"] for item in calls[-1]["files"]}
    assert "第一幕·改" in by_path["scene_a.tsx"]
    assert "motion-kit.tsx" in by_path and "Root.tsx" in by_path

    # replace 整包替换，清掉旧场景
    scene_b = _scene_a().replace("SceneA", "SceneB").replace("第一幕", "第二幕")
    replaced = render_video(
        ctx,
        project="传智杯宣传片",
        files=[{"path": "Root.tsx", "content": _root(import_scene="./scene_b")}, {"path": "scene_b.tsx", "content": scene_b}],
        files_mode="replace",
        still=True,
        frame=6,
    )
    # replace 会去掉 motion-kit，Root 仍 import motion-kit -> 预检拦住，但项目已保存且不启动渲染
    assert replaced["ok"] is False
    assert replaced["code"] == "preflight_failed"
    assert any("motion-kit" in item for item in replaced["errors"])
    assert [f["path"] for f in vp.load_project(ctx, "传智杯宣传片") or []] == ["Root.tsx", "scene_b.tsx"]
    assert len(calls) == 3  # 失败那次没有调 render_composition


def test_render_video_preflight_failure_keeps_project_and_unknown_project_lists(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls: list[dict[str, Any]] = []
    _fake_render(monkeypatch, calls)
    ctx = _Ctx(tmp_path)

    missing = render_video(ctx, project="还没建", still=True, frame=1)
    assert missing["ok"] is False and missing["code"] == "project_not_found"

    broken = render_video(
        ctx,
        project="草稿",
        files=[{"path": "Root.tsx", "content": "export const Wrong = 1;"}],
        still=True,
        frame=1,
    )
    assert broken["ok"] is False and broken["code"] == "preflight_failed"
    assert broken["project"] == "草稿"
    assert vp.load_project(ctx, "草稿") == [{"path": "Root.tsx", "content": "export const Wrong = 1;"}]
    assert calls == []

    again = render_video(ctx, project="草稿", still=True, frame=1)
    assert again["code"] == "preflight_failed"
    assert "RemotionRoot" in again["error"]

    # 换成合法的 Root + 场景，再把 files_mode 默认 merge 补上 scene_a
    saved = render_video(
        ctx,
        project="草稿",
        files=[
            {"path": "Root.tsx", "content": _root(import_scene="./scene_a")},
            {"path": "scene_a.tsx", "content": _scene_plain()},
        ],
        still=True,
        frame=12,
    )
    assert saved["ok"] is True, saved.get("error")
    got = list_project_compositions(ctx, project="草稿")
    assert got["ok"] is True
    assert got["compositions"][0]["id"] == "Promo"
    assert got["source"] == "source"


def test_render_video_rejects_unknown_files_mode_and_empty_project(tmp_path: Path) -> None:
    ctx = _Ctx(tmp_path)
    bad = render_video(ctx, files=[{"path": "Root.tsx", "content": _root()}], files_mode="wat")
    assert bad["ok"] is False and bad["code"] == "invalid_params"
    empty = render_video(ctx, project="../../", files=[])
    assert empty["ok"] is False