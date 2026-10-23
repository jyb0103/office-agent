"""模型管理：供应商登记（Key 只存 env 引用）+ 真实连通性探测。

不依赖 app.agents.*（B4 独占写域）：探测直接走 app.infra.http 的客户端工厂，
OpenAI 兼容 /chat/completions；返回结果与耗时，错误原因脱敏，绝不含 Key。
"""

from __future__ import annotations

import os
import time
from typing import Any

import httpx

from ..core.config import PROJECT_ROOT, Settings
from ..core.errors import AppError, ErrorCode
from ..core.utils import new_id
from ..domain.entities import ModelConfigEntity
from ..domain.ports import ModelConfigRepository
from ..infra.http import build_http_client
from ..providers.base import API_KEY_ENV, resolve_api_key, resolve_model
from .settings_service import SettingsService

_KNOWN_PROVIDERS = ("deepseek", "qwen", "glm", "openai")


class ModelService:
    def __init__(
        self,
        repo: ModelConfigRepository,
        settings: Settings,
        settings_service: SettingsService,
    ):
        self.repo = repo
        self.settings = settings
        self.settings_service = settings_service
        # 最近一次探测结果（按 config_id/provider 存内存，不落库、不含 Key）
        self._probe_status: dict[str, dict[str, Any]] = {}

    # ---------- 查询 ----------
    def _configured_provider_names(self) -> list[str]:
        """列出全部已知供应商（含未配置 Key 的），供设置/模型页统一展示。"""
        names: list[str] = []
        provider = self.settings.configured_provider
        if provider != "mock":
            names.append(provider)
        for item in self.settings.fallback_chain:
            if item != "mock" and item not in names:
                names.append(item)
        for item in _KNOWN_PROVIDERS:
            if item not in names:
                names.append(item)
        return names

    def _resolved_key(self, item: dict[str, Any]) -> str:
        """与 providers/base.resolve_api_key 一致；自定义 env:REF 仅按引用解析。"""
        ref = str(item.get("api_key_ref", ""))
        provider = str(item.get("provider", ""))
        standard_ref = f"env:{API_KEY_ENV.get(provider, '')}"
        if ref == standard_ref:
            return resolve_api_key(self.settings, provider)
        return self.settings_service.resolve_key_ref(ref)

    def list_models(self) -> list[dict[str, Any]]:
        """内置 env:* 供应商列表；若 model_configs 同 provider 已登记，则以登记值为准。"""
        configs = self.repo.list_all()
        registered = {
            config.provider: config for config in sorted(configs, key=lambda item: item.priority)
        }
        models: list[dict[str, Any]] = []
        for provider in self._configured_provider_names():
            key = f"env:{provider}"
            row: dict[str, Any] = {
                "id": key,
                "provider": provider,
                "base_url": self.settings.provider_base_url(provider),
                "model": resolve_model(self.settings, provider),
                "api_key_ref": f"env:{API_KEY_ENV.get(provider, provider.upper() + '_API_KEY')}",
                "configured": bool(resolve_api_key(self.settings, provider)),
                "enabled": True,
                "priority": 0,
                "builtin": True,
                "last_probe": self._probe_status.get(key),
                "extra": {},
            }
            config = registered.get(provider)
            if config is not None:
                row.update(
                    {
                        "model": config.model or row["model"],
                        "base_url": config.base_url or row["base_url"],
                        "api_key_ref": config.api_key_ref,
                        "priority": config.priority,
                        "enabled": config.enabled,
                        "builtin": False,
                        "configured": bool(
                            self._resolved_key({**row, "api_key_ref": config.api_key_ref})
                        ),
                        "extra": {"registered_id": config.id},
                    }
                )
                row["last_probe"] = self._probe_status.get(config.id) or row["last_probe"]
            models.append(row)
        known = {f"env:{provider}" for provider in _KNOWN_PROVIDERS}
        for config in configs:
            if f"env:{config.provider}" in known:
                continue  # 已知 provider 已在 env:* 行内覆盖
            public = self.settings_service.model_config_public(config)
            public["configured"] = bool(self._resolved_key({**public, "provider": config.provider}))
            public["builtin"] = False
            public["last_probe"] = self._probe_status.get(config.id)
            models.append(public)
        return models

    def get_model(self, model_id: str) -> dict[str, Any]:
        for item in self.list_models():
            if item["id"] == model_id:
                return item
            if (item.get("extra") or {}).get("registered_id") == model_id:
                return item
        raise AppError(ErrorCode.NOT_FOUND, f"模型配置不存在：{model_id}")

    # ---------- 登记 ----------
    def upsert_model(self, payload: dict[str, Any]) -> dict[str, Any]:
        provider = str(payload.get("provider", "")).strip().lower()
        if not provider:
            raise AppError(ErrorCode.BAD_REQUEST, "provider 不能为空")
        api_key_ref = str(
            payload.get("api_key_ref") or self.settings_service.provider_key_ref(provider)
        )
        if not api_key_ref.startswith("env:"):
            raise AppError(
                ErrorCode.BAD_REQUEST, "api_key_ref 只能是 env:NAME 形式（不存明文 Key）"
            )
        env_name = api_key_ref.split(":", 1)[1]
        if not env_name:
            raise AppError(ErrorCode.BAD_REQUEST, "api_key_ref 环境变量名不能为空")
        base_url = str(payload.get("base_url") or self.settings.provider_base_url(provider))
        if not base_url.startswith(("http://", "https://")):
            raise AppError(ErrorCode.BAD_REQUEST, "base_url 必须是 http(s) 地址")
        model = str(payload.get("model") or resolve_model(self.settings, provider))
        priority = int(payload.get("priority", 100))
        enabled = bool(payload.get("enabled", True))

        existing = None
        requested_id = payload.get("id")
        if requested_id:
            existing = self.repo.get(str(requested_id))
        if existing is None:
            for config in self.repo.list_all():
                if config.provider == provider and config.model == model:
                    existing = config
                    break
        if existing is not None:
            config = ModelConfigEntity(
                id=existing.id,
                provider=provider,
                base_url=base_url,
                model=model,
                api_key_ref=api_key_ref,
                priority=priority,
                enabled=enabled,
                extra={**existing.extra, "env_present": env_name in os.environ},
            )
            self.repo.update(config)
        else:
            config = ModelConfigEntity(
                id=new_id("mc"),
                provider=provider,
                base_url=base_url,
                model=model,
                api_key_ref=api_key_ref,
                priority=priority,
                enabled=enabled,
                extra={"env_present": env_name in os.environ},
            )
            self.repo.add(config)
        self.settings_service.apply_persisted()
        public = self.get_model(config.id)
        return public

    # ---------- 探测 ----------
    async def test_model(self, model_id: str) -> dict[str, Any]:
        item = self.get_model(model_id)
        provider = str(item["provider"])
        base_url = str(item["base_url"]).rstrip("/")
        model = str(item["model"])
        api_key = self._resolved_key(item)
        started = time.perf_counter()
        status: dict[str, Any] = {
            "ok": False,
            "provider": provider,
            "model": model,
            "api_key_ref": item["api_key_ref"],
            "latency_ms": 0,
        }
        if not api_key:
            status["reason"] = "环境变量中未找到 Key（仅返回引用，不回显明文）"
            self._probe_status[model_id] = status
            return status
        payload = {
            "model": model,
            "messages": [{"role": "user", "content": "ping"}],
            "max_tokens": 1,
            "stream": False,
        }
        try:
            async with build_http_client(self.settings, timeout=8.0) as client:
                response = await client.post(
                    f"{base_url}/chat/completions",
                    json=payload,
                    headers={"Authorization": f"Bearer {api_key}"},
                )
                response.raise_for_status()
                data = response.json()
            returned = ((data.get("choices") or [{}])[0].get("model")) or model
            status.update(ok=True, returned_model=returned)
        except httpx.HTTPStatusError as exc:
            status["reason"] = f"HTTP {exc.response.status_code}"
        except (httpx.HTTPError, ValueError) as exc:
            status["reason"] = f"探测失败：{type(exc).__name__}"
        status["latency_ms"] = int((time.perf_counter() - started) * 1000)
        self._probe_status[model_id] = status
        return status

    @staticmethod
    def workdir() -> str:  # pragma: no cover - 仅用于调试
        return str(PROJECT_ROOT)
