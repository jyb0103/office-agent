"""R118 回归：内置 motion-kit 按职责拆分、视觉原语导出与预检模块独立。"""

from __future__ import annotations

from pathlib import Path

from app.services import video_preflight, video_project as vp

KIT_DIR = Path(vp.__file__).resolve().parents[1] / "templates" / "video" / "motion-kit"
KIT_ENTRY = KIT_DIR.parent / "motion-kit.tsx"

MODULE_FILES = {
    "backdrop.tsx",
    "charts.tsx",
    "chrome.tsx",
    "icons.tsx",
    "index.tsx",
    "layout.tsx",
    "motion.ts",
    "primitives.tsx",
    "theme.ts",
    "timeline.tsx",
    "visuals.tsx",
}


def _module_text() -> str:
    return "\n".join(path.read_text(encoding="utf-8") for path in sorted(KIT_DIR.glob("*")) if path.is_file())


def test_kit_template_is_split_into_single_responsibility_modules() -> None:
    assert KIT_ENTRY.is_file()
    assert "export * from './motion-kit/index'" in KIT_ENTRY.read_text(encoding="utf-8")
    actual = {path.name for path in KIT_DIR.iterdir() if path.is_file()}
    assert MODULE_FILES <= actual, f"缺少模块：{MODULE_FILES - actual}"

    index_text = (KIT_DIR / "index.tsx").read_text(encoding="utf-8")
    for name in ("theme", "motion", "icons", "backdrop", "chrome", "primitives", "visuals", "charts", "timeline"):
        assert f"export * from './{name}'" in index_text


def test_kit_preserves_r117_api_and_adds_r118_visual_components() -> None:
    primitives = (KIT_DIR / "primitives.tsx").read_text(encoding="utf-8")
    for symbol in ("Reveal", "SceneFade", "Panel", "Eyebrow", "Headline", "Chip", "Metric", "DotMatrix", "GradText", "SplitText", "ChipGroup", "IconBadge", "BulletList", "Quote"):
        assert f"export const {symbol}" in primitives, f"primitives 缺少 {symbol}"

    visuals = (KIT_DIR / "visuals.tsx").read_text(encoding="utf-8")
    for symbol in ("CodeWindow", "ShowcaseColumns", "StepFlow", "FeatureGrid", "StatBoard", "RadialDots", "EndCTA"):
        assert f"export const {symbol}" in visuals, f"visuals 缺少 {symbol}"

    charts = (KIT_DIR / "charts.tsx").read_text(encoding="utf-8")
    for symbol in ("LineChart", "BarCompare"):
        assert f"export const {symbol}" in charts, f"charts 缺少 {symbol}"

    backdrop = (KIT_DIR / "backdrop.tsx").read_text(encoding="utf-8")
    chrome = (KIT_DIR / "chrome.tsx").read_text(encoding="utf-8")
    icons = (KIT_DIR / "icons.tsx").read_text(encoding="utf-8")
    assert "export const Backdrop" in backdrop and "export const OrbitRings" in backdrop
    assert "export const TopChrome" in chrome and "export const ProgressBar" in chrome
    assert "export const Icon" in icons
    assert "MOTION_KIT_VERSION = 'r120.0'" in (KIT_DIR / "theme.ts").read_text(encoding="utf-8")


def test_kit_is_props_driven_and_never_uses_spring_or_hardcoded_subject_names() -> None:
    text = _module_text()
    assert "spring(" not in text, "内置组件库禁止使用 spring 弹跳"
    for forbidden in ("传智杯", "海上风电", "一阶系统阶跃响应", "自动控制原理"):
        assert forbidden not in text, f"组件库不应写死题材文案：{forbidden}"
    # 颜色/主题必须从 theme 解析，不允许在组件里写死固定背景色
    assert "resolveTheme" in text
    assert "withAlpha" in text


def test_apply_builtin_kit_injects_all_modules_and_detects_missing_reexport_target() -> None:
    files = [{"path": "src/Root.tsx", "content": "x"}]
    injected, rel = vp.apply_builtin_kit(files, True)
    assert rel == "src/motion-kit.tsx"
    paths = [item["path"] for item in injected]
    assert paths[0] == "src/motion-kit.tsx"
    for name in sorted(MODULE_FILES):
        assert f"src/motion-kit/{name}" in paths
    assert all(item["content"].strip() for item in injected)

    # 缺 primitives.tsx 时，index.tsx 的再导出必须被预检拦住
    broken = [item for item in injected if item["path"] != "src/motion-kit/primitives.tsx"]
    result = video_preflight.preflight_files(broken)
    assert any("primitives" in err for err in result["errors"]), result["errors"]

    # 不启用 kit 时原样返回
    same, empty_rel = vp.apply_builtin_kit(files, False)
    assert same == files and empty_rel == ""


def test_video_preflight_is_independent_module_and_reexported() -> None:
    assert video_preflight.preflight_files is vp.preflight_files
    files = [{"path": "Root.tsx", "content": "export const RemotionRoot = () => null; export const C = <Composition />;"}]
    assert video_preflight.preflight_files(files) == {"errors": [], "warnings": []}


def test_prompts_and_skill_registry_describe_r118_motion_kit() -> None:
    app_dir = Path(vp.__file__).resolve().parents[1]
    skill = (app_dir / "skills" / "remotion-guide" / "SKILL.md").read_text(encoding="utf-8")
    catalog = (app_dir / "skills_catalog" / "remotion-guide" / "SKILL.md").read_text(encoding="utf-8")
    for text in (skill, catalog):
        for symbol in ("CodeWindow", "ShowcaseColumns", "StepFlow", "FeatureGrid", "LineChart", "BarCompare", "EndCTA", "motion-kit/*"):
            assert symbol in text, f"remotion-guide 缺少 R118 说明：{symbol}"
    system_prompt = (app_dir / "prompts" / "system.md").read_text(encoding="utf-8")
    assert "motion-kit/*" in system_prompt
    assert "多列聚焦" in system_prompt and "阶梯流程" in system_prompt
    pack = (app_dir / "prompts" / "packs" / "video-production.md").read_text(encoding="utf-8")
    assert "环形点阵" in pack and "折线图" in pack and "片尾CTA" in pack