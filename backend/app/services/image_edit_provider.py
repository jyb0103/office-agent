"""语义图像编辑的可插拔 provider。

本地 `media.edit_image_nl` 只能做风格/色彩/质感；换背景、删人物、按描述重绘需要
真正的图像编辑模型。这里把调用收在一个小接口后面，按 `IMAGE_EDIT_PROVIDER`
选择适配器，工具层不用改：

- `openai`（默认）：OpenAI 兼容的 `POST /images/edits`（multipart 上传图片），
  适用于 OpenAI、硅基流动及各类兼容网关。
- `volcengine`：火山方舟 Seedream / SeedEdit 的 `POST /images/generations`
  （JSON，图片以 data URL 放进 `image` 字段；返回 url 或 b64_json）。
- `gemini`：Google Gemini `generateContent`（inline_data 图片输入，读取
  candidates 里的 inlineData 图片）。

配置（.env 或设置中心）：
- IMAGE_EDIT_PROVIDER：openai / volcengine / gemini，默认 openai
- IMAGE_EDIT_BASE_URL：留空用该 provider 的官方默认地址（openai 必须填写）
- IMAGE_EDIT_API_KEY
- IMAGE_EDIT_MODEL：例如 gpt-image-1 / doubao-seedream-4-0-250828 / gemini-2.5-flash-image
- IMAGE_EDIT_TIMEOUT_SECONDS：默认 120
- IMAGE_EDIT_MAX_RETRIES：429/5xx/网络抖动重试次数，默认 2（最多 3）
- IMAGE_EDIT_RETRY_BACKOFF_SECONDS：指数退避基数，默认 0.6 秒

上传前会按需自动缩放（最长边 ≤2048）与压缩（≤4MB），避免大图 base64 撑爆
请求体；接口返回 b64_json 或 url 均可解码，url 下载同样走公网校验与限长。

没有配置时 `provider_status()["configured"]` 为 False，工具会明确报错并给出本地
风格编辑的回退入口，不会用滤镜冒充语义重绘。
"""

from __future__ import annotations

import base64
import io
import mimetypes
import time
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import httpx
from PIL import Image, ImageOps

from ..core.config import get_settings
from ..core.net_guard import UnsafeUrlError, validate_outbound_url
from ..infra.http import build_sync_client, resolve_proxy

_MAX_DOWNLOAD_BYTES = 40 * 1024 * 1024
_MAX_DOWNLOAD_REDIRECTS = 3
#: 上传前压缩阈值：避免手机原图/4K 图直接 base64 撑爆请求体或触发 413。
_MAX_UPLOAD_BYTES = 4 * 1024 * 1024
_MAX_UPLOAD_DIMENSION = 2048
#: 可安全重试的状态码：408 超时、409 冲突、429 限流、5xx 服务端异常。
_RETRY_STATUS = frozenset({408, 409, 425, 429, 500, 502, 503, 504})
_SLEEP = time.sleep

SUPPORTED_PROVIDERS: tuple[str, ...] = ("openai", "volcengine", "gemini")
_PROVIDER_ALIASES: dict[str, str] = {
    "": "openai",
    "openai": "openai",
    "openai-compatible": "openai",
    "openai_compatible": "openai",
    "compatible": "openai",
    "volcengine": "volcengine",
    "volc": "volcengine",
    "ark": "volcengine",
    "doubao": "volcengine",
    "seedream": "volcengine",
    "seededit": "volcengine",
    "火山": "volcengine",
    "火山方舟": "volcengine",
    "即梦": "volcengine",
    "gemini": "gemini",
    "google": "gemini",
    "nano-banana": "gemini",
    "nanobanana": "gemini",
}
_DEFAULT_BASE_URLS: dict[str, str] = {
    "openai": "",
    "volcengine": "https://ark.cn-beijing.volces.com/api/v3",
    "gemini": "https://generativelanguage.googleapis.com/v1beta",
}


def normalize_provider(name: str | None) -> str:
    key = str(name or "").strip().lower()
    return _PROVIDER_ALIASES.get(key, "openai")


def _settings() -> Any:
    return get_settings()


