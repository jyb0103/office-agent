"""把 GitHub 上的开源 Agent Skill 同步进本项目技能体系。

为什么要有这层改造，而不是直接把仓库 clone 下来：
开源技能是给「有终端、能跑 npx」的 agent 写的。本项目里：
- agent 的代码沙箱禁掉了 subprocess，跑不了 npx / npm；
- 技能正文会全量进 system prompt，原文有 50KB，直接塞会挤爆上下文；
- 参考文件（REFERENCE.md）不会被自动加载，链接过去等于没接上。

所以这里做四件事：
1. 按白名单挑技能（丢掉与本项目无关的：license / upgrade / saas）；
2. frontmatter 补中文触发词、分类、图标；
3. 正文里的命令行调用改写成本项目的工具调用；
4. 精选参考文件**合并进正文**，让 agent 真的读得到。

用法：
    python backend/scripts/sync_remotion_skills.py            # 同步到技能库目录
    python backend/scripts/sync_remotion_skills.py --check    # 只检查不落盘
"""

from __future__ import annotations

import argparse
import io
import re
import shutil
import sys
import tarfile
import urllib.request
from pathlib import Path
from typing import Any

# 脚本在 backend/scripts/ 下，运行时 sys.path[0] 是脚本目录，找不到仓库根的包。
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from backend.app.services.skill_importer import rewrite_commands  # noqa: E402

#: 技能库目录（只列不加载，装了才进提示词）。
CATALOG_DIR = Path(__file__).resolve().parents[1] / "app" / "skills_catalog"

#: 源码仓库。
REPO = "remotion-dev/skills"
BRANCH = "main"
TARBALL = f"https://codeload.github.com/{REPO}/tar.gz/refs/heads/{BRANCH}"

#: 同步源里的技能目录 → 本项目技能名（一个源可拆成多个本项目技能）。
#: 故意不收 license（商业授权）、upgrade（升级 Remotion）、saas（做 SaaS 产品）——
#: 这三个对「用这个 agent 做办公文档/视频」的终端用户没有意义。
#:
#: 为什么要拆：源技能 `remotion-markup` 一个就 40KB，合并后单技能过大，
#: 装进 system prompt 会挤掉别的上下文。拆成「时序 / 转场 / 效果 / 剪辑 /
#: 合成结构 / 音画」几个专项，用户按需要装哪一个。
SKILL_MAP: dict[str, list[str]] = {
    "remotion-best-practices": ["remotion-guide"],
    "remotion-create": ["remotion-compose"],
    "remotion-markup": [
        "remotion-timing",
        "remotion-transitions",
        "remotion-effects",
        "remotion-video-editing",
        "remotion-composition",
        "remotion-audio",
    ],
    "remotion-render": ["remotion-export", "remotion-timeline-export"],
    "remotion-captions": ["remotion-subtitle", "remotion-subtitle-transcribe"],
    "remotion-interactivity": ["remotion-timeline"],
    "remotion-elements": ["remotion-components"],
    "remotion-maps": ["remotion-map"],
    "remotion-multimedia": ["remotion-media-utils"],
    "remotion-studio": ["remotion-preview"],
    "remotion-docs": ["remotion-reference"],
}

