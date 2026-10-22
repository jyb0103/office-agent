"""真实模型可选适配：OpenAI 兼容 /chat/completions（httpx，不引入 heavy 依赖）。

设计原则（计划书 5.7 / 7.4）：
- 默认 mock；只有 MODEL_PROVIDER=openai + OPENAI_API_KEY 且 MOCK_MODE=false 才尝试真实调用；
- 任何异常（无 Key、超时、限流、返回格式异常）都只记 degraded，由管线回落 mock 文案；
- 真实模型只负责"正文措辞"，计划/工具/审批/产物结构仍由确定性管线控制，保证演示稳定。
"""

from __future__ import annotations

import logging

import httpx

from ..config import Settings

logger = logging.getLogger("oav.llm")


class LLMClient:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._last_degraded = False

    @property
    def configured(self) -> bool:
        return self.settings.real_model_configured

    @property
    def model_name(self) -> str:
        return self.settings.model_name if self.configured else "mock-scripted"

    async def _chat(self, messages: list[dict], max_tokens: int = 800) -> str:
        url = self.settings.openai_base_url.rstrip("/") + "/chat/completions"
        payload = {
            "model": self.settings.model_name,
            "messages": messages,
            "temperature": 0.3,
            "max_tokens": max_tokens,
        }
        headers = {"Authorization": f"Bearer {self.settings.openai_api_key}"}
        timeout = httpx.Timeout(self.settings.model_timeout_seconds, connect=5.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(url, json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()
        choices = data.get("choices") or []
        if not choices:
            raise ValueError("模型返回空 choices")
        return (choices[0].get("message") or {}).get("content", "").strip()

    async def probe(self) -> tuple[bool, str]:
        """启动运行前探测一次，返回 (可用, 原因)。失败不抛异常。"""
        if not self.configured:
            return False, "未配置真实模型，使用 mock 模式"
        try:
            await self._chat([{"role": "user", "content": "ping"}], max_tokens=1)
            return True, ""
        except Exception as exc:  # noqa: BLE001 - 降级是预期路径
            logger.warning("真实模型探测失败，降级 mock：%s", exc)
            return False, f"模型不可用：{exc}"

    async def generate_report_body(self, material: str, title: str) -> str:
        """生成周报摘要正文；调用方负责捕获异常并回落 mock 文案。"""
        prompt = (
            "你是办公助理。请根据下面的素材，写一段 200 字以内的中文周报摘要，"
            "只陈述素材中出现的进展、数据与风险，不要编造。直接输出正文，不要标题。\n"
            f"报告标题：{title}\n素材：\n{material[:6000]}"
        )
        text = await self._chat(
            [
                {"role": "system", "content": "你是严谨的中文办公写作助手。"},
                {"role": "user", "content": prompt},
            ],
            max_tokens=500,
        )
        if not text:
            raise ValueError("模型返回空正文")
        return text


# ---- deepagents 适配位说明 ----
# 第一版不引入 deepagents / LangGraph（重依赖、两周内无法稳定验证）。
# 若后续切换，按计划书代码 5-3 在本文件旁新增 deepagents_adapter.py：
#   create_deep_agent(model=..., system_prompt=load_prompt(...),
#                     tools=[t["fn"] for t in TOOLS.values()],
#                     subagents=SUBAGENTS, interrupt_on={"mail.send": True})
# 并把 pipeline.run_pipeline 替换为真实图执行；事件协议与工具注册表保持不变，
# 接口层（main.py）无需修改。装配入口仍只有 agent.py 一处。
