"""视频渲染工具的测试。

分两类：
- 快的：参数解析、路径安全、缺文件报错。这些进常规套件。
- 慢的：真渲染一段 mp4。要 40 秒以上，用 `OA_RENDER_E2E=1` 才跑，
  免得每次跑测试都等一次 Chromium 编译。
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest

from backend.app.services.media_render import (
    RenderError,
    _safe_rel_path,
    runtime_ready,
)
from backend.app.tools.builtin.video import _parse_files


def _root_tsx() -> str:
    return """
import { Composition } from 'remotion';
import { Card } from './Card';

export const RemotionRoot: React.FC = () => (
  <Composition id="Card" component={Card} durationInFrames={30} fps={30} width={640} height={360} />
);
""".strip()


def _card_tsx() -> str:
    return """
import React from 'react';
import { AbsoluteFill, useCurrentFrame, useVideoConfig, interpolate } from 'remotion';

export const Card: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const opacity = interpolate(frame, [0, 10], [0, 1], { extrapolateRight: 'clamp' });
  return (
    <AbsoluteFill style={{ backgroundColor: '#0f172a', alignItems: 'center', justifyContent: 'center' }}>
      <div style={{ color: '#f8fafc', fontSize: 48, fontWeight: 700, opacity }}>测试合成</div>
    </AbsoluteFill>
  );
};
""".strip()


# ---------- 快的 ----------


def test_parse_files_accepts_json_string() -> None:
    """agent 常把 files 当成一个 JSON 字符串塞进参数里，得能吃下。"""
    raw = json.dumps([{"path": "Root.tsx", "content": "x"}], ensure_ascii=False)
    files = _parse_files(raw)
    assert files == [{"path": "Root.tsx", "content": "x"}]


def test_parse_files_accepts_list() -> None:
    files = _parse_files([{"path": "Root.tsx", "content": "x"}])
    assert files[0]["path"] == "Root.tsx"


def test_parse_files_rejects_broken_json() -> None:
    with pytest.raises(RenderError, match="合法 JSON"):
        _parse_files("[{这不是 json}")


def test_parse_files_rejects_non_list() -> None:
    with pytest.raises(RenderError, match="数组"):
        _parse_files({"path": "Root.tsx"})


def test_safe_rel_path_blocks_traversal() -> None:
    """agent 给的路径不能写到项目外面去。"""
    with pytest.raises(RenderError, match="不合法"):
        _safe_rel_path("../evil.tsx")
    with pytest.raises(RenderError, match="不合法"):
        _safe_rel_path("/etc/passwd")
    with pytest.raises(RenderError, match="不合法"):
        _safe_rel_path("a/../../b.tsx")


def test_safe_rel_path_allows_nested_project_files() -> None:
    """组件放子目录是正常写法，不该被拦。"""
    assert _safe_rel_path("components/Card.tsx").parts == ("components", "Card.tsx")


def test_compositions_are_read_from_source_without_bundling() -> None:
    """合成直接写在 <Composition> 标签里时，从源码读，不打包。

    打包一次 30 秒起，而 id/尺寸/帧率全在属性里。注释掉的旧标签必须跳过，
    `durationInFrames={30 * 20}` 这种算式要算出来。
    """
    from backend.app.tools.builtin.video import _compositions_from_source

    source = """
import { Composition } from 'remotion';
import { Promo } from './Promo';