#: 每个技能的展示信息：中文标题、分类、图标、触发词。
META: dict[str, dict[str, Any]] = {
    "remotion-guide": {
        "title": "Remotion 视频总纲",
        "triggers": ["视频", "动画", "动效", "短片", "合成", "渲染视频", "做视频", "片子"],
        "desc": "用 Remotion 做视频的总入口：怎么写合成、怎么排版、怎么渲染导出。",
    },
    "remotion-compose": {
        "title": "Remotion 写合成",
        "triggers": ["写合成", "建合成", "搭项目", "新建视频", "视频结构", "场景"],
        "desc": "新建 Remotion 合成：项目结构、Composition 注册、视频专用排版规则。",
    },
    "remotion-timing": {
        "title": "Remotion 时序与编排",
        "triggers": ["时序", "编排", "关键帧", "缓动", "出场", "入场", "先后顺序"],
        "desc": "Remotion 动画的时序：帧与秒的换算、spring 缓动、序列编排与参数化。",
    },
    "remotion-transitions": {
        "title": "Remotion 转场",
        "triggers": ["转场", "过渡", "淡入淡出", "镜头切换", "衔接"],
        "desc": "Remotion 场景之间的转场：淡入淡出、滑动、缩放等过渡的写法。",
    },
    "remotion-effects": {
        "title": "Remotion 视觉效果",
        "triggers": ["视觉效果", "光效", "漏光", "模糊", "滤镜", "阴影", "噪点"],
        "desc": "Remotion 的视觉特效：漏光、模糊、噪点、阴影等常见效果的做法。",
    },
    "remotion-video-editing": {
        "title": "Remotion 视频剪辑",
        "triggers": ["视频剪辑", "剪片段", "多场景", "拼接视频", "分镜"],
        "desc": "把多个视频或音频片段剪成一条时间线：裁剪、拼接、每段独立可控。",
    },
    "remotion-composition": {
        "title": "Remotion 合成结构",
        "triggers": ["合成结构", "组件结构", "图片素材", "字幕高亮", "嵌套合成"],
        "desc": "Remotion 合成的组织方式：嵌套合成、图片与文字素材的处理。",
    },
    "remotion-audio": {
        "title": "Remotion 音画",
        "triggers": ["音频", "配乐", "背景音乐", "动图", "gif", "lottie", "音量"],
        "desc": "Remotion 里的声音与动图：背景音乐、音量控制、GIF 与 Lottie 动画。",
    },
    "remotion-export": {
        "title": "Remotion 渲染导出",
        "triggers": ["渲染", "导出", "输出视频", "出片", "透明背景"],
        "desc": "把合成渲染成 mp4 或带透明通道的视频。",
    },
    "remotion-timeline-export": {
        "title": "Remotion 导出可编辑时间线",
        "triggers": ["可编辑时间线", "达芬奇", "pr premiere", "继续剪", "时间线导出"],
        "desc": "导出 OpenTimelineIO 时间线，让片子能在达芬奇或 Premiere 里继续剪。",
    },
    "remotion-subtitle": {
        "title": "Remotion 字幕显示",
        "triggers": ["字幕", "字幕条", "srt", "字幕高亮", "导入字幕"],
        "desc": "视频字幕：导入 SRT、显示字幕与逐字高亮。",
    },
    "remotion-subtitle-transcribe": {
        "title": "Remotion 字幕转写",
        "triggers": ["字幕转写", "语音转字幕", "自动字幕", "转写字幕"],
        "desc": "把视频音轨转写成字幕数据（transcribe captions）。",
    },
    "remotion-components": {
        "title": "Remotion 现成组件",
        "triggers": ["现成组件", "组件库", "元素库", "标题条", "下三分之一"],
        "desc": "用 Elements 组件库里的现成视频组件（下三分之一、标题、图表等）。",
    },
    "remotion-timeline": {
        "title": "Remotion 时间线结构",
        "triggers": ["时间线结构", "分镜编排", "可编辑结构", "片段串联"],
        "desc": "把视频结构写成可单独调整的时间线，每段独立可控。",
    },
    "remotion-map": {
        "title": "Remotion 地图动画",
        "triggers": ["地图动画", "路线动画", "地理", "轨迹", "飞行"],
        "desc": "地图与地理动画：静态底图、路线动画、标记、镜头跟随。",
    },
    "remotion-media-utils": {
        "title": "Remotion 媒体处理",
        "triggers": ["媒体信息", "视频信息", "音频时长", "裁剪素材"],
        "desc": "浏览器里读写音视频：取时长、尺寸、元数据，裁剪与拼接素材。",
    },
    "remotion-preview": {
        "title": "Remotion 预览",
        "triggers": ["预览视频", "看效果", "先看一版", "静帧预览"],
        "desc": "没有 Studio 时怎么预览：用静帧渲染先看画面，再渲完整视频。",
    },
    "remotion-reference": {
        "title": "Remotion 官方文档",
        "triggers": ["查文档", "remotion 文档", "api 查询", "官方参考"],
        "desc": "查 Remotion 官方文档与 API 签名（props、组件参数、包用法）。",
    },
}

