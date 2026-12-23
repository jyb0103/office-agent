"""联网取素材：把公开可直链的图片 / 视频 / 音频下载进当前会话，变成成片能用的素材。

## 为什么要有这个工具

用户没上传素材时，模型过去只能退回「纯文字 + 动态图形」，成片整屏都是字——
2026-12-18 用户验收时原话：「河南美食宣传片完全压根就没法看，纯文字且各个部分
安排的不合理」。缺素材不该等于没画面，但模型手里没有「把网上那张图变成会话素材」
的通道，只能干瞪眼。

现在缺素材的流程是固定的四步：

1. 先问用户手上有没有素材（照片 / 视频 / 图包）；
2. 用户说没有、或直接说「你找」→ `web.search` 找**可直链**的公开图片；
3. 用本工具把链接下载成会话素材（下载成功才会登记产物）；
4. `media.create_video` 的 `assets` / 分镜 `asset` 直接引用返回的文件名。

## 安全边界（不要放宽）

- 只收 `http` / `https`；域名解析出的地址落在内网 / 回环 / 链路本地 / 保留段一律拒绝
  ——这是个会替用户发 HTTP 请求的工具，不做 SSRF 防护等于把内网暴露给模型。
- 只收格式表（`domain.media.MEDIA_SPECS`）里认识的图片 / 视频 / 音频后缀，
  按 URL 后缀与 `Content-Type` 双重判定；两者都对不上就拒绝，不猜。
- 单文件体积上限：图片 15MB、视频 / 音频 60MB，边下边算，超了立刻断并删半成品。
- 一次最多 6 个链接；只往产物目录写新文件，不碰任何已有文件。
- 重定向后要**重新**校验最终地址：302 跳到内网是这类工具最常见的绕过方式。
"""

from __future__ import annotations

import ipaddress
import socket
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote, urlparse

import httpx

from ...core.utils import new_id, now_iso, sha256_file
from ...domain.entities import Artifact
from ...domain.enums import ArtifactType
from ...domain.media import (
    KIND_AUDIO,
    KIND_IMAGE,
    KIND_VIDEO,
    MEDIA_SPECS,
    media_kind,
    media_spec,
)
from ..spec import EFFECT_OUTPUT, ToolContext, tool

#: 一次调用最多下载几个链接。模型很容易「顺手多给几个」，给它一个硬上限。
MAX_URLS = 6
#: 单文件体积上限（字节）。图片给 15MB，视频 / 音频给 60MB——成片素材要的是画质，
#: 但一个 300MB 的原始视频下载进来既慢又会把产物目录撑爆。
MAX_IMAGE_BYTES = 15 * 1024 * 1024
MAX_MEDIA_BYTES = 60 * 1024 * 1024
#: 单个链接的连接 / 读取超时（秒）。
TIMEOUT_SECONDS = 20.0
#: 一轮里「整次调用一个都没取到」累计到这个次数就喊停。
#:
#: 2026-12-18 的真实事故：视频2 连着试了 12 轮、换了 4 个图源代理，把 100 万 token
#: 预算烧光，最后交出 3 张图还回复「做好了」。联网取不到素材基本都是环境问题
#: （搜索不可用 / 目标站点连不上），再试一百次也一样——所以这里给硬上限。
MAX_FAILED_CALLS = 3

#: 占位图 / 随机图服务：能下载成功，但内容跟主题毫无关系。
#:
#: 同一次验收里模型把 `picsum.photos` 的随机图和维基的 `Example.jpg` 当成「粽子」
#: 素材收下，还拿去成片。格式、体积、安全都合法，只有内容不对——所以要按域名拦。
_PLACEHOLDER_HOSTS = frozenset(
    {
        "picsum.photos",
        "www.picsum.photos",
        "lorempixel.com",
        "www.lorempixel.com",
        "loremflickr.com",
        "www.loremflickr.com",
        "lorem.space",
        "api.lorem.space",
        "placehold.co",
        "www.placehold.co",
        "placehold.it",
        "placeholdimg.com",
        "dummyimage.com",
        "via.placeholder.com",
        "fakeimg.pl",
        "lorem-ipsum.com",
        # 2026-12-20 R89 实测：模型从 Vecteezy 下载的封面图带满屏重复水印，
        # 不能只靠提示词约束，常见付费图库/预览站一律按域名拦掉。
        "vecteezy.com", "www.vecteezy.com", "shutterstock.com", "www.shutterstock.com",
        "dreamstime.com", "www.dreamstime.com", "istockphoto.com", "www.istockphoto.com",
        "gettyimages.com", "www.gettyimages.com", "alamy.com", "www.alamy.com",
        "depositphotos.com", "www.depositphotos.com", "123rf.com", "www.123rf.com",
        "freepik.com", "www.freepik.com", "stocksy.com", "www.stocksy.com",
        "stock.adobe.com", "adobestock.com", "www.adobestock.com",
    }
)
#: 文件名里带这些词的多半是示例图 / 占位图，同样不收。
_PLACEHOLDER_STEMS = ("example", "placeholder", "sample", "dummy", "lorem", "test-image")

