"""Remotion 视频工程渲染前静态预检（R117 起独立成模块，R118 从 video_project 拆出）。

在启动 Chromium 前拦住硬错误：
- 缺 Root.tsx / 未导出 RemotionRoot / 没有 <Composition>
- 引用不存在的本地模块、运行时没有的第三方包、staticFile 素材不存在
- 多场景长片没有复用内置 motion-kit、只套简化淡入壳（R120）
- 场景首尾不重叠导致转场黑场、揭示节拍全部挤在开场（R120）
并给出软警告：spring()、Root 单文件过大、少文件长时长、Root.tsx 里误写 registerRoot。
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

_RUNTIME_DIR = Path(__file__).resolve().parents[2] / "media_runtime"

#: 运行时 package.json 里没有、文档已明确不可用的常见包；先明确拦下，报错更直观。
_KNOWN_UNAVAILABLE = {
    "@remotion/transitions",
    "framer-motion",
    "gsap",
    "tailwindcss",
    "lucide-react",
    "styled-components",
    "@mui/material",
    "antd",
    "three",
}


def _strip_comments(code: str) -> str:
    """去掉 JS/TSX 注释，避免注释里的旧 import / staticFile / spring 触发误报。"""
    code = re.sub(r"/\*.*?\*/", "", code, flags=re.S)
    return re.sub(r"(?<!:)//[^\n]*", "", code)


def _norm_path(path: str) -> str:
    return Path(str(path or "").replace("\\", "/")).as_posix().lstrip("./")


def _installed_remotion_packages() -> set[str]:
    allowed = {"remotion", "react", "react-dom"}
    base = _RUNTIME_DIR / "node_modules" / "@remotion"
    if base.is_dir():
        for child in base.iterdir():
            if child.is_dir():
                allowed.add(f"@remotion/{child.name}")
    return allowed


def _package_name(spec: str) -> str:
    if spec.startswith("@"):
        parts = spec.split("/")
        return "/".join(parts[:2])
    return spec.split("/")[0]


def _resolve_local_target(source_path: str, spec: str, known: set[str]) -> str | None:
    """把相对 import 解析成 files 里的真实路径；找不到返回 None。"""
    base = Path(source_path).parent
    target = (base / spec).as_posix()
    parts: list[str] = []
    for part in target.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if parts:
                parts.pop()
            continue
        parts.append(part)
    rel = "/".join(parts)
    candidates = [rel]
    suffixes = ("", ".tsx", ".ts", ".jsx", ".js", ".css", ".json")
    for suffix in suffixes[1:]:
        candidates.append(f"{rel}{suffix}")
    for suffix in suffixes:
        candidates.append(f"{rel}/index{suffix}")
    for candidate in candidates:
        if candidate in known:
            return candidate
    return None


def _resolve_local_import(source_path: str, spec: str, known: set[str]) -> bool:
    return _resolve_local_target(source_path, spec, known) is not None


def _local_import_names(body: str) -> dict[str, set[str]]:
    """解析 `import { A, B as C } from './x'`，返回 模块路径 -> 导入的源名集合。"""
    found: dict[str, set[str]] = {}
    for match in re.finditer(r"""import\s*(?:type\s*)?\{([^}]+)\}\s*from\s*['"]([^'"]+)['"]""", body):
        names = set()
        for part in match.group(1).split(","):
            item = part.strip()
            if not item or item.startswith("type "):
                continue
            source_name = item.split(" as ")[0].strip()
            if source_name:
                names.add(source_name)
        if names:
            found.setdefault(match.group(2), set()).update(names)
    return found


def _top_level_name_uses(body: str, names: set[str]) -> list[str]:
    """粗扫模块顶层（括号深度 0）是否读取了指定标识符；用于抓循环依赖里的 TDZ。"""
    if not names:
        return []
    hits: list[str] = []
    depth = 0
    for raw in body.splitlines():
        line = raw.strip()
        if not line or line.startswith(("import ", "export {", "export type", "//")):
            continue
        if depth == 0 and not line.startswith(("export function ", "export const RemotionRoot", "export default ")):
            # 单行函数/箭头函数里的引用不会在模块初始化时执行，不算 TDZ 风险。
            if "=>" in line or re.search(r"\bfunction\b", line):
                continue
            for name in names:
                if re.search(rf"\b{re.escape(name)}\b", line):
                    hits.append(name)
        # 字符串里的括号会干扰深度，但只用于抓明显的顶层语句，足够保守。
        depth += line.count("{") + line.count("(") + line.count("[")
        depth -= line.count("}") + line.count(")") + line.count("]")
        depth = max(0, depth)
    return sorted(set(hits))


def _find_local_cycles(graph: dict[str, set[str]]) -> list[list[str]]:
    cycles: list[list[str]] = []
    color: dict[str, int] = {}
    stack: list[str] = []

    def visit(node: str) -> None:
        color[node] = 1
        stack.append(node)
        for nxt in sorted(graph.get(node, ())):
            if color.get(nxt) == 1:
                idx = stack.index(nxt)
                cycles.append(stack[idx:] + [nxt])
            elif not color.get(nxt):
                visit(nxt)
        stack.pop()
        color[node] = 2

    for node in sorted(graph):
        if not color.get(node):
            visit(node)
    return cycles


def _estimate_max_duration(items: list[tuple[str, str]]) -> int:
    """估算长片总帧数：兼容字面量、简单算式、常量引用与 SceneTrack 场景数组。

    R120 真实 Agent 首跑用 `durationInFrames={TOTAL}`（TOTAL 由
    `sceneTrackDuration(SCENES, 10)` 算出），旧正则只认数字字面量，导致
    max_duration=0，整套多场景硬门禁被静默跳过；这里补齐计算式与场景时长求和。
    """
    max_duration = 0
    for _, body in items:
        # 1) durationInFrames={30 * 70} / {2100} 这类数字算式
        for m in re.finditer(r"durationInFrames\s*=\s*\{\s*([0-9][0-9\s*+().\-]*?)\s*\}", body):
            expr = m.group(1)
            if re.fullmatch(r"[0-9\s*+().\-]+", expr):
                try:
                    val = eval(compile(expr, "<duration>", "eval"), {"__builtins__": {}}, {})
                    if isinstance(val, (int, float)):
                        max_duration = max(max_duration, int(val))
                except Exception:
                    pass
        # 2) 旧写法 durationInFrames=2100（无花括号）
        for m in re.finditer(r"durationInFrames\s*=\s*(\d{3,})\b", body):
            max_duration = max(max_duration, int(m.group(1)))
        # 3) durationInFrames={IDENT} → 找 const IDENT = 2100 / 30 * 70
        for m in re.finditer(r"durationInFrames\s*=\s*\{\s*([A-Za-z_$][\w$]*)\s*\}", body):
            ident = re.escape(m.group(1))
            cm = re.search(
                rf"(?:const|let|var)\s+{ident}\s*=\s*([0-9][0-9\s*+().\-]*?)\s*;",
                body,
            )
            if cm and re.fullmatch(r"[0-9\s*+().\-]+", cm.group(1)):
                try:
                    val = eval(compile(cm.group(1), "<duration>", "eval"), {"__builtins__": {}}, {})
                    if isinstance(val, (int, float)):
                        max_duration = max(max_duration, int(val))
                except Exception:
                    pass
    # 4) SceneTrack / sceneTrackDuration：把场景数组里的 duration: N 求和（忽略重叠帧，仅用于判断长短片）
    if max_duration < 480:
        for _, body in items:
            if "SceneTrack" in body or "sceneTrackDuration" in body:
                durs = [int(x) for x in re.findall(r"\bduration\s*:\s*(\d+)", body)]
                if len(durs) >= 3:
                    max_duration = max(max_duration, sum(durs))
    return max_duration


def preflight_files(
    files: list[dict[str, Any]],
    assets: list[dict[str, Any]] | None = None,
) -> dict[str, list[str]]:
    """在启动 Chromium 前做静态预检；返回 errors（硬错误）与 warnings（提醒）。"""
    errors: list[str] = []
    warnings: list[str] = []
    seen_warn: set[str] = set()

    def warn(text: str) -> None:
        if text not in seen_warn:
            seen_warn.add(text)
            warnings.append(text)

    items: list[tuple[str, str]] = []
    for item in files:
        rel = _norm_path(str(item.get("path") or ""))
        content = str(item.get("content") or "")
        if not rel:
            errors.append("有一个文件没给 path")
            continue
        if not content.strip():
            errors.append(f"文件 {rel} 是空的")
            continue
        items.append((rel, content))

    known_paths = {rel for rel, _ in items}
    scan_items = [(rel, _strip_comments(body)) for rel, body in items]
    root_item = next(((rel, body) for rel, body in scan_items if Path(rel).name == "Root.tsx"), None)
    if root_item is None:
        errors.append("没有 Root.tsx：Remotion 工程必须在 Root.tsx 里 export const RemotionRoot，并注册 <Composition>")
    else:
        root_path, root_body = root_item
        if not re.search(r"export\s+(?:const|let|var|function|class)\s+RemotionRoot\b|export\s*\{[^}]*\bRemotionRoot\b", root_body):
            errors.append(f"{root_path} 没有导出 RemotionRoot：必须写 export const RemotionRoot: React.FC = () => (...)")
        if re.search(r"\bregisterRoot\s*\(", root_body):
            warn(f"{root_path} 里写了 registerRoot()：入口 index.ts 会自动注册，Root.tsx 里再写一遍会让渲染报错，请删掉")

    if not any("<Composition" in body for _, body in scan_items):
        errors.append("项目里没有 <Composition> 标签：至少要在 Root.tsx 里注册一个合成")

    allowed_packages = _installed_remotion_packages()
    runtime_installed = (_RUNTIME_DIR / "node_modules").is_dir()
    public_sources: set[str] = set()
    runtime_public = _RUNTIME_DIR / "template" / "public"
    if runtime_public.is_dir():
        for path in runtime_public.rglob("*"):
            if path.is_file():
                public_sources.add(path.relative_to(runtime_public).as_posix())
    for entry in assets or []:
        if isinstance(entry, dict) and str(entry.get("path") or "").strip():
            public_sources.add(_norm_path(str(entry["path"])))

    import_re = re.compile(r"""(?:from\s+|import\s*\(?\s*)['"]([^'"]+)['"]""")
    require_re = re.compile(r"""require\(\s*['"]([^'"]+)['"]\s*\)""")
    static_re = re.compile(r"""staticFile\(\s*['"]([^'"]+)['"]\s*\)""")
    spring_re = re.compile(r"\bspring\s*\(")
    local_graph: dict[str, set[str]] = {}
    local_import_names: dict[str, dict[str, set[str]]] = {}
    scan_by_rel = dict(scan_items)

    for rel, body in scan_items:
        for match in list(import_re.finditer(body)) + list(require_re.finditer(body)):
            spec = match.group(1).strip()
            if not spec:
                continue
            if spec.startswith("."):
                target = _resolve_local_target(rel, spec, known_paths)
                if target is None:
                    errors.append(
                        f"{rel} 引用了本地模块 '{spec}'，但 files 里没有对应文件；"
                        "把缺失的 .tsx 一起传进 files（或检查相对路径）"
                    )
                else:
                    local_graph.setdefault(rel, set()).add(target)
                    if rel not in local_import_names:
                        local_import_names[rel] = _local_import_names(body)
                continue
            if spec.startswith("/") or spec.startswith("node:"):
                continue
            pkg = _package_name(spec)
            if pkg in _KNOWN_UNAVAILABLE:
                errors.append(
                    f"{rel} 引入了运行时没有的包 '{pkg}'；只能用 remotion / react，"
                    "转场用 <Sequence> + interpolate 自己做"
                )
            elif runtime_installed and pkg not in allowed_packages and pkg not in known_paths:
                errors.append(
                    f"{rel} 引入了未安装的包 '{pkg}'；当前运行时只有 remotion / react，"
                    "不能 npm install 第三方动画库"
                )

        for match in static_re.finditer(body):
            ref = _norm_path(match.group(1))
            if ref not in public_sources:
                errors.append(
                    f"{rel} 里 staticFile('{match.group(1)}') 引用的素材不存在；"
                    "用 assets 参数把上传素材映射成 assets/xxx 后再引用"
                )

        if spring_re.search(body):
            warn(
                f"{rel} 使用了 spring()：文字/标题禁止 spring 弹跳，只能用 Reveal 或 clamp 的 interpolate；"
                "仅用于图形/图标/粒子时可忽略"
            )

    # R126：本地模块循环依赖（常见：scene 反向 import Root.tsx 里的 THEME）。
    # 仅循环本身可能还能跑；真正会崩的是循环里某文件在模块顶层读取对方导出（TDZ）。
    cycles = _find_local_cycles(local_graph)
    seen_cycles: set[tuple[str, ...]] = set()
    benign_cycles: list[str] = []
    for cycle in cycles:
        key = tuple(cycle)
        if key in seen_cycles:
            continue
        seen_cycles.add(key)
        chain = " → ".join(cycle)
        risky_msg: str | None = None
        for idx in range(len(cycle) - 1):
            consumer = cycle[idx]
            source = cycle[idx + 1]
            if consumer not in scan_by_rel or consumer not in local_import_names:
                continue
            body = scan_by_rel[consumer]
            imported_specs = local_import_names[consumer]
            names: set[str] = set()
            for spec, imported in imported_specs.items():
                target = _resolve_local_target(consumer, spec, known_paths)
                if target == source:
                    names |= imported
            hits = _top_level_name_uses(body, names)
            if hits:
                joined = "、".join(hits[:4])
                risky_msg = (
                    f"本地模块存在循环依赖（{chain}），且 {consumer} 在模块顶层读取了从 {source} 导入的 {joined}："
                    "Remotion 打包后运行时会报 Cannot access '...' before initialization。"
                    "请把 THEME/共用常量挪到独立 theme.ts（`import { makeMotionTheme } from './motion-kit'`），"
                    "Root.tsx 与所有 scene 都从 './theme' 导入，scene 不要反向 import Root.tsx"
                )
                break
        if risky_msg:
            errors.append(risky_msg)
        else:
            benign_cycles.append(chain)
    if benign_cycles:
        preview = "；".join(benign_cycles[:3])
        more = f" 等 {len(benign_cycles)} 组" if len(benign_cycles) > 3 else ""
        warn(
            f"检测到本地模块循环依赖（{preview}{more}）：当前没有发现顶层读取，但若场景在模块顶层使用 "
            "Root.tsx 导出的 THEME/常量，会报 Cannot access before initialization；"
            "建议把 THEME 移到独立 theme.ts，各 scene 从 './theme' 导入"
        )

    if root_item is not None:
        raw_root_body = next((body for rel, body in items if Path(rel).name == "Root.tsx"), root_item[1])
        if len(raw_root_body.encode("utf-8")) > 28_000:
            warn("Root.tsx 单文件超过 28KB：宣传片/讲解片建议拆成 Root.tsx + kit/motion-kit + scene_*.tsx，用 project 句柄逐场改")
    if len(items) <= 2:
        long_duration = re.compile(r"durationInFrames\s*=\s*\{\s*(\d{3,})\s*\}")
        for _, body in scan_items:
            match = long_duration.search(body)
            if match and int(match.group(1)) >= 240:
                warn("项目只有少量源码文件且时长较长：多场景宣传片建议用多文件工程（Root/kit/scene_*.tsx）")
                break

    # R119：对照 R115 长片标准补两条软提示（不拦渲染）
    max_duration = _estimate_max_duration(scan_items)
    uses_kit = any("motion-kit" in body for _, body in scan_items)
    uses_sequence = any("<Sequence" in body for _, body in scan_items)
    business_files = [
        rel for rel, _ in items
        if "motion-kit" not in rel and Path(rel).name not in ("Root.tsx", "kit.tsx", "theme.ts")
    ]
    if max_duration >= 480 and len(business_files) < 3:
        warn(
            "长片（≥20 秒）业务源码不足 3 个场景文件：对照 R115 宣传片标准，按旁白拆成 5–9 个 scene_*.tsx，"
            "让每场各有主视觉与信息层级，而不是一两个文件里堆卡片"
        )

    img_count = sum(len(re.findall(r"<Img\b", body)) for _, body in scan_items)
    if img_count >= 4 and max_duration >= 240 and not uses_kit and not uses_sequence:
        warn(
            f"检测到 {img_count} 处 <Img> 静态图片且没有动态图形组件/分场：宣传片与讲解片应以矢量动态图形、"
            "数据动画与分层叙事为主，避免图片轮播；实拍/素材混剪可忽略"
        )

    # R120：Agent 真实首跑暴露出的三个质量缺口 → 多场景长片硬门禁
    # （1）自写简化 kit.tsx 绕开 motion-kit，画面只剩背景+淡入；（2）只 import 基础原语；
    # （3）每场首尾各自淡到 0 且 Sequence 不重叠 → 转场全黑空帧；揭示节拍全挤在开场 1.5 秒。
    root_scan_all = next((body for rel, body in scan_items if Path(rel).name == "Root.tsx"), "")
    uses_scene_track_top = "SceneTrack" in root_scan_all or "sceneTrackDuration" in root_scan_all
    is_long_film = max_duration >= 480 or (uses_scene_track_top and len(business_files) >= 3)
    if is_long_film and len(business_files) >= 3:
        builtin_import_re = re.compile(
            r"""from\s+['"](?:\./|\.\./)*(?:motion-kit)(?:/[^'"]+)?['"]"""
        )
        # 只看业务源码（Root + scene/kit），排除注入的 motion-kit 库自身文件
        # （它内部有 `export * from './motion-kit/index'`，不能算“业务代码在用组件”）。
        business_scan = [(rel, body) for rel, body in scan_items if "motion-kit" not in rel]
        imports_builtin_kit = any(builtin_import_re.search(body) for _, body in business_scan)
        rich_names = (
            "HeroLockup", "Watermark", "ChapterHeader", "CodeWindow", "FloatingTags",
            "ShowcaseColumns", "StepFlow", "FeatureGrid", "StatBoard", "RadialDots",
            "LineChart", "BarCompare", "EndCTA",
        )
        rich_used = [
            name for name in rich_names
            if any(re.search(rf"\b{name}\b", body) for _, body in business_scan)
        ]
        scene_scan = [(rel, body) for rel, body in business_scan if Path(rel).name != "Root.tsx"]
        uses_stage = any("SceneStage" in body for _, body in scene_scan)
        scene_bytes = sum(len(body.encode("utf-8")) for _, body in scene_scan)
        if not imports_builtin_kit:
            errors.append(
                "多场景长片没有复用内置 motion-kit：首次建项请传 kit=True，"
                "在场景里 `import { HeroLockup, ChapterHeader, CodeWindow, FloatingTags, "
                "ShowcaseColumns, StepFlow, FeatureGrid, StatBoard, RadialDots, LineChart, "
                "BarCompare, EndCTA, SceneTrack, Backdrop, TopChrome, ProgressBar, Reveal } from './motion-kit'`；"
                "不要自写只有背景+淡入的简化 kit.tsx，否则画面会退化成静态卡片"
            )
        elif len(rich_used) < 3:
            used_note = "、".join(rich_used) if rich_used else "无"
            # R126：真实 Agent 会先用 SceneStage + 自写分层场景（SVG/卡片/数据面板）搭出整片，
            # 只用了 0–2 个内置富组件。只要场景确实有体量、有 SceneStage 安全区，这不应拦渲染，
            # 否则首跑必被预检打回、被迫补组件重交；改为提示，仍然拦住“只有基础壳/极薄场景”。
            if scene_bytes >= 3000:
                stage_note = "已使用 SceneStage" if uses_stage else "未检测到 SceneStage，建议用 SceneStage 留安全区"
                warnings.append(
                    f"多场景长片只用了 {len(rich_used)} 种内置场景构图组件（已识别：{used_note}；"
                    f"业务场景源码 {scene_bytes} 字节，{stage_note}）：可以渲染；"
                    "若想让画面层次更接近基准片，可把其中几场换成 HeroLockup/ChapterHeader/CodeWindow/"
                    "ShowcaseColumns/StepFlow/FeatureGrid/StatBoard/EndCTA 等内置构图"
                )
            else:
                errors.append(
                    f"多场景长片只用了 motion-kit 基础壳（已识别场景组件：{used_note}，共 {len(rich_used)} 种）："
                    "整片请至少选 3 种场景构图组件做分层叙事（HeroLockup 开场/片尾、ChapterHeader 章节头、"
                    "CodeWindow 代码窗、FloatingTags 漂浮标签、ShowcaseColumns 多列逐条揭示与全亮、StepFlow 阶梯流程、"
                    "FeatureGrid 卖点网格、StatBoard 数据卡、RadialDots 环形点阵、LineChart 折线、EndCTA 收尾），"
                    "单场用 SceneStage 包住 ChapterHeader + 1 个主构图即可，"
                    "不要整片只用 Reveal 淡入或自写简化组件"
                )
        else:
            uses_padding = any(
                re.search(r"\bpadding(?:Top|Bottom|Left|Right|Inline|Block)?\s*[:=]", body)
                or re.search(r"\b(?:margin|inset)\s*[:=]", body)
                for _, body in scene_scan
            )
            if not uses_stage and not uses_padding:
                warnings.append(
                    "场景文件用了 motion-kit 富组件，但既没有 SceneStage 也没有任何 padding/margin 安全区："
                    "内置场景组件是流式块，直接放进 AbsoluteFill 会从 (0,0) 开始排，"
                    "导致贴左上角、标题撞顶栏、卡片左侧被裁、下半屏空白。"
                    "请把每个场景最外层改成 `<SceneStage theme={theme}>…</SceneStage>`（从 './motion-kit' 导入），"
                    "单场只放 ChapterHeader + 1 个主构图，再按旁白节奏揭示"
                )

        # 转场黑场：Root.tsx 里 3 个以上数字字面量 <Sequence> 首尾不重叠，且没用 SceneTrack
        root_scan = next((body for rel, body in scan_items if Path(rel).name == "Root.tsx"), "")
        uses_scene_track = "SceneTrack" in root_scan
        seq_spans = [
            (int(m.group(1)), int(m.group(1)) + int(m.group(2)))
            for m in re.finditer(
                r"<Sequence[^>]*\bfrom=\{\s*(\d+)\s*\}[^>]*\bdurationInFrames=\{\s*(\d+)\s*\}",
                root_scan,
            )
        ]
        # 也兼容 durationInFrames 写在 from 前面的情况
        if not seq_spans:
            seq_spans = [
                (int(m.group(2)), int(m.group(2)) + int(m.group(1)))
                for m in re.finditer(
                    r"<Sequence[^>]*\bdurationInFrames=\{\s*(\d+)\s*\}[^>]*\bfrom=\{\s*(\d+)\s*\}",
                    root_scan,
                )
            ]
        seq_spans.sort()
        if len(seq_spans) >= 3 and not uses_scene_track:
            gaps = [
                seq_spans[i + 1][0] - seq_spans[i][1]
                for i in range(len(seq_spans) - 1)
                if seq_spans[i + 1][0] >= seq_spans[i][1]
            ]
            if gaps:
                errors.append(
                    f"Root.tsx 里有 {len(gaps)} 处相邻场景首尾不重叠且未用 SceneTrack："
                    "若每场各自淡出到 0 再淡入，转场会出现全黑空帧。"
                    "请把场景数组交给 motion-kit 的 SceneTrack（自动重叠 10 帧做真交叉淡化），"
                    "总帧数用 sceneTrackDuration(scenes, 10)；Root 只保留 "
                    "`<SceneTrack scenes={SCENES} fade={10} />` 和 `<ProgressBar />`"
                )

        # 节拍：业务场景里显式写出的 delay 全部落在开头 ~70 帧（30fps 2.3 秒）内，
        # 且没有任何其他延迟调度（interpolate 起点 / Sequence from / bulletSchedule / activeSchedule / allActiveAt /
        # frame 比较）证明后半段仍有动作。R126：旧规则只看 delay 字面量，会把用 interpolate 调度的成片误杀。
        delays: list[int] = []
        schedule_points: list[int] = []
        for rel, body in scan_items:
            if "motion-kit" in rel or Path(rel).name in ("Root.tsx", "kit.tsx", "theme.ts", "motion-kit.tsx"):
                continue
            delays.extend(int(v) for v in re.findall(r"\bdelay\s*[:=]\s*\{?\s*(\d+)\s*\}?", body))
            schedule_points.extend(
                int(v) for v in re.findall(r"interpolate\s*\(\s*[\w.$]+\s*,\s*\[\s*(\d+)", body)
            )
            schedule_points.extend(
                int(v) for v in re.findall(r"\b[A-Za-z_]\w*\s*\(\s*(?:frame|f)\s*,\s*(\d+)", body)
            )
            schedule_points.extend(
                int(v) for v in re.findall(r"<Sequence[^>]*\bfrom=\{\s*(\d+)", body)
            )
            for arr in re.findall(
                r"(?:bulletSchedule|activeSchedule|allActiveAt|schedule)\s*[:=]\s*\{?\s*(\[[^\]]+\]|\d+)",
                body,
            ):
                schedule_points.extend(int(float(x)) for x in re.findall(r"\d+(?:\.\d+)?", arr))
            schedule_points.extend(
                int(v) for v in re.findall(r"\ballActiveAt\s*=\s*\{\s*(\d+)", body)
            )
            schedule_points.extend(
                int(v) for v in re.findall(r"\b(?:frame|f)\s*(?:>=|>)\s*(\d+)", body)
            )
        late_schedule = [p for p in schedule_points if p > 70]
        if delays and max(delays) <= 70 and not late_schedule:
            errors.append(
                f"场景揭示节拍全部挤在开头约 {max(delays)} 帧内（显式 delay 最大 {max(delays)}，"
                "也未发现 interpolate/Sequence/bulletSchedule/activeSchedule/allActiveAt 等延后调度）："
                "出场后画面会长时间定格。请把每场 2–4 个信息层分散到场景时长的 15%–75%："
                "开头主标题/主视觉 → 三分之一处图形或副标 → 旁白每提到一个要点就亮一条"
                "（ShowcaseColumns 的 bulletSchedule / activeSchedule / allActiveAt，或按秒数换算的 delay），"
                "末尾再全亮/定版，让旁白后半段仍有画面动作"
            )

    # 节拍：主构图组件不能晚于 ~2 秒才入场（前 60 帧只剩标题＝空等画面）。
    # R126：真实成片（如 9915de）使用 SceneStage 并在 84–96 帧让主构图入场，画面层次完整、
    # 成片成功；该规则只作为提示，不再拦住使用 SceneStage 的工程；没有 SceneStage 的裸排场景仍报错。
    scene_has_layout_guard_any = any(
        "SceneStage" in body
        or re.search(r"\bpadding(?:Top|Bottom|Left|Right|Inline|Block)?\s*[:=]", body)
        or re.search(r"\b(?:margin|inset)\s*[:=]", body)
        for rel, body in scan_items
        if "motion-kit" not in rel and Path(rel).name not in ("Root.tsx", "kit.tsx", "theme.ts", "motion-kit.tsx")
    )
    for rel, body in scan_items:
        if "motion-kit" in rel or Path(rel).name in ("Root.tsx", "kit.tsx", "theme.ts", "motion-kit.tsx"):
            continue
        for m in re.finditer(
            r"<(FeatureGrid|StatBoard|StepFlow|ShowcaseColumns|CodeWindow|EndCTA|HeroLockup)\b[^>]*?\bdelay\s*=\s*\{\s*(\d+)\s*\}",
            body,
            re.S,
        ):
            component, value = m.group(1), int(m.group(2))
            if value > 60:
                message = (
                    f"{Path(rel).name} 的主构图 <{component}> 到第 {value} 帧（{value / 30:.1f} 秒）才入场："
                    "前面只剩标题、画面空等太久。建议主构图 delay 控制在 30 帧内（≤1 秒）进场，"
                    "把后续信息层交给组件内部的 stagger / bulletSchedule / activeSchedule / allActiveAt，"
                    "让旁白前段就有图形可看"
                )
                if scene_has_layout_guard_any:
                    warnings.append(message)
                else:
                    errors.append(message)

    return {"errors": errors, "warnings": warnings}


__all__ = ["preflight_files"]