// <Composition id="Deleted" width={999} height={999} fps={60} durationInFrames={60} />
export const RemotionRoot = () => (
  <>
    <Composition
      id="Promo"
      component={Promo}
      width={1920}
      height={1080}
      fps={30}
      durationInFrames={30 * 20}
    />
    <Composition id="Square" component={Promo} width={1080} height={1080} fps={30} durationInFrames={300} />
  </>
);
"""
    found = _compositions_from_source([{"path": "src/Root.tsx", "content": source}])
    assert [item["id"] for item in found] == ["Promo", "Square"]
    assert found[0]["width"] == 1920
    assert found[0]["duration_in_frames"] == 600
    assert found[1]["height"] == 1080


def test_compositions_skip_dynamic_ids_so_bundling_decides() -> None:
    """`id={spec.id}` 只能读出字符串 "spec.id"，拿它渲染必错——整条跳过，退回打包。"""
    from backend.app.tools.builtin.video import _compositions_from_source

    dynamic = "const list = specs.map((s) => <Composition key={s.id} id={s.id} {...s} />);"
    assert _compositions_from_source([{"path": "Root.tsx", "content": dynamic}]) == []


def test_list_compositions_reports_runtime_not_ready(monkeypatch: pytest.MonkeyPatch) -> None:
    """静态读不出合成时会走真打包，此时运行时未装好必须返回可读错误而不是 NameError。"""
    from types import SimpleNamespace

    import backend.app.services.media_render as media_render
    from backend.app.tools.builtin.video import list_project_compositions

    dynamic = "const list = specs.map((s) => <Composition key={s.id} id={s.id} {...s} />);"
    monkeypatch.setattr(media_render, "runtime_ready", lambda: (False, "runtime missing"))
    ctx = SimpleNamespace(compose_probes={})
    result = list_project_compositions(
        ctx,  # type: ignore[arg-type]
        files=[{"path": "Root.tsx", "content": dynamic}],
    )
    assert result["ok"] is False
    assert result["code"] == "runtime_not_ready"
    assert "runtime missing" in result["error"]


def test_composition_fingerprint_changes_with_content() -> None:
    """缓存键必须跟着源码走，否则改了文案还拿旧合成清单。"""
    from backend.app.tools.builtin.video import _files_fingerprint

    first = _files_fingerprint([{"path": "Root.tsx", "content": "a"}])
    same = _files_fingerprint([{"path": "Root.tsx", "content": "a"}])
    changed = _files_fingerprint([{"path": "Root.tsx", "content": "b"}])
    assert first == same
    assert first != changed


def test_runtime_ready_points_at_backend_media_runtime() -> None:
    """运行时目录必须落在后端 media_runtime 下，别跑到别处去。"""
    from backend.app.services.media_render import RUNTIME_DIR

    assert RUNTIME_DIR.name == "media_runtime"
    assert RUNTIME_DIR.parent.name == "backend"

    ready, reason = runtime_ready()
    if not ready:
        # 没装依赖时也要说清楚缺什么，不能只说「不可用」
        assert "npm install" in reason or "media_runtime" in reason


def test_render_video_reports_missing_root(tmp_path: Path) -> None:
    """没给 Root.tsx 就在写文件阶段就报错，别浪费一次渲染。

    这里不打桩 render_composition：缺 Root.tsx 的检查就在它内部，
    一旦把它换掉，校验根本不会跑到，测试就成了摆设。
    """
    from backend.app.services.media_render import render_composition

    with pytest.raises(RenderError, match="Root.tsx"):
        render_composition(
            [{"path": "Card.tsx", "content": "x"}],
            output_path=tmp_path / "out.mp4",
            timeout_sec=60,
        )


def test_agent_register_root_call_is_stripped(tmp_path: Path) -> None:
    """agent 在 Root.tsx 里又写一遍 registerRoot 时，写盘前要剥掉。

    真实事故：模板 `index.ts` 已经注册过 `RemotionRoot`，agent 从 Remotion
    文档抄来的 `Root.tsx` 里再注册一次，整个项目直接抛
    `registerRoot() was called more than once.` —— 42 秒渲染白跑，还得再来一轮。
    """
    from backend.app.services.media_render import _write_project

    agent_root = """
import React from 'react';
import { Composition, registerRoot } from 'remotion';
import { Intro } from './Intro';

export const RemotionRoot: React.FC = () => (
  <Composition id="Intro" component={Intro} durationInFrames={360} fps={30} width={1920} height={1080} />
);