_ALLOWED_KINDS = {KIND_IMAGE, KIND_VIDEO, KIND_AUDIO}

#: MIME → 后缀。只收图片 / 视频 / 音频，顺序按格式表声明，同 MIME 取先声明的那个。
_MIME_TO_EXT: dict[str, str] = {}
for _spec in MEDIA_SPECS:
    if _spec.kind not in _ALLOWED_KINDS:
        continue
    for _mime in _spec.mimes:
        _MIME_TO_EXT.setdefault(_mime, _spec.ext)

_USER_AGENT = "office-agent/1.0 (asset fetch; +https://localhost)"

#: 唯一实测能通的图片代理（2026-12-18 实测：Wikimedia / Openverse / loremflickr /
#: source.unsplash 等在本机全部超时或 401/404/503，只有 images.weserv.nl 能下成功）。
#: 很多图源有防盗链（403）或连接超时，直链拿不到时自动用它再取一次。
#: 代理域名是写死的，不接受用户输入，所以不需要像直链那样做 SSRF 解析校验；
#: 被代理的原链接在进来之前已经过 `_is_public_host` 校验。
WESERV_PROXY_PREFIX = "https://images.weserv.nl/?url="
_WESERV_HOST = "images.weserv.nl"


def _proxy_url(url: str) -> str:
    """把原链接包成 weserv 代理链接：`host/path[?query]` 整体放进 url 参数。"""
    parsed = urlparse(url)
    target = f"{parsed.netloc}{parsed.path}"
    if parsed.query:
        target = f"{target}?{parsed.query}"
    return f"{WESERV_PROXY_PREFIX}{quote(target, safe='')}"


def _is_public_host(host: str) -> tuple[bool, str]:
    """域名解析出来的地址是否全部在公网。返回 `(是否放行, 拒绝原因)`。"""
    name = str(host or "").strip().lower()
    if not name:
        return False, "链接缺少主机名"
    if name in {"localhost", "localhost.localdomain"} or name.endswith(".local"):
        return False, "内网主机名不允许下载"
    try:
        infos = socket.getaddrinfo(name, None)
    except OSError as exc:
        return False, f"解析不了这个域名：{exc}"
    for info in infos:
        address = str(info[4][0])
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            return False, f"无法识别的地址：{address}"
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_multicast
            or ip.is_unspecified
        ):
            return False, f"指向内网地址（{address}），不允许下载"
    return True, ""


def _pick_ext(url: str, content_type: str) -> str:
    """按 URL 后缀与 Content-Type 判定后缀；都对不上返回空串。"""
    path_ext = Path(unquote(urlparse(url).path)).suffix.lower()
    if media_spec(path_ext) and media_kind(path_ext) in _ALLOWED_KINDS:
        return path_ext
    key = str(content_type or "").split(";", 1)[0].strip().lower()
    return _MIME_TO_EXT.get(key, "")


def _stem_of(url: str, index: int) -> str:
    """给下载下来的文件起个能看懂的名字：优先用 URL 里的文件名。"""
    raw = Path(unquote(urlparse(url).path)).stem.strip()
    cleaned = "".join(
        ch for ch in raw if ch.isalnum() or ch in "-_" or "\u4e00" <= ch <= "\u9fff"
    ).strip("._-")
    return (cleaned or f"asset{index + 1}")[:60]


def _parse_urls(raw: Any) -> list[str]:
    if isinstance(raw, str):
        items = [raw]
    elif isinstance(raw, (list, tuple)):
        items = [str(item) for item in raw]
    else:
        return []
    seen: set[str] = set()
    urls: list[str] = []
    for item in items:
        url = item.strip()
        if not url or url in seen:
            continue
        seen.add(url)
        urls.append(url)
    return urls


