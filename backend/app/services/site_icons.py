"""站点图标（favicon）抓取与缓存。

执行明细要按站点显示图标。让浏览器直接去请求每个检索结果站点的 favicon
有两个问题：把用户 IP 暴露给一堆陌生站点；首屏会因一串 404 / 超时抖动。
这里改成后端代抓、按域名落盘缓存，前端只请求本机接口。

抓取顺序：首页 `<link rel="icon">` → `/favicon.ico`。两者都没有就负缓存
一天，避免同一个没图标的站在每次运行里被反复打。缓存命中直接返回字节，
不再联网。
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import re
import socket
import threading
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx

from ..core.config import get_settings
from ..infra.http import build_sync_client

#: 首页里找图标的 link 标签；rel 可能是 "icon"、"shortcut icon"、"apple-touch-icon"。
_ICON_LINK_RE = re.compile(
    r"""<link[^>]+rel=["'][^"']*(?:icon)[^"']*["'][^>]*>""",
    re.I,
)
_HREF_RE = re.compile(r"""href=["']([^"']+)["']""", re.I)

#: 图标不该超过这个体积；超过的多半是误抓的整页或大图。
_MAX_BYTES = 200 * 1024
#: 首页只读前 200KB 找 link，避免把整站拖下来。
_MAX_HTML = 200 * 1024

_TTL_OK = 30 * 24 * 3600
#: 抓空一次先歇六小时：同一批任务里别反复打同一个没图标的站。
_TTL_MISS = 6 * 3600
#: 连续抓不到这么多次，就当这个站确实没有图标，不再联网。
#: 教育机构的子站常年不配 icon link，一次一次重试纯属浪费。
_MAX_FAILURES = 3
#: 放弃之后多久再给一次机会。三个月足够长，又不至于永远不再看。
_TTL_GIVE_UP = 90 * 24 * 3600
_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0"
)

#: 按主机名分锁：不同站点各抓各的，同站点不重复抓。
#: 用一把全局锁会把并行请求串成一条线，四个站点就要排队等四十秒。
_host_locks: dict[str, threading.Lock] = {}
_host_locks_guard = threading.Lock()


def _lock_for(host: str) -> threading.Lock:
    with _host_locks_guard:
        lock = _host_locks.get(host)
        if lock is None:
            lock = threading.Lock()
            _host_locks[host] = lock
        return lock

#: host 来自检索结果，属于不可信输入；后端代抓不能成为探测本机 / 内网 /
#: 云元数据的跳板。只接受公网单播地址（is_global）：私有网段、回环、链路本地、
#: 组播、保留段一律拒绝。私有网段图标按抓取失败缓存，不影响页面展示。
_ALLOWED_IMAGE_TYPES = {
    "image/png",
    "image/jpeg",
    "image/jpg",
    "image/gif",
    "image/webp",
    "image/bmp",
    "image/x-icon",
    "image/vnd.microsoft.icon",
    "image/avif",
}
_MAX_REDIRECTS = 3


def _blocked(addr_text: str) -> bool:
    try:
        addr = ipaddress.ip_address(addr_text)
    except ValueError:
        return True
    mapped = getattr(addr, "ipv4_mapped", None)
    if mapped is not None:
        addr = mapped
    return not addr.is_global


def _cache_root() -> Path:
    # 跟随设置页的 artifacts 目录覆盖，避免缓存写到已被替换的旧盘符/旧路径。
    root = get_settings().artifacts_path.resolve().parent / "site_icons"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _key(host: str) -> str:
    return hashlib.sha1(host.encode("utf-8")).hexdigest()[:16]


def _cache_paths(host: str) -> tuple[Path, Path]:
    root = _cache_root()
    key = _key(host)
    return root / f"{key}.bin", root / f"{key}.json"


def _safe_host(raw: str) -> str:
    """只接受公网主机名；挡掉内网、回环和端口。

    host 来自检索结果，属于不可信输入。后端代抓等于替用户发起请求，
    不校验就会变成打内网的跳板。
    """
    host = (raw or "").strip().lower().strip(".")
    if not host or len(host) > 253:
        return ""
    if any(part in host for part in ("/", "\\", "@", "?", "#", ":")):
        return ""
    if not re.fullmatch(r"[a-z0-9.-]+", host):
        return ""
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None:
        return "" if _blocked(host) else host
    if host in {"localhost", "localhost.localdomain"}:
        return ""
    if "." not in host:
        return ""
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return ""
    for info in infos:
        if _blocked(info[4][0]):
            return ""
    return host


def _safe_url(url: str) -> str:
    """校验跳转/图标地址：只允许 http/https、标准端口与公网主机。"""
    try:
        parsed = urlparse((url or "").strip())
        if parsed.scheme not in ("http", "https"):
            return ""
        if parsed.port not in (None, 80, 443):
            return ""
        host = _safe_host(parsed.hostname or "")
    except ValueError:
        return ""
    if not host:
        return ""
    return parsed.geturl()


def _sniff_image(body: bytes) -> str:
    """按文件头识别栅格图，返回可安全回给浏览器的 MIME；识别不了返回空串。

    不能只信服务端 Content-Type：攻击者可以把 HTML/JS 标成 image/png，
    由同源接口返回后造成 sniff 型 XSS。
    """
    head = body[:16]
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if head.startswith(b"RIFF") and head[8:12] == b"WEBP":
        return "image/webp"
    if head.startswith(b"BM"):
        return "image/bmp"
    if head[:4] in (b"\x00\x00\x01\x00", b"\x00\x00\x02\x00"):
        return "image/x-icon"
    if len(head) >= 12 and head[4:8] == b"ftyp" and head[8:12] in (b"avif", b"avis"):
        return "image/avif"
    return ""