#: 精选要合并进正文的参考文件（路径相对**该技能自己的目录**）。
#: 合并而不是留链接，是因为本项目只把 SKILL.md 的正文送进提示词，
#: REFERENCE.md 里的东西 agent 根本读不到。
MERGE_FILES: dict[str, list[str]] = {
    # 总纲本身就是路由表，子技能各自单独装，这里不再重复合并一遍。
    "remotion-guide": [],
    "remotion-compose": ["video-layout.md", "tailwind.md"],
    "remotion-timing": ["timing.md", "timing-props.md", "sequencing.md", "parameters.md"],
    "remotion-transitions": ["transitions.md"],
    "remotion-effects": ["effects.md"],
    "remotion-video-editing": ["video-editing.md", "multi-scene-video.md"],
    "remotion-composition": ["compositions.md", "images.md", "text-highlights.md"],
    "remotion-audio": ["audio.md", "gifs.md", "lottie.md"],
    "remotion-export": ["transparent-videos.md"],
    "remotion-timeline-export": ["opentimeline.md"],
    "remotion-subtitle": ["display-captions.md", "import-srt-captions.md"],
    "remotion-subtitle-transcribe": ["transcribe-captions.md"],
    "remotion-timeline": ["timeline-structure.md", "inline-effects.md"],
    "remotion-components": [],
    "remotion-map": [],
    "remotion-media-utils": [],
    "remotion-preview": [],
    "remotion-reference": [],
}

#: 拆出来的技能用简短引言替代源正文。
#:
#: 源 `remotion-markup/SKILL.md` 有 14KB，是 Remotion 动画的总纲式最佳实践。
#: 六个专项技能都把它抄一遍 = 同一段文字在提示词里出现六次，白占位置。
#: 所以只有总纲技能保留完整源正文，专项技能只带自己的参考细则。
INTROS: dict[str, str] = {
    "remotion-timing": """Remotion 的动画时序：帧与秒怎么换算、spring 缓动怎么用、
多个元素的先后顺序怎么编排、参数怎么传给合成。细则见下方参考。

写动画前先确认三件事：
1. 时长用帧（durationInFrames）还是秒（durationInSeconds）——`durationInFrames` 更可控；
2. 每段的起止帧用 `useCurrentFrame()` 推，不要写死时间戳；
3. 动画曲线用 `spring()`（自然）还是 `interpolate()`（精确控制）。

细则见下方参考。
""",
    "remotion-transitions": """场景之间怎么过渡：淡入淡出、滑动、缩放、遮罩，
以及怎么把转场抽成一个可复用的组件。细则见下方参考。

要点：转场是「两个场景同时在场」的那几帧，别用硬切；转场组件统一接收
`inFrame` / `outFrame` / `duration`，这样改一处就能全局调整。
""",
    "remotion-effects": """漏光、模糊、噪点、阴影、色彩校正这类视觉效果怎么做。
细则见下方参考。

效果优先用 CSS filter 与 blend mode 实现；需要逐帧变化时才上 canvas。
""",
    "remotion-video-editing": """把已有的视频或音频片段剪成一条时间线：
每段独立裁剪、拼接、保留哪一段。细则见下方参考。

要点：每个要被单独编辑的片段，都要给它一个独立的 JSX 节点（不要塞循环里
共用一个节点），否则改不了其中一段。
""",
    "remotion-composition": """合成的组织方式：嵌套合成、图片与文字素材怎么放、
字幕高亮怎么做。细则见下方参考。

要点：长合成拆成多个组件文件，Root.tsx 只负责注册与组合；
素材统一放 `public/` 并用 `staticFile()` 引用。
""",
    "remotion-audio": """背景音乐、音量控制、GIF 与 Lottie 动效。
细则见下方参考。

要点：音频用 `<Audio>` 组件并给 `volume` 回调做淡入淡出；
GIF 与 Lottie 用各自的组件，别当成图片贴。
""",
    "remotion-export": """把合成渲染成 mp4，或者渲染出带透明通道的视频（用于叠在别的画面上）。
细则见下方参考。

要点：普通成片用 `media.render_video`；需要透明背景时在合成里用
`transparent` 的 Composition，并渲染成带 alpha 的格式。
""",
    "remotion-timeline-export": """把合成导出成 OpenTimelineIO 时间线，让片子能在
达芬奇 Resolve 或 Adobe Premiere 里继续剪。细则见下方参考。

要点：这条只在用户明确要「可编辑时间线」时走；普通出片直接渲染 mp4。
""",
    "remotion-subtitle": """字幕怎么显示：导入 SRT、逐字高亮、字幕样式。细则见下方参考。

要点：字幕统一用 JSON 承载（Caption 数组），显示与高亮都从这份 JSON 读，
不要把字幕文本硬编码进组件。
""",
    "remotion-subtitle-transcribe": """把视频音轨转写成字幕数据。细则见下方参考。

要点：转写产出的是 Caption 数组，接给 `remotion-subtitle` 的显示逻辑用。
""",
    "remotion-timeline": """把视频结构写成可单独调整的时间线：每一层的时长与嵌套关系，
以及怎么把内联效果写成可复用的形式。细则见下方参考。

要点：能用 props 参数化的就别写死；能用 data 驱动的就别写死在 JSX 里。
""",
}