registerRoot(RemotionRoot);
""".strip()

    work = tmp_path / "proj"
    _write_project([{"path": "Root.tsx", "content": agent_root}], work)
    written = (work / "Root.tsx").read_text(encoding="utf-8")

    assert "registerRoot(RemotionRoot)" not in written
    assert "export const RemotionRoot" in written
    # import 留着：删 import 容易切坏多行写法，未使用的 import 不影响编译
    assert "from 'remotion'" in written
    # 入口仍然由模板提供
    assert (work / "index.ts").exists()


def test_strip_register_root_leaves_ordinary_files_alone() -> None:
    from backend.app.services.media_render import _strip_register_root

    source = "export const Card = () => <div>卡片</div>;\n"
    assert _strip_register_root(source) == source


def test_root_in_subdirectory_gets_correct_entry_import(tmp_path: Path) -> None:
    """Root.tsx 放进 src/ 时，入口的 import 要跟着改到 './src/Root'。

    真实事故：模板里写死 `from './Root'`，agent 把 Root 写进子目录后整包失败，
    报 `Can't resolve './Root'`，35 秒渲染白跑。
    """
    from backend.app.services.media_render import _write_project

    files = [
        {"path": "src/Root.tsx", "content": "export const RemotionRoot = () => null;"},
        {"path": "src/Card.tsx", "content": "export const Card = () => null;"},
    ]
    work = tmp_path / "proj2"
    _write_project(files, work)

    entry = (work / "index.ts").read_text(encoding="utf-8")
    assert "from './src/Root'" in entry
    assert "registerRoot(RemotionRoot)" in entry
    assert (work / "src" / "Root.tsx").exists()


def test_render_video_tool_reports_missing_root(monkeypatch: Any, tmp_path: Path) -> None:
    """工具层要把这个错误转成 ok=False，而不是抛出去中断整轮运行。"""
    from backend.app.tools.builtin.video import render_video

    monkeypatch.setattr(
        "backend.app.services.media_render.runtime_ready",
        lambda: (True, ""),
        raising=False,
    )
    result = render_video(
        ctx=_FakeContext(tmp_path),
        files=[{"path": "Card.tsx", "content": "x"}],
    )
    assert result["ok"] is False
    assert result["code"] == "preflight_failed"
    assert "Root.tsx" in result["error"]
    assert "Root.tsx" in result["_summary"]
    assert any("Root.tsx" in item for item in result["errors"])


# ---------- 慢的（要显式开） ----------


@pytest.mark.skipif(
    not os.environ.get("OA_RENDER_E2E"),
    reason="真渲染要 40 秒以上，设 OA_RENDER_E2E=1 才跑",
)
def test_render_video_end_to_end(tmp_path: Path) -> None:
    """真渲染一段 mp4，并登记成产物。"""
    from backend.app.tools.builtin.video import render_video

    ctx = _FakeContext(tmp_path)
    result = render_video(
        ctx,
        files=[
            {"path": "Root.tsx", "content": _root_tsx()},
            {"path": "Card.tsx", "content": _card_tsx()},
        ],
        composition_id="Card",
        output_name="端到端测试.mp4",
        timeout_sec=300,
    )
    assert result["ok"] is True, result.get("error")
    assert result["artifact_id"]
    assert result["width"] == 640
    assert result["height"] == 360
    out = Path(result["path"])
    assert out.exists()
    assert out.stat().st_size > 1000
    assert out.suffix == ".mp4"


class _FakeRepo:
    def __init__(self) -> None:
        self.items: list[Any] = []

    def add(self, artifact: Any) -> None:
        self.items.append(artifact)


class _FakeContext:
    """最小可用的 ToolContext：只要 storage 能给产物路径、artifacts 能收产物。"""

    def __init__(self, tmp_path: Path) -> None:
        from app.core.config import Settings
        from app.infra.storage import LocalFileStorage

        settings = Settings(
            database_url=f"sqlite:///{tmp_path / 'db.sqlite'}",
            artifact_dir=str(tmp_path / "artifacts"),
            upload_dir=str(tmp_path / "uploads"),
        )
        settings.ensure_dirs()
        self.thread_id = "th_1"
        self.run_id = "run_1"
        self.trace_id = "tr_1"
        self.settings = settings
        self.storage = LocalFileStorage(settings)
        self.artifacts = _FakeRepo()
        self.artifact_ids: set[str] = set()
        self.material_text = ""
        self.material_sources: list[dict[str, Any]] = []

    def register_artifact(self, artifact: Any) -> None:
        self.artifact_ids.add(artifact.id)