def provider_status() -> dict[str, Any]:
    settings = _settings()
    provider = normalize_provider(getattr(settings, "image_edit_provider", ""))
    base_url = (getattr(settings, "image_edit_base_url", "") or "").strip().rstrip("/")
    if not base_url:
        base_url = _DEFAULT_BASE_URLS.get(provider, "")
    api_key = (getattr(settings, "image_edit_api_key", "") or "").strip()
    model = (getattr(settings, "image_edit_model", "") or "").strip()
    return {
        "configured": bool(base_url and api_key and model),
        "provider": provider,
        "base_url": base_url,
        "model": model,
        "has_key": bool(api_key),
        "supported": list(SUPPORTED_PROVIDERS),
    }


def _validated_base_url(provider: str) -> str:
    settings = _settings()
    base_url = (getattr(settings, "image_edit_base_url", "") or "").strip().rstrip("/")
    if not base_url:
        base_url = _DEFAULT_BASE_URLS.get(provider, "")
    try:
        return validate_outbound_url(base_url).rstrip("/")
    except UnsafeUrlError as exc:
        raise RuntimeError(f"IMAGE_EDIT_BASE_URL 不允许指向内网/本机地址：{exc}") from exc


def _openai_endpoint(base_url: str) -> str:
    # 用户可能填 https://api.openai.com 或 https://api.openai.com/v1
    return f"{base_url}/images/edits" if base_url.endswith("/v1") else f"{base_url}/v1/images/edits"


# 兼容旧名字（已有测试可能直接引用）
_endpoint = _openai_endpoint


def _volcengine_endpoint(base_url: str) -> str:
    if base_url.endswith("/images/generations"):
        return base_url
    if "/api/" in base_url:
        return f"{base_url}/images/generations"
    return f"{base_url}/api/v3/images/generations"


def _gemini_endpoint(base_url: str, model: str) -> str:
    return f"{base_url}/models/{model}:generateContent"


def _image_bytes_and_mime(image_path: Path) -> tuple[bytes, str]:
    """读取待编辑图片；小图保持原字节，大图/大文件自动缩放并压缩后上传。"""
    raw = image_path.read_bytes()
    original_mime = mimetypes.guess_type(image_path.name)[0] or "image/png"
    if not raw:
        raise RuntimeError("待编辑图片是空文件")
    small_file = len(raw) <= _MAX_UPLOAD_BYTES
    try:
        with Image.open(io.BytesIO(raw)) as probe:
            if small_file and max(probe.size) <= _MAX_UPLOAD_DIMENSION:
                return raw, original_mime
            image = ImageOps.exif_transpose(probe)
            has_alpha = image.mode in ("RGBA", "LA") or (
                image.mode == "P" and "transparency" in image.info
            )
            if has_alpha:
                image = image.convert("RGBA")
            elif image.mode != "RGB":
                image = image.convert("RGB")
            if max(image.size) > _MAX_UPLOAD_DIMENSION:
                image.thumbnail((_MAX_UPLOAD_DIMENSION, _MAX_UPLOAD_DIMENSION), Image.Resampling.LANCZOS)
            if has_alpha and image.mode == "RGBA":
                buffer = io.BytesIO()
                image.save(buffer, format="PNG", optimize=True)
                data = buffer.getvalue()
                if len(data) <= _MAX_UPLOAD_BYTES:
                    return data, "image/png"
                # PNG 仍然过大时铺白底转 JPEG，避免透明图无限膨胀
                background = Image.new("RGB", image.size, (255, 255, 255))
                background.paste(image, mask=image.split()[-1])
                image = background
            for quality in (90, 82, 72, 60, 48):
                buffer = io.BytesIO()
                image.save(buffer, format="JPEG", quality=quality, optimize=True)
                data = buffer.getvalue()
                if len(data) <= _MAX_UPLOAD_BYTES:
                    return data, "image/jpeg"
            return data, "image/jpeg"
    except RuntimeError:
        raise
    except Exception as exc:
        # 不是 PIL 能解码的图片（例如某些厂商自定义/损坏文件）：保留原字节让接口报错
        if small_file:
            return raw, original_mime
        raise RuntimeError(f"待编辑图片过大且无法压缩：{exc}") from exc