EXTRA_SECTIONS: dict[str, str] = {
    "remotion-guide": """
## 本机的视频技能清单

本项目把 Remotion 官方技能拆成了下面这些，按需要装（技能页「视频制作」分类里）：

| 技能 | 什么时候用 |
| --- | --- |
| `remotion-compose` | 新写一个合成：项目结构、Composition 注册、视频排版规则 |
| `remotion-timing` | 动画时序：帧与秒、spring 缓动、先后编排 |
| `remotion-transitions` | 场景之间的转场与过渡 |
| `remotion-effects` | 漏光、模糊、噪点等视觉效果 |
| `remotion-video-editing` | 剪多个片段、拼成一条时间线 |
| `remotion-composition` | 嵌套合成、图片与文字素材 |
| `remotion-audio` | 背景音乐、音量、GIF 与 Lottie |
| `remotion-subtitle` | 导入 SRT、字幕逐字高亮 |
| `remotion-subtitle-transcribe` | 音轨转写成字幕 |
| `remotion-timeline-export` | 导出可在达芬奇/Pr 里继续剪的时间线 |
| `remotion-export` | 渲 mp4、带透明通道的视频 |
| `remotion-components` | 用现成组件库里的标题条、图表等 |
| `remotion-map` | 地图与路线动画 |
| `remotion-preview` | 没有 Studio 时怎么先看画面 |
""",
}

#: 合并进来的参考文件一律标上出处，方便追溯。
MERGE_HEADER = "> 本节摘自 Remotion 官方 Agent Skills（{repo}，Apache-2.0 / MIT）。\n"

#: 本环境说明，插在正文最前面。
ENV_NOTE = """## 本环境的做法（先读这段）

本机没有可交互的 Remotion Studio，agent 的代码沙箱也跑不了外部命令（也不能自己装依赖），
所以官方技能里的命令行一律换成项目自己的工具：

| 官方做法 | 这里怎么做 |
| --- | --- |
| `npx remotion compositions` | `media.list_compositions`（只打包不渲染，秒回） |
| `npx remotion render <id> out.mp4` | `media.render_video`（files 传源码，composition_id 传 id） |
| `npx remotion still` | `media.render_video` 加 `still=True`（出 PNG 静帧） |
| `npx remotion studio` | 没有 Studio，改用 `still=True` 先出一张静帧看画面 |

写合成的基本形状：

- 必须有 `Root.tsx`：里面用 `<Composition>` 注册合成，给出 id、时长、帧率、尺寸。
- `index.ts` 由运行时自动提供（它会 `registerRoot`），**不要自己写**，写了也会被覆盖。
- 其他组件文件按 import 关系一并传给 `files`，例如 `files=[{"path":"Root.tsx","content":"..."},
  {"path":"Card.tsx","content":"..."}]`。
- `media.render_video` 的 `props` 会作为 `inputProps` 传给合成。

一次典型流程：

1. 写 `Root.tsx` 与各组件文件。
2. `media.list_compositions` 确认合成 id、尺寸、帧率（这一步只打包，几秒）。
3. `media.render_video` 出片。想先看画面就加 `still=True` 出静帧。
4. 渲染要几十秒到几分钟，属正常，不要重复触发。

"""


def _log(message: str) -> None:
    print(message, file=sys.stderr)