def _download_once(
    client: Any,
    ctx: ToolContext,
    url: str,
    fetch_url: str,
    index: int,
    *,
    via_proxy: bool,
) -> tuple[dict[str, Any] | None, str, bool]:
    """下载一个链接。

    返回 `(素材结果或 None, 错误说明, 是否值得走 weserv 代理重试)`。
    `url` 是用户给的原链接（记进 source_url / 文件名），`fetch_url` 是这次真正请求的地址。
    """
    target: Path | None = None
    try:
        with client.stream("GET", fetch_url) as response:
            if response.status_code >= 400:
                return None, f"下载失败：HTTP {response.status_code}", True
            final_host = (response.url.host or "").strip().lower()
            # 重定向之后要重新验一遍最终地址：302 跳进内网是最常见的绕过。
            # 走 weserv 时，代理自己的域名是写死的，跳过 DNS 校验（也不受本机 DNS 影响）；
            # 一旦它跳到别的域名，仍按直链标准重新校验。
            if not (via_proxy and final_host == _WESERV_HOST):
                final_allowed, final_reason = _is_public_host(final_host)
                if not final_allowed:
                    return None, f"跳转后{final_reason}", False
            content_type = str(response.headers.get("content-type") or "")
            ext = _pick_ext(str(response.url), content_type)
            if not ext:
                return (
                    None,
                    "不是图片 / 视频 / 音频（可能是网页或接口返回），请换成能直接下载的文件直链",
                    False,
                )
            kind = media_kind(ext) or ""
            limit = MAX_IMAGE_BYTES if kind == KIND_IMAGE else MAX_MEDIA_BYTES
            target = ctx.storage.new_artifact_path(f"{_stem_of(url, index)}{ext}")
            total = 0
            with open(target, "wb") as handle:
                for chunk in response.iter_bytes():
                    total += len(chunk)
                    if total > limit:
                        raise ValueError(
                            f"文件超过上限（{'图片 15MB' if kind == KIND_IMAGE else '视频 / 音频 60MB'}）"
                        )
                    handle.write(chunk)
        if total <= 0:
            raise ValueError("下载到的内容是空的")
        parsed = urlparse(url)
        extra: dict[str, Any] = {
            "source": "web",
            "source_url": url,
            "source_host": parsed.hostname or "",
            "fetched_at": now_iso(),
            "kind": kind,
        }
        if via_proxy:
            extra["fetched_via"] = "weserv"
            extra["proxy_url"] = fetch_url
        artifact = Artifact(
            id=new_id("art"),
            thread_id=ctx.thread_id,
            run_id=ctx.run_id,
            type=ArtifactType.IMAGE if kind == KIND_IMAGE else ArtifactType.VIDEO,
            filename=target.name,
            path=str(target),
            size=target.stat().st_size,
            sha256=sha256_file(target),
            content_type=content_type or "",
            created_at=now_iso(),
            extra=extra,
        )
        ctx.artifacts.add(artifact)
        ctx.register_artifact(artifact)
        item: dict[str, Any] = {
            "name": target.name,
            "artifact_id": artifact.id,
            "kind": kind,
            "bytes": artifact.size,
            "content_type": artifact.content_type,
            "source_url": url,
        }
        if via_proxy:
            item["fetched_via"] = "weserv"
        return item, "", False
    except ValueError as exc:
        # 体积超限 / 空文件：不是网络问题，换代理也没用。
        if target is not None:
            try:
                target.unlink(missing_ok=True)
            except OSError:
                pass
        return None, f"下载失败：{exc}", False
    except Exception as exc:  # 半成品不能留在产物目录里
        if target is not None:
            try:
                target.unlink(missing_ok=True)
            except OSError:
                pass
        return None, f"下载失败：{exc}", True