def _looks_like_image(content_type: str, body: bytes) -> bool:
    if content_type and content_type not in _ALLOWED_IMAGE_TYPES:
        return False
    return bool(_sniff_image(body))


def _read_limited(
    client: httpx.Client, url: str, *, max_bytes: int, truncate: bool = False
) -> tuple[str, str, bytes] | None:
    """手动跟随重定向并限制响应体：每一跳都重新校验目标地址，流式读取不整包进内存。"""
    current = _safe_url(url)
    if not current:
        return None
    for _ in range(_MAX_REDIRECTS + 1):
        try:
            with client.stream("GET", current, follow_redirects=False) as resp:
                if resp.is_redirect:
                    location = resp.headers.get("location") or ""
                    current = _safe_url(urljoin(current, location))
                    if not current:
                        return None
                    continue
                chunks: list[bytes] = []
                total = 0
                for chunk in resp.iter_bytes():
                    if not chunk:
                        continue
                    if total + len(chunk) > max_bytes:
                        if not truncate:
                            return None
                        chunks.append(chunk[: max_bytes - total])
                        total = max_bytes
                        break
                    chunks.append(chunk)
                    total += len(chunk)
                content_type = (
                    (resp.headers.get("content-type") or "").split(";")[0].strip().lower()
                )
                return str(resp.status_code), content_type, b"".join(chunks)
        except httpx.HTTPError:
            return None
    return None


def _download(client: httpx.Client, url: str) -> tuple[bytes, str] | None:
    fetched = _read_limited(client, url, max_bytes=_MAX_BYTES)
    if fetched is None:
        return None
    status, content_type, body = fetched
    if status != "200" or not body:
        return None
    if content_type not in _ALLOWED_IMAGE_TYPES and content_type:
        return None
    if not _looks_like_image(content_type, body):
        return None
    return body, _sniff_image(body) or "image/x-icon"


def _grab(host: str) -> tuple[bytes, str] | None:
    base = f"https://{host}/"
    with build_sync_client(
        timeout=httpx.Timeout(6.0, connect=4.0),
        headers={"User-Agent": _UA, "Accept-Language": "zh-CN,zh;q=0.9"},
        follow_redirects=False,
    ) as client:
        fetched = _read_limited(client, base, max_bytes=_MAX_HTML, truncate=True)
        if fetched is not None and fetched[0] == "200":
            content_type, raw = fetched[1], fetched[2]
            if "html" in content_type or not content_type:
                html = raw.decode("utf-8", errors="ignore")
                for tag in _ICON_LINK_RE.findall(html):
                    match = _HREF_RE.search(tag)
                    if not match:
                        continue
                    found = _download(client, urljoin(base, match.group(1)))
                    if found:
                        return found
        for path in ("favicon.ico", "favicon.png"):
            found = _download(client, base + path)
            if found:
                return found
    return None


def _read_meta(meta_path: Path) -> dict[str, object]:
    if not meta_path.exists():
        return {}
    try:
        meta = json.loads(meta_path.read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    return meta if isinstance(meta, dict) else {}


def _write_meta(meta_path: Path, meta: dict[str, object]) -> None:
    try:
        meta_path.write_text(json.dumps(meta), "utf-8")
    except OSError:
        # 缓存写不进去不该让整个请求失败，最多下次再抓一遍。
        pass


def get_icon(host: str) -> tuple[bytes, str] | None:
    """按主机名取图标；命中缓存直接回，缺失返回 None。

    失败不是无限重试：每次抓空把 `failures` 记一笔，连续 `_MAX_FAILURES`
    次之后按「这个站没有图标」处理，三个月内不再联网。抓不到就回字母，
    这是常态而不是异常——教育机构的子站基本不配 icon link。
    """
    safe = _safe_host(host)
    if not safe:
        return None
    bin_path, meta_path = _cache_paths(safe)

    with _lock_for(safe):
        meta = _read_meta(meta_path)
        age = time.time() - float(meta.get("saved_at") or 0)  # type: ignore[arg-type]
        ok = bool(meta.get("ok"))
        failures = int(meta.get("failures") or 0)  # type: ignore[arg-type]

        if ok:
            if age < _TTL_OK:
                try:
                    return bin_path.read_bytes(), str(meta.get("content_type") or "image/x-icon")
                except OSError:
                    pass
        elif failures >= _MAX_FAILURES:
            # 已经放弃这个站：不再联网，也不再改计数。
            if age < _TTL_GIVE_UP:
                return None
        elif age < _TTL_MISS:
            return None

        found = _grab(safe)
        if found is None:
            _write_meta(
                meta_path,
                {
                    "host": safe,
                    "ok": False,
                    "failures": failures + 1,
                    "saved_at": time.time(),
                },
            )
            bin_path.unlink(missing_ok=True)
            return None

        body, content_type = found
        try:
            bin_path.write_bytes(body)
        except OSError:
            return body, content_type
        _write_meta(
            meta_path,
            {
                "host": safe,
                "ok": True,
                "failures": 0,
                "content_type": content_type,
                "saved_at": time.time(),
            },
        )
        return body, content_type


__all__ = ["get_icon"]