def _retry_attempts(settings: Any) -> int:
    try:
        configured = int(getattr(settings, "image_edit_max_retries", 2) or 2)
    except (TypeError, ValueError):
        configured = 2
    return max(0, min(3, configured))


def _retry_delay(
    attempt: int,
    response: httpx.Response | None,
    settings: Any,
    *,
    retry_after: str = "",
) -> float:
    header = retry_after
    if not header and response is not None:
        header = str(response.headers.get("retry-after") or "").strip()
    if header:
        try:
            return max(0.0, min(float(header), 8.0))
        except ValueError:
            pass
    try:
        base = float(getattr(settings, "image_edit_retry_backoff_seconds", 0.6) or 0.6)
    except (TypeError, ValueError):
        base = 0.6
    return max(0.0, min(base * (2**attempt), 8.0))


def _request_with_retry(
    client: httpx.Client,
    method: str,
    url: str,
    *,
    settings: Any,
    **kwargs: Any,
) -> httpx.Response:
    """带指数退避的请求：429/5xx 与网络抖动重试，其余 4xx 直接返回给上层报错。"""
    attempts = _retry_attempts(settings) + 1
    last_error: Exception | None = None
    for attempt in range(attempts):
        try:
            response = client.request(method, url, **kwargs)
        except httpx.HTTPError as exc:
            last_error = exc
            if attempt + 1 >= attempts:
                break
            _SLEEP(_retry_delay(attempt, None, settings))
            continue
        if response.status_code in _RETRY_STATUS and attempt + 1 < attempts:
            _SLEEP(_retry_delay(attempt, response, settings))
            continue
        return response
    raise RuntimeError(f"请求图像编辑接口失败：{last_error}")


def _download_result_image(url: str, settings: Any) -> bytes:
    """下载接口返回的结果图：逐跳校验公网地址 + 流式限长，避免 SSRF/内存打爆。"""
    current = str(url or "").strip()
    if not current:
        raise RuntimeError("图像编辑接口返回了空 url")
    attempts = _retry_attempts(settings) + 1
    last_error: Exception | None = None
    with build_sync_client(
        timeout=httpx.Timeout(120.0, connect=10.0),
        proxy=resolve_proxy(settings),
        follow_redirects=False,
    ) as client:
        for attempt in range(attempts):
            target = current
            retryable_status: int | None = None
            retry_after: str | None = None
            try:
                for _ in range(_MAX_DOWNLOAD_REDIRECTS + 1):
                    try:
                        target = validate_outbound_url(target)
                    except UnsafeUrlError as exc:
                        raise RuntimeError(f"图像编辑结果地址不允许访问：{exc}") from exc
                    with client.stream("GET", target, follow_redirects=False) as response:
                        if response.is_redirect:
                            location = response.headers.get("location") or ""
                            target = urljoin(target, location)
                            continue
                        if response.status_code in _RETRY_STATUS:
                            retryable_status = response.status_code
                            retry_after = response.headers.get("retry-after")
                            break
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
                else:
                    raise RuntimeError("下载编辑结果失败：重定向次数过多")
            except (httpx.TimeoutException, httpx.NetworkError, httpx.TransportError) as exc:
                last_error = exc
            if retryable_status is not None:
                last_error = RuntimeError(f"下载编辑结果失败：HTTP {retryable_status}")
            if attempt + 1 >= attempts:
                break
            delay = _retry_delay(attempt, None, settings, retry_after=retry_after or "")
            _SLEEP(delay)
    if last_error is not None:
        raise RuntimeError(f"下载编辑结果失败：{last_error}") from last_error
    raise RuntimeError("下载编辑结果失败")