def download_snapshot(dest: Path) -> Path:
    """下载仓库快照并解包，返回含 skills/ 的根目录。"""
    dest.mkdir(parents=True, exist_ok=True)
    _log(f"下载 {REPO}@{BRANCH} …")
    request = urllib.request.Request(
        TARBALL, headers={"User-Agent": "office-agent-skill-sync"}
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        payload = response.read()
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as archive:
        archive.extractall(dest, filter="data")
    roots = [item for item in dest.iterdir() if item.is_dir()]
    if not roots:
        raise RuntimeError("解包后没找到内容")
    return roots[0]


def build_frontmatter(name: str, meta: dict[str, Any]) -> str:
    triggers = ", ".join(meta["triggers"])
    return (
        "---\n"
        f"name: {name}\n"
        f"title: {meta['title']}\n"
        f"description: {meta['desc']}\n"
        f"triggers: [{triggers}]\n"
        "category: 视频制作\n"
        "icon: video\n"
        "enabled: true\n"
        "---\n\n"
    )


def merge_references(skill_dir: Path, names: list[str]) -> str:
    """把精选参考文件拼成一段，附在正文后面。"""
    chunks: list[str] = []
    for rel in names:
        source = skill_dir / rel
        if not source.exists():
            _log(f"  ! 参考文件缺失，跳过：{rel}")
            continue
        body = source.read_text(encoding="utf-8", errors="replace").strip()
        if not body:
            continue
        # 参考文件里同样可能写着跑不通的命令，一并改写。
        body = rewrite_commands(body)
        chunks.append(
            MERGE_HEADER.format(repo=REPO)
            + f"\n### {Path(rel).name}\n\n"
            + body
            + "\n"
        )
    return "\n".join(chunks)


def sync(check_only: bool = False) -> int:
    snapshot = Path(__file__).resolve().parent / "_skill_cache"
    if snapshot.exists():
        shutil.rmtree(snapshot)
    root = download_snapshot(snapshot)
    skills_root = root / "skills"
    if not skills_root.exists():
        _log(f"仓库里没有 skills 目录：{skills_root}")
        return 1

    written = 0
    for source_name, target_names in SKILL_MAP.items():
        source_dir = skills_root / source_name
        if not source_dir.exists():
            _log(f"! 源技能不存在：{source_name}")
            continue
        skill_md = source_dir / "SKILL.md"
        if not skill_md.exists():
            _log(f"! 源技能没有 SKILL.md：{source_name}")
            continue

        raw = skill_md.read_text(encoding="utf-8", errors="replace")
        source_body = raw.split("---", 2)[2].strip() if raw.startswith("---") else raw.strip()
        source_body = rewrite_commands(source_body)

        for target_name in target_names:
            meta = META.get(target_name)
            if not meta:
                _log(f"! 缺少展示信息：{target_name}")
                continue

            # 各目标技能共用同一份源正文，但引用文件与补充段落不同。
            # 拆出来的专项技能改用简短引言，不重复抄那份 14KB 的总纲。
            body = INTROS.get(target_name, source_body)
            merged = merge_references(source_dir, MERGE_FILES.get(target_name, []))
            extra = EXTRA_SECTIONS.get(target_name, "")
            content = (
                build_frontmatter(target_name, meta)
                + ENV_NOTE
                + body
                + (f"\n{extra}" if extra else "")
            )
            if merged:
                content += "\n---\n\n# 参考细则\n\n" + merged

            target = CATALOG_DIR / target_name
            if check_only:
                _log(f"将写入 {target}（{len(content)} 字符）")
                written += 1
                continue

            if target.exists():
                shutil.rmtree(target)
            target.mkdir(parents=True, exist_ok=True)
            (target / "SKILL.md").write_text(content, encoding="utf-8")
            # 其余附件原样带上（图片、字体说明等），agent 用不上但用户能查。
            for extra_file in source_dir.rglob("*"):
                if extra_file.is_file() and extra_file.name != "SKILL.md":
                    rel = extra_file.relative_to(source_dir)
                    if rel.parts and rel.parts[0] in {"agents", "assets"}:
                        dest = target / rel
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(extra_file, dest)
            _log(f"已写入 {target.name}（{len(content)} 字符）")
            written += 1

    shutil.rmtree(snapshot, ignore_errors=True)
    _log(f"共处理 {written} 个技能")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="同步 GitHub 上的 Remotion Agent Skills")
    parser.add_argument("--check", action="store_true", help="只检查不落盘")
    args = parser.parse_args()
    return sync(check_only=args.check)


if __name__ == "__main__":
    raise SystemExit(main())
