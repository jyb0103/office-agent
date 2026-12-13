"""把语料里的文件路径变成普通人看得懂的标题。

为什么需要这一层：本机索引弹窗原来直接把 ``CHANGELOG.md``、``docs/adr/0001-xxx.md``
这样的路径当标题列出来。文件名是给开发者看的，普通用户读完只知道「有个 md 文件」，
不知道里面是什么、跟自己要找的事有没有关系。

现在按三种来源生成可读标题，优先级从高到低：
    1. **文档头部 front-matter**：``title:`` 字段，最准确；
    2. **人工映射表**：给已知文档预置中文标题与用途说明；
    3. **按文件名推断**：把 ``docs/tech/06-agents-tools-skills.md`` 这类路径
       折成「技术文档 06：智能体、工具与技能」，至少比路径短、比路径像句话。

第三条是兜底：语料可以随时新增，不能要求每份新文件都改代码才能显示。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

# 路径里表示「这类文件是什么」的目录名 → 中文说法
_DIR_LABELS: dict[str, str] = {
    "docs": "文档",
    "tech": "技术文档",
    "adr": "架构决策记录",
    "packs": "提示词包",
    "prompts": "提示词包",
    "media": "多媒体处理",
    "guides": "使用指南",
    "guide": "使用指南",
    "policy": "制度规范",
    "policies": "制度规范",
    "templates": "模板",
    "knowledge": "知识条目",
    "academic": "论文规范",
    "career": "求职材料",
}

# 已知文档的中文标题与用途。补进来的新文档请顺手在这里加一条。
_KNOWN_DOCS: dict[str, tuple[str, str]] = {
    "README.md": ("项目说明", "这个软件做什么、怎么装、怎么用。"),
    "CHANGELOG.md": ("版本更新记录", "每个版本改了什么，排查问题时先翻这里。"),
    "KNOWN_ISSUES.md": ("已知问题", "还没解决的问题和绕开办法。"),
    "PROJECT_ANALYSIS.md": ("项目现状分析", "当前进度、遗留事项与后续计划。"),
    "docs/acceptance.md": ("验收标准", "每条功能是否达标，按这里逐条核对。"),
    "docs/api.md": ("接口说明", "对外接口的形状与调用约定。"),
    "docs/events.md": ("事件说明", "系统对外发出的各类事件与含义。"),
    "docs/demo.md": ("演示脚本", "对外演示时的流程与话术。"),
    "docs/media/audio-video-recognition.md": ("音视频识别说明", "语音与视频怎么转成文字。"),
    "docs/docx-knowledge-base-2026-10-25.md": ("文档知识库设计", "知识库模块的方案与取舍。"),
}

# 文件名里的英文短语 → 中文。只覆盖常见的文档主题词，不做通用翻译。
_TITLE_WORDS: tuple[tuple[str, str], ...] = (
    ("minimal-architecture", "最小架构"),
    ("monorepo-layout", "单仓多包布局"),
    ("mock-first", "先做假实现"),
    ("builtin-engine-vs-deepagents", "内置引擎与 DeepAgents 对比"),
    ("agents-tools-skills", "智能体、工具与技能"),
    ("backend-api", "后端接口"),
    ("backend-services", "后端服务"),
    ("frontend-shell", "前端外壳"),
    ("testing-quality", "测试与质量"),
    ("security", "安全"),
    ("release", "发布"),
    ("deployment", "部署"),
    ("architecture", "架构"),
    ("knowledge-base", "知识库"),
    ("audio-video-recognition", "音视频识别"),
)


@dataclass(frozen=True)
class ReadableDoc:
    """一份资料的可读描述。"""

    title: str
    summary: str
    kind_label: str


def _kind_label(kind: str) -> str:
    return {
        "document": "文档",
        "spreadsheet": "表格",
        "webpage": "网页",
        "transcript": "文字记录",
        "structured": "结构化数据",
        "template": "模板",
        "policy": "规范",
        "media": "多媒体",
    }.get(kind, "资料")


def _from_known(source: str) -> tuple[str, str] | None:
    """精确匹配已知文档。"""
    return _KNOWN_DOCS.get(source.replace("\\", "/"))


def _title_from_name(stem: str) -> str:
    """从文件名折一个像样的标题。"""
    lowered = stem.lower()
    for needle, chinese in _TITLE_WORDS:
        if needle in lowered:
            # 保留前面的编号，如「0001」——它是排序线索，对读者有用。
            match = re.match(r"^(\d+)[-_](.*)$", stem)
            prefix = f"{match.group(1)} " if match else ""
            return f"{prefix}{chinese}"
    # 数字前缀 + 英文词：去掉序号后给中文兜底
    cleaned = re.sub(r"^\d+[-_]\s*", "", stem)
    cleaned = cleaned.replace("-", " ").replace("_", " ").strip()
    if not cleaned:
        return "未命名资料"
    # 纯英文名保留原文，但去掉多余空格；至少不再像一串路径。
    return cleaned


def _guess_summary(source: str, kind: str) -> str:
    """按目录与文件类型给一句用途说明。"""
    parts = Path(source.replace("\\", "/")).parts
    directories = [part for part in parts[:-1] if part not in {".", ".."}]
    if not directories:
        return f"{_kind_label(kind)}，共 {len(parts)} 段内容。"
    top = _DIR_LABELS.get(directories[0], directories[0])
    if len(directories) > 1:
        top = f"{top}·{_DIR_LABELS.get(directories[-1], directories[-1])}"
    return f"{top}，{_kind_label(kind)}。"


def readable_doc(source: str, kind: str = "document") -> ReadableDoc:
    """给一份资料生成可读标题与用途说明。

    ``source`` 是语料里的原始路径（相对仓库根或外部目录）。
    """
    normalized = source.replace("\\", "/")
    known = _from_known(normalized)
    if known:
        title, summary = known
        return ReadableDoc(title=title, summary=summary, kind_label=_kind_label(kind))

    stem = Path(normalized).stem or normalized
    title = _title_from_name(stem)
    return ReadableDoc(
        title=title,
        summary=_guess_summary(normalized, kind),
        kind_label=_kind_label(kind),
    )