def _decode_response(response: httpx.Response, *, settings: Any | None = None) -> bytes:
    if response.status_code >= 400:
        detail = response.text[:600]
        raise RuntimeError(f"图像编辑接口返回 {response.status_code}：{detail}")
    try:
        data = response.json()
    except ValueError as exc:
        raise RuntimeError("图像编辑接口返回的不是 JSON") from exc
    if not isinstance(data, dict):
        raise RuntimeError("图像编辑接口返回格式不对")
    if data.get("error"):
        error = data.get("error")
        message = error.get("message") if isinstance(error, dict) else error
        raise RuntimeError(f"图像编辑接口报错：{message}")
    items = data.get("data")
    if not isinstance(items, list) or not items:
        # 兼容部分网关把结果放在 output.data / result.data 里
        for key in ("output", "result"):
            nested = data.get(key)
            if isinstance(nested, dict) and isinstance(nested.get("data"), list):
                items = nested.get("data")
                break
    if not isinstance(items, list) or not items:
        raise RuntimeError("图像编辑接口没有返回 data[0]")
    item = items[0] if isinstance(items[0], dict) else {}
    encoded = item.get("b64_json") or item.get("image_base64")
    if encoded:
        raw = str(encoded)
        if raw.startswith("data:") and "," in raw:
            raw = raw.split(",", 1)[1]
        try:
            return base64.b64decode(raw)
        except Exception as exc:
            raise RuntimeError("图像编辑接口返回的 b64_json 无法解码") from exc
    url = item.get("url") or item.get("image_url")
    if url:
        return _download_result_image(str(url), settings if settings is not None else _settings())
    raise RuntimeError("图像编辑接口既没有 b64_json 也没有 url")


def _post_json(
    url: str,
    *,
    payload: dict[str, Any],
    headers: dict[str, str],
    settings: Any,
    timeout: float,
) -> httpx.Response:
    try:
        with build_sync_client(
            timeout=timeout,
            headers=headers,
            proxy=resolve_proxy(settings),
            follow_redirects=False,
        ) as client:
            return _request_with_retry(client, "POST", url, settings=settings, headers=headers, json=payload)
    except RuntimeError:
        raise
    except httpx.HTTPError as exc:
        raise RuntimeError(f"请求图像编辑接口失败：{exc}") from exc


def _edit_openai_compatible(
    image_path: Path, *, base_url: str, api_key: str, model: str, prompt: str, size: str, settings: Any
) -> bytes:
    timeout = float(getattr(settings, "image_edit_timeout_seconds", 120) or 120)
    data_bytes, mime = _image_bytes_and_mime(image_path)
    filename = "upload.png" if mime == "image/png" else "upload.jpg"
    data: dict[str, str] = {
        "model": model,
        "prompt": prompt,
        "n": "1",
    }
    # gpt-image-1 只接受特定尺寸且不返回 url；旧模型/兼容网关各自有默认值。
    # 不发送 response_format，接口返回 b64_json 或 url 都能在 _decode_response 里解码。
    if model.lower().startswith("gpt-image"):
        data["size"] = size if size in {"1024x1024", "1536x1024", "1024x1536", "auto"} else "1024x1024"
    elif size:
        data["size"] = size
    headers = {"Authorization": f"Bearer {api_key}"}
    try:
        with build_sync_client(
            timeout=timeout,
            headers=headers,
            proxy=resolve_proxy(settings),
            follow_redirects=False,
        ) as client:
            response = _request_with_retry(
                client,
                "POST",
                _openai_endpoint(base_url),
                settings=settings,
                headers=headers,
                data=data,
                files={"image": (filename, data_bytes, mime)},
            )
    except RuntimeError:
        raise
    except httpx.HTTPError as exc:
        raise RuntimeError(f"请求图像编辑接口失败：{exc}") from exc
    return _decode_response(response, settings=settings)


def _edit_volcengine(
    image_path: Path, *, base_url: str, api_key: str, model: str, prompt: str, size: str, settings: Any
) -> bytes:
    """火山方舟 Seedream / SeedEdit：JSON 提交 data URL，支持 url 或 b64_json 返回。"""
    timeout = float(getattr(settings, "image_edit_timeout_seconds", 120) or 120)
    data_bytes, mime = _image_bytes_and_mime(image_path)
    encoded = base64.b64encode(data_bytes).decode("ascii")
    payload: dict[str, Any] = {
        "model": model,
        "prompt": prompt,
        "image": f"data:{mime};base64,{encoded}",
        "response_format": "url",
        "watermark": False,
    }
    # 默认的 1024x1024 不传，交给模型自己的最佳尺寸，避免 SeedEdit 等模型拒绝固定尺寸
    if size and size != "1024x1024":
        payload["size"] = size
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    response = _post_json(
        _volcengine_endpoint(base_url),
        payload=payload,
        headers=headers,
        settings=settings,
        timeout=timeout,
    )
    return _decode_response(response, settings=settings)


