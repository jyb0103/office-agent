"""语义图像编辑的可插拔 provider。

本地 `media.edit_image_nl` 只能做风格/色彩/质感；换背景、删人物、按描述重绘需要
真正的图像编辑模型。这里把调用收在一个小接口后面，默认支持 OpenAI 兼容的
`POST /images/edits`，以后换 Seedream / 即梦 / 其他供应商只需要新增一个 adapter，
工具层不用改。

配置（.env 或设置中心）：
- IMAGE_EDIT_BASE_URL：例如 https://api.openai.com/v1
- IMAGE_EDIT_API_KEY
- IMAGE_EDIT_MODEL：例如 gpt-image-1
- IMAGE_EDIT_TIMEOUT_SECONDS：默认 120

没有配置时 `provider_status()["configured"]` 为 False，工具会明确报错并给出本地
风格编辑的回退入口，不会用滤镜冒充语义重绘。
"""

from __future__ import annotations

import base64
import mimetypes
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import httpx

from ..core.config import get_settings
from ..core.net_guard import UnsafeUrlError, validate_outbound_url
from ..infra.http import build_sync_client, resolve_proxy

_MAX_DOWNLOAD_BYTES = 40 * 1024 * 1024
_MAX_DOWNLOAD_REDIRECTS = 3


def _settings() -> Any:
    return get_settings()


def provider_status() -> dict[str, Any]:
    settings = _settings()
    base_url = (getattr(settings, "image_edit_base_url", "") or "").strip().rstrip("/")
    api_key = (getattr(settings, "image_edit_api_key", "") or "").strip()
    model = (getattr(settings, "image_edit_model", "") or "").strip()
    return {
        "configured": bool(base_url and api_key and model),
        "provider": "openai-compatible",
        "base_url": base_url,
        "model": model,
        "has_key": bool(api_key),
    }


def _endpoint(base_url: str) -> str:
    # 用户可能填 https://api.openai.com 或 https://api.openai.com/v1
    return f"{base_url}/images/edits" if base_url.endswith("/v1") else f"{base_url}/v1/images/edits"


def _download_result_image(url: str, settings: Any) -> bytes:
    """下载接口返回的结果图：逐跳校验公网地址 + 流式限长，避免 SSRF/内存打爆。"""
    current = str(url or "").strip()
    if not current:
        raise RuntimeError("图像编辑接口返回了空 url")
    with build_sync_client(
        timeout=httpx.Timeout(120.0, connect=10.0),
        proxy=resolve_proxy(settings),
        follow_redirects=False,
    ) as client:
        for _ in range(_MAX_DOWNLOAD_REDIRECTS + 1):
            try:
                current = validate_outbound_url(current)
            except UnsafeUrlError as exc:
                raise RuntimeError(f"图像编辑结果地址不允许访问：{exc}") from exc
            with client.stream("GET", current, follow_redirects=False) as response:
                if response.is_redirect:
                    location = response.headers.get("location") or ""
                    current = urljoin(current, location)
                    continue
                if response.status_code >= 400:
                    raise RuntimeError(f"下载编辑结果失败：HTTP {response.status_code}")
                chunks: list[bytes] = []
                total = 0
                for chunk in response.iter_bytes():
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > _MAX_DOWNLOAD_BYTES:
                        raise RuntimeError("编辑结果图片超过 40MB 上限")
                    chunks.append(chunk)
                data = b"".join(chunks)
                if not data:
                    raise RuntimeError("下载编辑结果失败：响应为空")
                return data
    raise RuntimeError("下载编辑结果失败：重定向次数过多")


def _decode_response(response: httpx.Response, *, settings: Any | None = None) -> bytes:
    if response.status_code >= 400:
        detail = response.text[:600]
        raise RuntimeError(f"图像编辑接口返回 {response.status_code}：{detail}")
    try:
        data = response.json()
    except ValueError as exc:
        raise RuntimeError("图像编辑接口返回的不是 JSON") from exc
    items = data.get("data") if isinstance(data, dict) else None
    if not isinstance(items, list) or not items:
        raise RuntimeError("图像编辑接口没有返回 data[0]")
    item = items[0] if isinstance(items[0], dict) else {}
    encoded = item.get("b64_json")
    if encoded:
        try:
            return base64.b64decode(encoded)
        except Exception as exc:
            raise RuntimeError("图像编辑接口返回的 b64_json 无法解码") from exc
    url = item.get("url")
    if url:
        return _download_result_image(str(url), settings if settings is not None else _settings())
    raise RuntimeError("图像编辑接口既没有 b64_json 也没有 url")


def edit_image_bytes(
    image_path: Path,
    *,
    prompt: str,
    size: str = "1024x1024",
) -> bytes:
    """调用配置好的 OpenAI 兼容图像编辑接口，返回图片二进制。"""
    status = provider_status()
    if not status["configured"]:
        raise RuntimeError("未配置 IMAGE_EDIT_BASE_URL / IMAGE_EDIT_API_KEY / IMAGE_EDIT_MODEL")
    settings = _settings()
    base_url = status["base_url"]
    try:
        base_url = validate_outbound_url(base_url).rstrip("/")
    except UnsafeUrlError as exc:
        raise RuntimeError(f"IMAGE_EDIT_BASE_URL 不允许指向内网/本机地址：{exc}") from exc
    api_key = (getattr(settings, "image_edit_api_key", "") or "").strip()
    model = status["model"]
    timeout = float(getattr(settings, "image_edit_timeout_seconds", 120) or 120)
    mime = mimetypes.guess_type(image_path.name)[0] or "image/png"
    with image_path.open("rb") as handle:
        files = {"image": (image_path.name, handle, mime)}
        data = {
            "model": model,
            "prompt": prompt,
            "size": size,
            "response_format": "b64_json",
            "n": "1",
        }
        headers = {"Authorization": f"Bearer {api_key}"}
        with build_sync_client(
            timeout=timeout,
            headers=headers,
            proxy=resolve_proxy(settings),
            follow_redirects=False,
        ) as client:
            response = client.post(_endpoint(base_url), headers=headers, data=data, files=files)
    return _decode_response(response, settings=settings)
