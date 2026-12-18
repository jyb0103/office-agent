"""推理强度真实链路：档位归一化 → 路由随请求下发 → DeepSeek payload。"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx
from app.agents.engine_protocol import normalize_reasoning_effort
from app.agents.model_router import ModelRouter
from app.core.config import Settings
from app.providers import DeepSeekProvider, ProviderResult, QwenProvider


def _settings() -> Settings:
    return {
        "mock_mode": False,
        "model_provider": "deepseek",
        "model_name": "deepseek-flash",
        "model_fallback_chain": "deepseek,qwen,mock",
        "deepseek_api_key": "sk-test-deepseek",
        "qwen_api_key": "sk-test-qwen",
        "model_max_steps": 6,
        "model_max_tokens": 1000,
    }


def _completion() -> dict[str, Any]:
    return {
        "id": "chatcmpl-test",
        "object": "chat.completion",
        "model": "deepseek-flash",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": "好"},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 5, "completion_tokens": 2},
    }


def _provider(cls: Any, captured: dict[str, Any]) -> Any:
    def handler(request: httpx.Request) -> httpx.Response:
        captured["payload"] = json.loads(request.content)
        return httpx.Response(200, json=_completion())

    def factory(_settings: Settings) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            transport=httpx.MockTransport(handler), trust_env=False, timeout=5.0
        )

    return cls(Settings(**_settings()), http_client_factory=factory)


def test_normalize_reasoning_effort_levels() -> None:
    assert normalize_reasoning_effort("low") == "low"
    assert normalize_reasoning_effort("high") == "high"
    assert normalize_reasoning_effort("max") == "max"
    assert normalize_reasoning_effort("medium") == "high"
    assert normalize_reasoning_effort(None) == "low"
    assert normalize_reasoning_effort("乱写") == "low"


def test_deepseek_payload_carries_real_reasoning_effort() -> None:
    for effort in ("low", "high", "max"):
        captured: dict[str, Any] = {}
        provider = _provider(DeepSeekProvider, captured)
        asyncio.run(
            provider.chat(
                [{"role": "user", "content": "1+1"}],
                reasoning_effort=effort,
            )
        )
        assert captured["payload"]["reasoning_effort"] == effort

    captured = {}
    provider = _provider(DeepSeekProvider, captured)
    asyncio.run(provider.chat([{"role": "user", "content": "1+1"}], reasoning_effort="medium"))
    assert captured["payload"]["reasoning_effort"] == "high"


def test_unsupported_provider_does_not_receive_reasoning_effort() -> None:
    captured: dict[str, Any] = {}
    provider = _provider(QwenProvider, captured)
    asyncio.run(provider.chat([{"role": "user", "content": "1+1"}], reasoning_effort="max"))
    assert "reasoning_effort" not in captured["payload"]


class _RecordingProvider:
    name = "deepseek"
    model = "deepseek-flash"
    base_url = "https://api.deepseek.com/v1"

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    @property
    def configured(self) -> bool:
        return True

    @property
    def api_key_ref(self) -> str:
        return "env:DEEPSEEK_API_KEY"

    async def chat(self, messages: list[dict[str, Any]], **kwargs: Any) -> ProviderResult:
        self.calls.append(dict(kwargs))
        return ProviderResult(
            text="好",
            tool_calls=(),
            finish_reason="stop",
            model="deepseek-flash",
            prompt_tokens=5,
            completion_tokens=2,
        )


def test_router_forwards_bound_effort_to_provider_and_resets_next_run() -> None:
    provider = _RecordingProvider()
    router = ModelRouter(
        Settings(**_settings()),
        providers={provider.name: provider},
        price_table={"default": {"input": 1.0, "output": 2.0}, "providers": {}},
        retry_backoff_seconds=0,
        probe_cache_ttl=60,
    )

    async def runner() -> None:
        router.begin_run(reasoning_effort="max")
        await router.chat([{"role": "user", "content": "1+1"}])
        router.begin_run()
        await router.chat([{"role": "user", "content": "1+1"}])

    asyncio.run(runner())
    assert provider.calls[0]["reasoning_effort"] == "max"
    assert provider.calls[1]["reasoning_effort"] is None