def _edit_gemini(
    image_path: Path, *, base_url: str, api_key: str, model: str, prompt: str, size: str, settings: Any
) -> bytes:
    """Google Gemini 图像编辑：inlineData 图片 + 文本指令，读取返回图片 part。"""
    timeout = float(getattr(settings, "image_edit_timeout_seconds", 120) or 120)
    data_bytes, mime = _image_bytes_and_mime(image_path)
    encoded = base64.b64encode(data_bytes).decode("ascii")
    payload = {
        "contents": [
            {
                "role": "user",
                "parts": [
                    {"text": prompt},
                    # Gemini REST JSON 使用 camelCase 字段（inlineData / mimeType）
                    {"inlineData": {"mimeType": mime, "data": encoded}},
                ],
            }
        ],
        # 原生图像输出模型需要显式声明模态；老模型/兼容网关会忽略该字段。
        "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]},
    }
    headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}
    response = _post_json(
        _gemini_endpoint(base_url, model),
        payload=payload,
        headers=headers,
        settings=settings,
        timeout=timeout,
    )
    if response.status_code >= 400:
        raise RuntimeError(f"Gemini 图像编辑接口返回 {response.status_code}：{response.text[:600]}")
    try:
        data = response.json()
    except ValueError as exc:
        raise RuntimeError("Gemini 图像编辑接口返回的不是 JSON") from exc
    if isinstance(data, dict) and data.get("error"):
        error = data.get("error") or {}
        raise RuntimeError(f"Gemini 图像编辑接口报错：{error.get('message') if isinstance(error, dict) else error}")
    text_hint = ""
    candidates = data.get("candidates") if isinstance(data, dict) else []
    for candidate in candidates if isinstance(candidates, list) else []:
        content = candidate.get("content") if isinstance(candidate, dict) else None
        parts = content.get("parts") if isinstance(content, dict) else []
        for part in parts if isinstance(parts, list) else []:
            if not isinstance(part, dict):
                continue
            inline = part.get("inlineData") or part.get("inline_data")
            if isinstance(inline, dict) and inline.get("data"):
                try:
                    return base64.b64decode(str(inline["data"]))
                except Exception as exc:
                    raise RuntimeError("Gemini 返回的图片 base64 无法解码") from exc
            if part.get("text"):
                text_hint = str(part["text"])[:300]
    predictions = data.get("predictions") if isinstance(data, dict) else []
    for pred in predictions if isinstance(predictions, list) else []:
        if isinstance(pred, dict) and pred.get("bytesBase64Encoded"):
            return base64.b64decode(str(pred["bytesBase64Encoded"]))
    detail = f"：{text_hint}" if text_hint else ""
    raise RuntimeError(f"Gemini 没有返回图片{detail}")


def edit_image_bytes(
    image_path: Path,
    *,
    prompt: str,
    size: str = "1024x1024",
) -> bytes:
    """按当前配置的 provider 调用语义图像编辑接口，返回图片二进制。"""
    status = provider_status()
    if not status["configured"]:
        provider = status["provider"]
        hint = (
            "IMAGE_EDIT_BASE_URL / IMAGE_EDIT_API_KEY / IMAGE_EDIT_MODEL"
            if provider == "openai"
            else "IMAGE_EDIT_API_KEY / IMAGE_EDIT_MODEL（地址可用默认）"
        )
        raise RuntimeError(f"未配置图像编辑模型（provider={provider}）：请设置 {hint}")
    settings = _settings()
    provider = status["provider"]
    base_url = _validated_base_url(provider)
    api_key = (getattr(settings, "image_edit_api_key", "") or "").strip()
    model = status["model"]
    if provider == "volcengine":
        return _edit_volcengine(
            image_path, base_url=base_url, api_key=api_key, model=model, prompt=prompt, size=size, settings=settings
        )
    if provider == "gemini":
        return _edit_gemini(
            image_path, base_url=base_url, api_key=api_key, model=model, prompt=prompt, size=size, settings=settings
        )
    return _edit_openai_compatible(
        image_path, base_url=base_url, api_key=api_key, model=model, prompt=prompt, size=size, settings=settings
    )