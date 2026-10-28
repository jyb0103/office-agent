"""ModelProvider 协议：OpenAI 兼容供应商的统一适配层。

职责边界（计划书 7.2）：Provider 只负责**鉴权、请求构造、响应解析、错误分类**，
不参与计划与工具决策。上层 ReAct 循环、工具 schema、事件协议与供应商无关。

- 所有外部 HTTP 走 `app.infra.http.build_http_client`（trust_env=False + 显式代理），
  规避 Windows `NO_PROXY=[::1]` 导致 httpx `InvalidURL` 的问题；
- 密钥只从 Settings/env 读取，日志与接口只显示引用（`env:XXX_API_KEY`）或掩码；
- 错误统一收敛为 `ProviderError`，由 ModelRouter 决定"重试 / 切换 / 降级"。
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol, runtime_checkable

import httpx

from ..core.config import PROVIDER_DEFAULTS, Settings
from ..core.logging import get_logger
from ..core.net_guard import UnsafeUrlError, validate_outbound_url
from ..infra.http import build_http_client

logger = get_logger("app.providers")

HttpClientFactory = Callable[[Settings], httpx.AsyncClient]

# 各供应商默认模型名（可被 Settings.model_name 覆盖当前主供应商）
DEFAULT_MODELS: dict[str, str] = {
    "deepseek": "deepseek-chat",
    "qwen": "qwen-plus",
    "glm": "glm-4-plus",
    "openai": "gpt-4o-mini",
    # WorkBuddy 的模型名按账号给，默认值只是占位，可在「设置接口」里改
    "workbuddy": "workbuddy-chat",
}

# 密钥引用名：设置中心只展示 `env:XXX`，绝不回显明文
API_KEY_ENV: dict[str, str] = {
    "deepseek": "DEEPSEEK_API_KEY",
    "qwen": "DASHSCOPE_API_KEY",
    "glm": "GLM_API_KEY",
    "openai": "OPENAI_API_KEY",
    "workbuddy": "WORKBUDDY_API_KEY",
}


class ErrorCategory(StrEnum):
    """错误分类（计划书表 7-3）。"""

    AUTH = "auth"  # 401 / 403：立即切换下一家
    RATE_LIMIT = "rate_limit"  # 429：退避 1s 重试 1 次，仍失败切换
    TIMEOUT = "timeout"  # 连接/读取超时：重试 1 次，仍失败切换
    SERVER = "server"  # 5xx：立即切换
    BAD_FORMAT = "bad_format"  # 缺 choices / tool_calls 不合法：切换
    NETWORK = "network"  # 连接失败 / DNS / 代理错误：重试 1 次
    UNCONFIGURED = "unconfigured"  # 无 Key / 无 Base URL：跳过


class ProviderError(Exception):
    """供应商调用失败（携带机器可读分类，供路由决策）。"""

    def __init__(
        self,
        category: ErrorCategory,
        message: str,
        *,
        provider: str = "",
        status_code: int | None = None,
        body: str = "",
    ) -> None:
        super().__init__(message)
        self.category = category
        self.message = message
        self.provider = provider
        self.status_code = status_code
        self.body = body

    @property
    def retryable(self) -> bool:
        return self.category in (
            ErrorCategory.RATE_LIMIT,
            ErrorCategory.TIMEOUT,
            ErrorCategory.NETWORK,
        )

    def public(self) -> dict[str, Any]:
        """可写入事件/日志的摘要（不含任何密钥）。"""
        return {
            "provider": self.provider,
            "category": self.category.value,
            "status_code": self.status_code,
            "message": self.message[:300],
        }

    def __str__(self) -> str:
        return f"[{self.category.value}] {self.message}"


@dataclass(frozen=True)
class ToolCall:
    """归一化后的工具调用（不同供应商的 tool_calls 结构在此收敛）。"""

    id: str
    name: str
    arguments: dict[str, Any]
    raw_arguments: str = ""


@dataclass(frozen=True)
class ProviderResult:
    text: str
    tool_calls: tuple[ToolCall, ...]
    finish_reason: str
    model: str
    prompt_tokens: int
    completion_tokens: int

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens


@runtime_checkable
class ModelProvider(Protocol):
    """供应商适配协议：新增供应商 = 新增一个类 + 一行注册。"""

    name: str
    model: str
    base_url: str

    @property
    def configured(self) -> bool: ...

    @property
    def api_key_ref(self) -> str: ...

    async def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | None = "auto",
        temperature: float = 0.3,
        max_tokens: int = 800,
    ) -> ProviderResult: ...

    async def probe(self) -> tuple[bool, str]: ...


def resolve_api_key(settings: Settings, provider: str) -> str:
    """解析供应商密钥。

    - deepseek / glm / openai / workbuddy 走 Settings 字段；
    - qwen 兼容 `DASHSCOPE_API_KEY`（Settings 尚未声明该字段，B3 设置中心后续收口）；
    - deepseek 兼容 v0.1 通用 `OPENAI_API_KEY`（DeepSeek 的 OpenAI 兼容场景）；
    - workbuddy 额外读一次环境变量，便于容器里只注入 env 的场景。
    """
    if provider == "deepseek":
        return settings.deepseek_api_key or settings.openai_api_key
    if provider == "qwen":
        return settings.qwen_api_key or os.environ.get("DASHSCOPE_API_KEY", "").strip()
    if provider == "glm":
        return settings.glm_api_key
    if provider == "openai":
        return settings.openai_api_key
    if provider == "workbuddy":
        # 没有默认端点，也没有跨供应商兜底：只认用户自己粘进来的那把 Key
        return settings.workbuddy_api_key or os.environ.get("WORKBUDDY_API_KEY", "").strip()
    return ""


def resolve_model(settings: Settings, provider: str) -> str:
    """模型名可配：主供应商用 Settings.model_name，备用供应商用默认模型。"""
    default = DEFAULT_MODELS.get(provider, "")
    if provider == settings.configured_provider:
        configured = (settings.model_name or "").strip()
        if configured and configured != "mock-scripted":
            return configured
    return default


def resolve_base_url(settings: Settings, provider: str) -> str:
    return settings.provider_base_url(provider) or PROVIDER_DEFAULTS.get(provider, "").rstrip("/")


def _redact(text: str, secret: str) -> str:
    if secret and secret in text:
        text = text.replace(secret, "***")
    return text[:300]


class OpenAICompatibleProvider:
    """OpenAI `/chat/completions` 兼容实现（DeepSeek / 千问 / GLM / OpenAI 公用）。"""

    def __init__(
        self,
        settings: Settings,
        *,
        provider: str,
        model: str | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
        http_client_factory: HttpClientFactory = build_http_client,
    ) -> None:
        self.settings = settings
        self.name = provider
        self.model = model or resolve_model(settings, provider)
        self.base_url = (base_url or resolve_base_url(settings, provider)).rstrip("/")
        self._api_key = resolve_api_key(settings, provider) if api_key is None else api_key
        self._http_factory = http_client_factory

    # ---------- 描述 ----------
    @property
    def configured(self) -> bool:
        return bool(self._api_key and self.base_url and self.model)

    @property
    def api_key_ref(self) -> str:
        return f"env:{API_KEY_ENV.get(self.name, f'{self.name.upper()}_API_KEY')}"

    def describe(self) -> dict[str, Any]:
        return {
            "provider": self.name,
            "base_url": self.base_url,
            "model": self.model,
            "configured": self.configured,
            "api_key_ref": self.api_key_ref,
        }

    # ---------- 调用 ----------
    def _assert_base_url_allowed(self) -> None:
        """出网前兜底 SSRF 校验：请求会带 Authorization 头，目标必须是可信外网地址。

        登记接口已校验一次，但 base_url 之后仍可能被环境变量/DB 覆盖，
        因此在真正发请求前再校验一次（不可重试，避免放大风险）。
        """
        try:
            validate_outbound_url(
                self.base_url,
                allowlist=self.settings.model_base_url_allowlist_hosts or None,
            )
        except UnsafeUrlError as exc:
            raise ProviderError(
                ErrorCategory.BAD_FORMAT,
                f"base_url 不安全，已拒绝请求：{exc.message}",
                provider=self.name,
            ) from exc

    async def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | None = "auto",
        temperature: float = 0.3,
        max_tokens: int = 800,
    ) -> ProviderResult:
        if not self.configured:
            raise ProviderError(
                ErrorCategory.UNCONFIGURED,
                f"供应商未配置（缺 Key 或 Base URL）：{self.name}",
                provider=self.name,
            )
        self._assert_base_url_allowed()
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": False,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = tool_choice or "auto"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        url = f"{self.base_url}/chat/completions"
        try:
            async with self._http_factory(self.settings) as client:
                response = await client.post(url, json=payload, headers=headers)
        except httpx.TimeoutException as exc:
            raise ProviderError(
                ErrorCategory.TIMEOUT,
                f"模型调用超时：{_redact(str(exc), self._api_key)}",
                provider=self.name,
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(
                ErrorCategory.NETWORK,
                f"模型网络错误：{_redact(str(exc), self._api_key)}",
                provider=self.name,
            ) from exc

        if response.status_code >= 400:
            raise self._error_from_response(response)
        try:
            data = response.json()
        except ValueError as exc:
            raise ProviderError(
                ErrorCategory.BAD_FORMAT,
                "响应不是合法 JSON",
                provider=self.name,
                status_code=response.status_code,
                body=_redact(response.text, self._api_key),
            ) from exc
        if not isinstance(data, dict):
            raise ProviderError(
                ErrorCategory.BAD_FORMAT,
                "响应结构不是对象",
                provider=self.name,
                status_code=response.status_code,
            )
        return self._parse_result(data)

    async def probe(self) -> tuple[bool, str]:
        """连通性探测：失败只返回原因，不抛异常、不泄露 Key。"""
        if not self.configured:
            return False, "未配置（缺少 Key 或 Base URL）"
        try:
            await self.chat(
                [{"role": "user", "content": "ping"}],
                temperature=0.0,
                max_tokens=1,
            )
        except ProviderError as exc:
            logger.warning(
                "模型探测失败 provider=%s category=%s status=%s",
                self.name,
                exc.category.value,
                exc.status_code,
                extra={"event": "model_probe_failed", "provider": self.name},
            )
            return False, _redact(exc.message, self._api_key)
        logger.info(
            "模型探测成功 provider=%s model=%s key=%s",
            self.name,
            self.model,
            self.api_key_ref,
            extra={"event": "model_probe_ok", "provider": self.name},
        )
        return True, ""

    # ---------- 内部 ----------
    def _error_from_response(self, response: httpx.Response) -> ProviderError:
        status = response.status_code
        body = _redact(response.text, self._api_key)
        if status in (401, 403):
            category = ErrorCategory.AUTH
        elif status == 429:
            category = ErrorCategory.RATE_LIMIT
        elif status >= 500:
            category = ErrorCategory.SERVER
        else:
            category = ErrorCategory.BAD_FORMAT
        return ProviderError(
            category,
            f"HTTP {status}：{body}",
            provider=self.name,
            status_code=status,
            body=body,
        )

    def _parse_result(self, data: dict[str, Any]) -> ProviderResult:
        choices = data.get("choices") or []
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise ProviderError(
                ErrorCategory.BAD_FORMAT,
                "响应缺少 choices",
                provider=self.name,
            )
        choice = choices[0]
        message = choice.get("message")
        if not isinstance(message, dict):
            raise ProviderError(
                ErrorCategory.BAD_FORMAT,
                "响应缺少 message",
                provider=self.name,
            )
        text = str(message.get("content") or "").strip()
        tool_calls = self._parse_tool_calls(message.get("tool_calls"))
        if not text and not tool_calls:
            raise ProviderError(
                ErrorCategory.BAD_FORMAT,
                "模型返回空内容（既无文本也无 tool_calls）",
                provider=self.name,
            )
        usage = data.get("usage")
        usage = usage if isinstance(usage, dict) else {}
        return ProviderResult(
            text=text,
            tool_calls=tool_calls,
            finish_reason=str(choice.get("finish_reason") or ""),
            model=str(data.get("model") or self.model),
            prompt_tokens=int(usage.get("prompt_tokens") or 0),
            completion_tokens=int(usage.get("completion_tokens") or 0),
        )

    def _parse_tool_calls(self, raw_calls: Any) -> tuple[ToolCall, ...]:
        if raw_calls is None:
            return ()
        if not isinstance(raw_calls, list):
            raise ProviderError(
                ErrorCategory.BAD_FORMAT,
                "tool_calls 不是数组",
                provider=self.name,
            )
        calls: list[ToolCall] = []
        for index, raw in enumerate(raw_calls):
            if not isinstance(raw, dict):
                raise ProviderError(
                    ErrorCategory.BAD_FORMAT,
                    "tool_calls 元素不是对象",
                    provider=self.name,
                )
            function = raw.get("function")
            if not isinstance(function, dict):
                raise ProviderError(
                    ErrorCategory.BAD_FORMAT,
                    "tool_calls 缺少 function",
                    provider=self.name,
                )
            name = str(function.get("name") or "").strip()
            if not name:
                raise ProviderError(
                    ErrorCategory.BAD_FORMAT,
                    "tool_calls 缺少函数名",
                    provider=self.name,
                )
            raw_arguments = function.get("arguments")
            arguments = self._parse_arguments(raw_arguments)
            calls.append(
                ToolCall(
                    id=str(raw.get("id") or f"call_{index}"),
                    name=name,
                    arguments=arguments,
                    raw_arguments=raw_arguments if isinstance(raw_arguments, str) else "",
                )
            )
        return tuple(calls)

    def _parse_arguments(self, raw_arguments: Any) -> dict[str, Any]:
        if raw_arguments is None or raw_arguments == "":
            return {}
        if isinstance(raw_arguments, dict):
            return raw_arguments
        if not isinstance(raw_arguments, str):
            raise ProviderError(
                ErrorCategory.BAD_FORMAT,
                "tool_calls arguments 类型非法",
                provider=self.name,
            )
        try:
            parsed = json.loads(raw_arguments)
        except json.JSONDecodeError as exc:
            raise ProviderError(
                ErrorCategory.BAD_FORMAT,
                f"tool_calls arguments 不是合法 JSON：{raw_arguments[:120]}",
                provider=self.name,
            ) from exc
        if not isinstance(parsed, dict):
            raise ProviderError(
                ErrorCategory.BAD_FORMAT,
                "tool_calls arguments 必须是对象",
                provider=self.name,
            )
        return parsed


def provider_error_summary(exc: Exception) -> dict[str, Any]:
    """把任意异常压成可写日志/事件的摘要（不泄露密钥）。"""
    if isinstance(exc, ProviderError):
        return exc.public()
    return {"provider": "", "category": "unknown", "message": str(exc)[:300]}