@tool(
    "media.fetch_asset",
    "把公开可直链的图片 / 视频 / 音频下载进当前会话，变成可以做视频、文档的素材。"
    "用于用户手上没有素材、但成片必须有画面的场景：先问用户有没有素材，用户没有或说"
    "「你找」时，用 web.search 找到能直接下载的公开图片链接（.jpg/.png/.webp/.mp4 等），"
    "再把链接交给本工具。下载成功后会登记成会话素材，返回的 name 可以直接写进 "
    "media.create_video 的 assets 或分镜的 asset。最多 6 个链接；只收图片 / 视频 / 音频，"
    "内网地址、非直链页面（HTML）、占位图 / 随机图服务（picsum、loremflickr 等）会被拒绝。"
    "直链被目标站点拒绝（403 防盗链 / 超时 / 连接失败）时会**自动经 images.weserv.nl "
    "图片代理再取一次**，返回里带 fetched_via=weserv 表示走了代理；不用自己拼代理链接。"
    "**一轮里连续 3 次一个素材都没取到，本工具会直接喊停**：那时别再换图源重试，"
    "如实告诉用户卡在哪（搜索没结果 / 站点连不上 / 只能猜文件名），请他给素材或换主题，"
    "不要用纯文字片糊过去，也不要谎称已经做好。素材来自公开网络，交付时要把来源链接告诉用户。",
    risk="high",
    effect=lambda _args: EFFECT_OUTPUT,
)
def fetch_asset(ctx: ToolContext, urls: list[str]) -> dict[str, Any]:
    wanted = _parse_urls(urls)
    if not wanted:
        return {"ok": False, "error": "urls 不能为空：把要下载的图片 / 视频直链放进数组里"}
    if len(wanted) > MAX_URLS:
        return {
            "ok": False,
            "error": f"一次最多下载 {MAX_URLS} 个链接，这次给了 {len(wanted)} 个；先挑最要紧的",
        }
    # 已经连续失败够多次：再试也是白烧 token，直接喊停，让模型回头跟用户说清楚。
    if ctx.asset_fetch_failures >= MAX_FAILED_CALLS:
        return {
            "ok": False,
            "error": (
                f"这一轮已经连续 {ctx.asset_fetch_failures} 次一个素材都没取到，别再试了。"
                "联网取不到素材基本都是环境问题（搜索不可用 / 目标站点连不上 / 链接是猜的），"
                "换图源、换代理都不会变好。现在该做的是：停手，如实告诉用户卡在哪一步"
                "（搜索没结果 / 站点连不上 / 只能猜文件名），请他给素材或换个主题；"
                "不要用纯文字片糊过去，也不要谎称已经做好。"
            ),
            "failed": [],
            "_summary": "联网取素材已连续失败，停止重试",
        }

    assets: list[dict[str, Any]] = []
    failed: list[dict[str, str]] = []
    with httpx.Client(
        timeout=TIMEOUT_SECONDS,
        follow_redirects=True,
        headers={"User-Agent": _USER_AGENT},
    ) as client:
        for index, url in enumerate(wanted):
            parsed = urlparse(url)
            if parsed.scheme not in ("http", "https"):
                failed.append({"url": url, "error": "只支持 http / https 链接"})
                continue
            host = (parsed.hostname or "").strip().lower()
            if host in _PLACEHOLDER_HOSTS:
                failed.append(
                    {
                        "url": url,
                        "error": f"{host} 是随机图 / 占位图服务，下载下来跟主题没关系，换真实图片来源",
                    }
                )
                continue
            stem = Path(unquote(parsed.path)).stem.strip().lower()
            if stem and any(mark in stem for mark in _PLACEHOLDER_STEMS):
                failed.append(
                    {
                        "url": url,
                        "error": "文件名看着像示例图 / 占位图（example / placeholder / sample…），换一张真实素材",
                    }
                )
                continue
            allowed, reason = _is_public_host(parsed.hostname or "")
            if not allowed:
                failed.append({"url": url, "error": reason})
                continue
            result, error, retryable = _download_once(client, ctx, url, url, index, via_proxy=False)
            # 直链拿不到自动走唯一实测能通的 weserv 代理再取一次。
            if result is None and retryable:
                proxy = _proxy_url(url)
                proxy_result, proxy_error, _ = _download_once(
                    client, ctx, url, proxy, index, via_proxy=True
                )
                if proxy_result is not None:
                    result = proxy_result
                else:
                    error = f"{error}；走 weserv 代理重试也没成功：{proxy_error}"
            if result is None:
                failed.append({"url": url, "error": error})
            else:
                assets.append(result)

    if not assets:
        ctx.asset_fetch_failures += 1
        remaining = MAX_FAILED_CALLS - ctx.asset_fetch_failures
        hint = (
            f"这是本轮第 {ctx.asset_fetch_failures} 次一个都没取到"
            + (
                f"，再失败 {remaining} 次就不要再试了。"
                if remaining > 0
                else "，别再试了：停手，如实告诉用户卡在哪，请他给素材或换主题。"
            )
        )
        return {
            "ok": False,
            "error": "一个素材都没下载成功",
            "failed": failed,
            "hint": hint,
            "_summary": "联网取素材失败",
        }
    ctx.asset_fetch_failures = 0
    return {
        "ok": True,
        "assets": assets,
        "failed": failed,
        "note": "素材来自公开网络：交付时把 source_url 一并告诉用户，商用前请自行确认版权。",
        "_summary": f"已下载 {len(assets)} 个素材" + (f"，{len(failed)} 个失败" if failed else ""),
    }
