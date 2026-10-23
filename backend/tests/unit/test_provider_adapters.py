"""Provider 适配单测：httpx.MockTransport 验证鉴权/请求/响应解析/错误分类。

不访问网络、不读取真实 Key；所有供应商请求都被 MockTransport 拦截。
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx
import pytest
from app.core.config import Settings
from app.providers import (
    DeepSeekProvider,
    ErrorCategory,
    GLMProvider,
    ProviderError,
    ProviderResult,
    QwenProvider,
)


def make_settings(**overrides: Any) -> Settings:
    base: dict[str, Any] = {
        "mock_mode": False,
        "model_provider": "deepseek",
        "model_name": "deepseek-chat",
        "model_fallback_chain": "deepseek,qwen,glm,mock",
        "deepseek_api_key": "sk-test-deepseek",
        "qwen_api_key": "",
        "glm_api_key": "",
        "openai_api_key": "",
        "openai_base_url": "",
    }
    base.update(overrides)
    return Settings(**base)


def make_provider(
    cls: type[DeepSeekProvider] | type[QwenProvider] | type[GLMProvider],
    handler: Any,
    settings: Settings | None = None,
) -> Any:
    settings = settings or make_settings()

    def factory(_settings: Settings) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            transport=httpx.MockTransport(handler), trust_env=False, timeout=5.0
        )

    return cls(settings, http_client_factory=factory)


def completion(
    *,
    content: str = "",
    tool_calls: list[dict[str, Any]] | None = None,
    prompt_tokens: int = 11,
    completion_tokens: int = 7,
    model: str = "deepseek-chat",
) -> dict[str, Any]:
    message: dict[str, Any] = {"role": "assistant", "content": content}
    if tool_calls is not None:
        message["tool_calls"] = tool_calls
    return {
        "id": "chatcmpl-test",
        "object": "chat.completion",
        "model": model,
        "choices": [{"index": 0, "message": message, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens},
    }


def test_deepseek_request_shape_and_tool_call_parsing() -> None:
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("authorization")
        captured["payload"] = json.loads(request.content)
        return httpx.Response(
            200,
            json=completion(
                content="我先读取素材。",
                tool_calls=[
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {
                            "name": "file_read",
                            "arguments": '{"files": ["周报素材.txt"]}',
                        },
                    }
                ],
            ),
        )

    provider = make_provider(DeepSeekProvider, handler)
    tools = [
        {
            "type": "function",
            "function": {
                "name": "file_read",
                "description": "读取素材",
                "parameters": {"type": "object", "properties": {}},
            },
        }
    ]
    result: ProviderResult = asyncio.run(
        provider.chat([{"role": "user", "content": "生成周报"}], tools=tools, max_tokens=256)
    )

    assert captured["url"] == "https://api.deepseek.com/v1/chat/completions"
    assert captured["auth"] == "Bearer sk-test-deepseek"
    assert captured["payload"]["model"] == "deepseek-chat"
    assert captured["payload"]["stream"] is False
    assert captured["payload"]["tools"] == tools
    assert result.text == "我先读取素材。"
    assert result.prompt_tokens == 11 and result.completion_tokens == 7
    assert len(result.tool_calls) == 1
    call = result.tool_calls[0]
    assert call.name == "file_read"
    assert call.arguments == {"files": ["周报素材.txt"]}
    assert call.id == "call_1"


def test_providers_use_official_openai_compatible_base_urls() -> None:
    settings = make_settings(qwen_api_key="sk-qwen", glm_api_key="sk-glm")
    deepseek = DeepSeekProvider(settings)
    qwen = QwenProvider(settings)
    glm = GLMProvider(settings)
    assert deepseek.base_url == "https://api.deepseek.com/v1"
    assert qwen.base_url == "https://dashscope.aliyuncs.com/compatible-mode/v1"
    assert glm.base_url == "https://open.bigmodel.cn/api/paas/v4"
    assert qwen.model == "qwen-plus"
    assert glm.model == "glm-4-plus"
    # 主供应商的模型名可配
    primary_qwen = QwenProvider(
        make_settings(model_provider="qwen", model_name="qwen-max", qwen_api_key="sk-qwen")
    )
    assert primary_qwen.model == "qwen-max"


@pytest.mark.parametrize(
    ("status", "category"),
    [
        (401, ErrorCategory.AUTH),
        (403, ErrorCategory.AUTH),
        (429, ErrorCategory.RATE_LIMIT),
        (500, ErrorCategory.SERVER),
        (503, ErrorCategory.SERVER),
        (400, ErrorCategory.BAD_FORMAT),
    ],
)
def test_error_classification_by_status(status: int, category: ErrorCategory) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json={"error": {"message": "boom"}})

    provider = make_provider(DeepSeekProvider, handler)
    with pytest.raises(ProviderError) as excinfo:
        asyncio.run(provider.chat([{"role": "user", "content": "hi"}]))
    error = excinfo.value
    assert error.category == category
    assert error.status_code == status
    assert error.retryable is (category in (ErrorCategory.RATE_LIMIT,))


def test_timeout_and_network_errors_are_classified() -> None:
    def timeout_handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("read timeout")

    def network_handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    with pytest.raises(ProviderError) as timeout_error:
        asyncio.run(
            make_provider(DeepSeekProvider, timeout_handler).chat(
                [{"role": "user", "content": "hi"}]
            )
        )
    assert timeout_error.value.category == ErrorCategory.TIMEOUT
    assert timeout_error.value.retryable is True

    with pytest.raises(ProviderError) as network_error:
        asyncio.run(
            make_provider(DeepSeekProvider, network_handler).chat(
                [{"role": "user", "content": "hi"}]
            )
        )
    assert network_error.value.category == ErrorCategory.NETWORK


@pytest.mark.parametrize(
    "body",
    [
        {"choices": []},
        {"choices": [{"message": {"role": "assistant", "content": ""}}]},
        {
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "x",
                        "tool_calls": [
                            {"id": "c", "function": {"name": "f", "arguments": "not-json"}}
                        ],
                    }
                }
            ]
        },
        {"choices": [{"message": "not-a-dict"}]},
    ],
)
def test_bad_format_responses_are_classified(body: dict[str, Any]) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=body)

    provider = make_provider(DeepSeekProvider, handler)
    with pytest.raises(ProviderError) as excinfo:
        asyncio.run(provider.chat([{"role": "user", "content": "hi"}]))
    assert excinfo.value.category == ErrorCategory.BAD_FORMAT


def test_unconfigured_provider_raises_and_probe_returns_reason() -> None:
    provider = DeepSeekProvider(make_settings(deepseek_api_key="", openai_api_key=""))
    assert provider.configured is False
    with pytest.raises(ProviderError) as excinfo:
        asyncio.run(provider.chat([{"role": "user", "content": "hi"}]))
    assert excinfo.value.category == ErrorCategory.UNCONFIGURED
    ok, reason = asyncio.run(provider.probe())
    assert ok is False
    assert "未配置" in reason


def test_probe_success_and_api_key_never_exposed() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json=completion(content="ok", prompt_tokens=1, completion_tokens=1)
        )

    provider = make_provider(DeepSeekProvider, handler)
    ok, reason = asyncio.run(provider.probe())
    assert ok is True and reason == ""
    described = provider.describe()
    assert described["api_key_ref"] == "env:DEEPSEEK_API_KEY"
    assert "sk-test-deepseek" not in json.dumps(described, ensure_ascii=False)
    assert "sk-test-deepseek" not in json.dumps(
        provider._error_from_response(httpx.Response(401, text="bad key")).public(),
        ensure_ascii=False,
    )


@pytest.mark.parametrize(
    ("provider_cls", "key_field", "expected_base"),
    [
        (QwenProvider, "qwen_api_key", "https://dashscope.aliyuncs.com/compatible-mode/v1"),
        (GLMProvider, "glm_api_key", "https://open.bigmodel.cn/api/paas/v4"),
    ],
)
def test_qwen_glm_smoke_with_openai_compatible_mock(
    provider_cls: Any, key_field: str, expected_base: str
) -> None:
    """千问 / GLM 的 Provider 实现必须可运行（同一 OpenAI 兼容适配层）。"""
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["payload"] = json.loads(request.content)
        return httpx.Response(
            200,
            json=completion(
                content="完成",
                tool_calls=[
                    {
                        "id": "call_q",
                        "type": "function",
                        "function": {"name": "file_read", "arguments": "{}"},
                    }
                ],
            ),
        )

    settings = make_settings(**{key_field: "sk-fake"})
    provider = make_provider(provider_cls, handler, settings)
    assert provider.configured is True
    result = asyncio.run(provider.chat([{"role": "user", "content": "写周报"}]))
    assert captured["url"] == f"{expected_base}/chat/completions"
    assert captured["payload"]["model"] in ("qwen-plus", "glm-4-plus")
    assert result.text == "完成"
    assert result.tool_calls[0].arguments == {}


def test_qwen_accepts_dashscope_api_key_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """密钥变量按计划书：千问读 DASHSCOPE_API_KEY（Settings 暂未声明该字段）。"""
    monkeypatch.setenv("DASHSCOPE_API_KEY", "sk-dashscope")
    provider = QwenProvider(make_settings(qwen_api_key=""))
    assert provider.configured is True
    assert provider.api_key_ref == "env:DASHSCOPE_API_KEY"
