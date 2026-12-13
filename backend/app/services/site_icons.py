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
from urllib.parse import urljoin

import httpx

from ..core.config import get_settings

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

#: 真正该挡的是本机和链路本地（云元数据 169.254.169.254 就在这一段）。
#: 私有网段刻意放行：校园网、企业内网常把自有站点解析到 192.168/10 段，
#: 用户自己本来就能访问，后端代抓不该比用户权限更小。
_DENY_NETS = [
    ipaddress.ip_network(net)
    for net in ("127.0.0.0/8", "169.254.0.0/16", "0.0.0.0/8", "::1/128", "fe80::/10")
]


def _blocked(addr_text: str) -> bool:
    try:
        addr = ipaddress.ip_address(addr_text)
    except ValueError:
        return True
    return any(addr in net for net in _DENY_NETS)


def _cache_root() -> Path:
    root = Path(get_settings().artifact_dir).resolve().parent / "site_icons"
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


def _looks_like_image(content_type: str, body: bytes) -> bool:
    if content_type.startswith("image/"):
        return True
    # 有些站把 ico 标成 application/octet-stream，用文件头兜一下。
    return body[:4] in (b"\x00\x00\x01\x00", b"\x89PNG", b"GIF8") or body[:5] == b"<?xml"


def _download(client: httpx.Client, url: str) -> tuple[bytes, str] | None:
    try:
        resp = client.get(url)
    except httpx.HTTPError:
        return None
    if resp.status_code != 200:
        return None
    body = resp.content
    if not body or len(body) > _MAX_BYTES:
        return None
    content_type = (resp.headers.get("content-type") or "").split(";")[0].strip().lower()
    if "html" in content_type:
        return None
    if not _looks_like_image(content_type, body):
        return None
    return body, content_type or "image/x-icon"


def _grab(host: str) -> tuple[bytes, str] | None:
    base = f"https://{host}/"
    with httpx.Client(
        timeout=httpx.Timeout(6.0, connect=4.0),
        follow_redirects=True,
        headers={"User-Agent": _UA, "Accept-Language": "zh-CN,zh;q=0.9"},
    ) as client:
        try:
            page = client.get(base)
            if page.status_code == 200:
                html = page.text[:_MAX_HTML]
                for tag in _ICON_LINK_RE.findall(html):
                    match = _HREF_RE.search(tag)
                    if not match:
                        continue
                    found = _download(client, urljoin(base, match.group(1)))
                    if found:
                        return found
        except httpx.HTTPError:
            pass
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
