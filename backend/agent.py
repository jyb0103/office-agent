"""Agent 装配：唯一的"内核"入口（计划书代码 5-3 的轻量实现）。

装配内容：
1. 工具：导入 tools 各模块触发装饰器注册，打印已注册工具；
2. 审批：APPROVAL_RULES 与工具 risk 求交集，得到需审批工具集合；
3. 子智能体：subagents.registry（1 实现 + 2 占位声明）；
4. 提示词：prompts/system.md 版本化加载（读取首行 HTML 注释里的 version）；
5. 技能：skills/*/SKILL.md 启动加载并打印；
6. 模型：默认 mock；MODEL_PROVIDER=openai + Key 时用 OpenAI 兼容接口，失败自动降级。

真实 deepagents 适配位见 engine/llm.py 末尾注释：切换时只替换 engine/pipeline.py 的执行体，
事件协议、工具注册表与 main.py 均不变。
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

from .config import Settings
from .connectors.base import MailConnector, build_mail_connector
from .engine.llm import LLMClient
from .store.repo import Repo
from .subagents.registry import SUBAGENTS, load_subagents
from .tools.registry import (
    TOOLS,
    ToolContext,
    approval_tools,
    get_tool,
    registry_snapshot,
    tool_names,
)

logger = logging.getLogger("oav.agent")

BACKEND_DIR = Path(__file__).resolve().parent
PROMPTS_DIR = BACKEND_DIR / "prompts"
SKILLS_DIR = BACKEND_DIR / "skills"


def load_prompt(name: str = "system.md") -> tuple[str, str]:
    """加载版本化提示词，返回 (正文, 版本)。文件首行注释：<!-- version: 1.0.0 -->"""
    path = PROMPTS_DIR / name
    if not path.exists():
        logger.warning("提示词文件不存在：%s", path)
        return "", "0"
    raw = path.read_text(encoding="utf-8")
    match = re.search(r"version:\s*([\w.\-]+)", raw[:200])
    version = match.group(1) if match else "0"
    body = re.sub(r"^\s*<!--.*?-->\s*", "", raw, count=1, flags=re.S).strip()
    logger.info("已加载提示词 %s（version=%s，%d 字）", name, version, len(body))
    return body, version


def load_skills() -> dict[str, str]:
    """扫描 skills/*/SKILL.md，返回 {技能名: 内容}。启动日志证明扩展点可用。"""
    skills: dict[str, str] = {}
    if not SKILLS_DIR.exists():
        logger.warning("技能目录不存在：%s", SKILLS_DIR)
        return skills
    for skill_file in sorted(SKILLS_DIR.glob("*/SKILL.md")):
        content = skill_file.read_text(encoding="utf-8")
        skills[skill_file.parent.name] = content
        logger.info("已加载技能 %s（%d 字）", skill_file.parent.name, len(content))
    return skills


@dataclass
class AgentRuntime:
    settings: Settings
    repo: Repo
    prompt: str
    prompt_version: str
    tools: list[str]
    approval_tools: list[str]
    subagents: list[dict] = field(default_factory=list)
    skills: dict[str, str] = field(default_factory=dict)
    llm: LLMClient | None = None
    mail_connector: MailConnector | None = None

    # 运行时降级标记：真实模型调用失败后置 True（health/degraded 用）
    degraded: bool = False

    @property
    def mode(self) -> str:
        if self.settings.real_model_configured and not self.degraded:
            return "real"
        return "mock"

    @property
    def model_name(self) -> str:
        if self.mode != "real" or self.llm is None:
            return "mock-scripted"
        return self.llm.model_name

    def new_context(
        self,
        thread_id: str,
        run_id: str,
        trace_id: str = "",
        uploads: list[dict] | None = None,
    ) -> ToolContext:
        from .utils import now_iso

        return ToolContext(
            thread_id=thread_id,
            run_id=run_id,
            repo=self.repo,
            settings=self.settings,
            trace_id=trace_id,
            started_at=now_iso(),
            mode=self.mode,
            uploads=list(uploads or []),
            mail_connector=self.mail_connector,
        )

    def tool_schema(self) -> list[dict]:
        return registry_snapshot()

    def health(self) -> dict:
        return {
            "status": "ok",
            "mode": self.mode,
            "model": self.model_name,
            "version": self.settings.version,
            "mock": self.mode == "mock",
            "degraded": self.degraded,
            "tools": len(self.tools),
            "subagents": len(self.subagents),
            "skills": sorted(self.skills),
            "prompt_version": self.prompt_version,
        }


def build_agent(settings: Settings, repo: Repo) -> AgentRuntime:
    """装配并返回运行时；main.py 在 lifespan 里调用一次。"""
    # 1) 工具：导入即注册（新增工具文件后在这里加一行 import 即可）
    from .tools import doc_tools, file_tools, mail_tools, todo_tools  # noqa: F401

    # 2) 子智能体
    subagent_list = load_subagents()

    # 3) 提示词 + 技能
    prompt, prompt_version = load_prompt()
    skills = load_skills()

    # 4) 模型 / 连接器
    llm = LLMClient(settings)
    mail_connector = build_mail_connector(settings)

    # 5) 审批集合 = 注册表 risk=high ∩ APPROVAL_RULES
    approval_list = approval_tools(settings.approval_tools)

    agent = AgentRuntime(
        settings=settings,
        repo=repo,
        prompt=prompt,
        prompt_version=prompt_version,
        tools=tool_names(),
        approval_tools=approval_list,
        subagents=subagent_list,
        skills=skills,
        llm=llm,
        mail_connector=mail_connector,
    )

    logger.info(
        "已注册工具（%d）：%s", len(agent.tools), ", ".join(agent.tools)
    )
    logger.info("审批工具：%s", ", ".join(agent.approval_tools) or "（无）")
    logger.info(
        "模型模式：%s（provider=%s, model=%s）",
        agent.mode,
        settings.model_provider,
        llm.model_name,
    )
    return agent


# 扩展点提示：新增工具不需要改这里
# ---------------------------------------------------------------------------
# tools/echo_tools.py:
#   from .registry import tool
#   @tool("echo.demo", "回显文本", risk="low")
#   def echo(ctx, text: str) -> dict:
#       return {"text": text, "_summary": f"回显 {len(text)} 字"}
# 然后在 build_agent 的导入行加上 echo_tools 即可，主流程零改动。
