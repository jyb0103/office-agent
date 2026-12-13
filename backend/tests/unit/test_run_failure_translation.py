"""异常 → 运行失败事件的翻译：余额不足不能再报成「服务内部错误」。

上一版 `except Exception` 一律写 `INTERNAL / 可重试`，用户照着点「继续」
点几次都一样，还以为是程序坏了。这里锁住六个分档。
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from app.agents.model_router import ModelUnavailableError
from app.providers import ErrorCategory, ProviderError
from app.services.run_service import RunService


@pytest.fixture()
def service(monkeypatch: pytest.MonkeyPatch) -> RunService:
    instance = RunService.__new__(RunService)  # 只测翻译，不连库
    monkeypatch.setattr(RunService, "_finish_run", lambda self, run, event: None)
    return instance


def translate(service: RunService, exc: BaseException) -> dict[str, Any]:
    event = service._failure_from_exception(SimpleNamespace(id="run_test"), exc)  # type: ignore[arg-type]
    return dict(event.data["error"])


def unavailable(*categories: str) -> ModelUnavailableError:
    return ModelUnavailableError(
        "全部供应商失败",
        attempts=[
            {"provider": "deepseek", "result": "failed", "category": item, "message": "x"}
            for item in categories
        ],
    )


def test_billing_is_not_retryable_and_says_so(service: RunService) -> None:
    error = translate(service, unavailable("billing"))

    assert error["code"] == "BILLING"
    assert error["retryable"] is False
    assert "余额不足" in error["message"]


def test_billing_text_detected_when_category_missing(service: RunService) -> None:
    """路由没分类（比如直接抛 ProviderError）时，靠正文兜底。"""
    exc = ProviderError(
        ErrorCategory.BAD_FORMAT,
        "Error code: 402 - Insufficient Balance",
        provider="deepseek",
        status_code=402,
    )
    error = translate(service, exc)

    assert error["code"] == "BILLING"
    assert error["retryable"] is False


def test_auth_failure_is_not_retryable(service: RunService) -> None:
    error = translate(service, unavailable("auth"))
    assert error["code"] == "AUTH"
    assert error["retryable"] is False


def test_rate_limit_stays_retryable(service: RunService) -> None:
    error = translate(service, unavailable("rate_limit"))
    assert error["code"] == "RATE_LIMIT"
    assert error["retryable"] is True


def test_all_unconfigured_is_not_retryable(service: RunService) -> None:
    error = translate(service, unavailable("unconfigured", "unconfigured"))
    assert error["code"] == "UNCONFIGURED"
    assert error["retryable"] is False


def test_unexpected_exception_keeps_internal_behaviour(service: RunService) -> None:
    """真·程序错误维持原样：INTERNAL + 可重试，别把回归写成「不可重试」。"""
    error = translate(service, ValueError("boom"))
    assert error["code"] == "INTERNAL"
    assert error["retryable"] is True
    assert error["message"] == "boom"
