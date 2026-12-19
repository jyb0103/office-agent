"""在线配图检索与下载（PPT 图片杂志引擎共用）。

不依赖付费图片 API：直接读取 Bing 图片搜索结果页里的原图直链（murl），
下载后用 Pillow 做尺寸/比例/重复校验，统一转成 JPEG 缓存到
`data/cache/web_images/`。失败时返回 None，让上层回退而不是卡死生成。
"""

from __future__ import annotations

import hashlib
import html
import io
import json
import re
import time
from pathlib import Path
from typing import Any, Iterable

import httpx
from PIL import Image

_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
_HEADERS = {"User-Agent": _UA, "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.6"}
_CACHE_DIR = Path(__file__).resolve().parents[3] / "data" / "cache" / "web_images"

_MURL_RE = re.compile(r"&quot;murl&quot;:&quot;(.*?)&quot;")
_PURL_RE = re.compile(r"&quot;purl&quot;:&quot;(.*?)&quot;")
_TURL_RE = re.compile(r"&quot;turl&quot;:&quot;(.*?)&quot;")
_T_RE = re.compile(r"&quot;t&quot;:&quot;(.*?)&quot;")
_BAD_EXT = (".gif", ".svg", ".ico", ".webp")


def cache_dir() -> Path:
    _CACHE_DIR.mkdir(parents=True, exist_ok=True)
    return _CACHE_DIR


def _clean_url(value: str) -> str:
    raw = html.unescape(str(value or "")).strip().replace("\\/", "/")
    if raw.startswith("//"):
        raw = "https:" + raw
    return raw


def _search_baidu_images(q: str, timeout: float = 8.0) -> list[dict[str, str]]:
    params = {
        "tn": "resultjson_com", "logid": "", "ipn": "rj", "ct": "201326592", "is": "",
        "fp": "result", "fr": "", "word": q, "queryWord": q, "cl": 2, "lm": -1,
        "ie": "utf-8", "oe": "utf-8", "adpicid": "", "st": -1, "z": "", "ic": "",
        "hd": "", "latest": "", "copyright": "", "s": "", "se": "", "tab": "",
        "width": "", "height": "", "face": 0, "istype": 2, "qc": "", "nc": 1,
        "expermode": "", "nojc": "", "isAsync": "", "pn": 0, "rn": 30,
        "gsm": "1e", "time": "", "t": "", "applid": "", "f": "", "fmt": "json",
    }
    headers = {**_HEADERS, "Referer": "https://image.baidu.com/"}
    try:
        with httpx.Client(headers=headers, timeout=timeout, follow_redirects=True) as client:
            resp = client.get("https://image.baidu.com/search/acjson", params=params)
            resp.raise_for_status()
            data = resp.json().get("data") or []
    except Exception:  # noqa: BLE001
        return []
    out: list[dict[str, str]] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        thumb = str(item.get("middleURL") or item.get("thumbURL") or "").strip()
        if not thumb.startswith(("http://", "https://")):
            continue
        repl = item.get("replaceUrl") or []
        page = ""
        if isinstance(repl, list) and repl and isinstance(repl[0], dict):
            page = str(repl[0].get("FromURL") or repl[0].get("FromUrl") or "").strip()
        out.append(
            {
                "url": thumb,
                "page": page,
                "thumb": thumb,
                "title": html.unescape(str(item.get("fromPageTitleEnc") or ""))[:120],
            }
        )
    return out


def _search_bing_images(q: str, timeout: float = 5.0) -> list[dict[str, str]]:
    try:
        with httpx.Client(headers=_HEADERS, timeout=timeout, follow_redirects=True) as client:
            resp = client.get(
                "https://www.bing.com/images/search",
                params={"q": q, "form": "HDRSC2", "first": "1"},
            )
            resp.raise_for_status()
            text = resp.text
    except Exception:  # noqa: BLE001
        return []
    murls = _MURL_RE.findall(text)
    purls = _PURL_RE.findall(text)
    turls = _TURL_RE.findall(text)
    titles = _T_RE.findall(text)
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for i, raw_url in enumerate(murls):
        url = _clean_url(raw_url)
        low = url.lower().split("?")[0]
        if not url.startswith(("http://", "https://")) or any(low.endswith(ext) for ext in _BAD_EXT):
            continue
        if url in seen:
            continue
        seen.add(url)
        out.append(
            {
                "url": url,
                "page": _clean_url(purls[i]) if i < len(purls) else "",
                "thumb": _clean_url(turls[i]) if i < len(turls) else "",
                "title": html.unescape(titles[i])[:120] if i < len(titles) else "",
            }
        )
    return out


def search_images(query: str, limit: int = 12, timeout: float = 8.0) -> list[dict[str, str]]:
    """检索图片（百度图片 JSON 为主、Bing 图片为备），返回 `{url, page, thumb, title}`。"""
    q = str(query or "").strip()
    if not q:
        return []
    # 公式表 / 教材扫描页 / 习题答案类检索词只会把满屏黑字白纸的截图塞进幻灯片，直接不查
    if re.search(r"公式表|公式大全|定理证明|推导过程|教材|课本|电子版|习题|试卷|答案|课件|知识点总结", q):
        return []
    key = hashlib.sha1(("baidu|" + q).encode("utf-8")).hexdigest()
    cache_file = cache_dir() / f"q_{key}.json"
    if cache_file.is_file():
        try:
            cached = json.loads(cache_file.read_text(encoding="utf-8"))
            if isinstance(cached, list) and cached:
                return cached[:limit]
        except Exception:  # noqa: BLE001
            pass
    out = _search_baidu_images(q, timeout=timeout)
    if not out:
        out = _search_bing_images(q, timeout=min(timeout, 5.0))
    if out:
        try:
            cache_file.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
    return out[:limit]


def _normalize_image_bytes(blob: bytes, *, min_w: int, min_h: int, prefer_landscape: bool) -> tuple[bytes, int, int] | None:
    try:
        img = Image.open(io.BytesIO(blob))
        img.load()
        w, h = img.size
    except Exception:  # noqa: BLE001
        return None
    if w < min_w or h < min_h:
        return None
    ratio = w / max(h, 1)
    if ratio < 0.55 or ratio > 2.6:
        return None
    if prefer_landscape and ratio < 1.15:
        return None
    if img.mode != "RGB":
        img = img.convert("RGB")
    # 过滤纯白底截图、教材扫描页：平均亮度过高或对比度过低都不要
    try:
        from PIL import ImageStat

        gray = img.convert("L").resize((96, 96))
        stat = ImageStat.Stat(gray)
        if stat.mean[0] > 233 or stat.stddev[0] < 13:
            return None
        pixels = list(gray.getdata())
        white_ratio = sum(1 for v in pixels if v >= 228) / max(1, len(pixels))
        # 大面积白底 + 高对比黑字：典型教材扫描 / 公式表 / 网页截图
        if white_ratio >= 0.62 and (white_ratio >= 0.72 or stat.stddev[0] >= 42):
            return None
    except Exception:  # noqa: BLE001
        pass
    # 控制体积并剥掉 EXIF/透明通道，最大边 1800
    if max(img.size) > 1800:
        img.thumbnail((1800, 1800), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=86, optimize=True)
    return out.getvalue(), img.width, img.height


def _download_bytes(url: str, timeout: float = 4.5, *, min_bytes: int = 20_000) -> bytes:
    if not url:
        return b""
    headers = {**_HEADERS, "Referer": "https://image.baidu.com/"}
    try:
        with httpx.Client(headers=headers, timeout=timeout, follow_redirects=True) as client:
            resp = client.get(url)
            if resp.status_code == 200 and len(resp.content) >= min_bytes:
                return resp.content
    except Exception:  # noqa: BLE001
        pass
    return b""


_GENERIC_QUERY_TERMS = {
    "设备", "技术", "原理", "应用", "场景", "特点", "优势", "数据", "下一步",
    "核心特点", "关键数据", "应用场景", "科普", "介绍", "展示", "宣传",
    "图片", "素材", "高清", "大全", "背景", "海报", "模板",
}


def _title_terms(query: str) -> list[set[str]]:
    """把检索词拆成用于标题相关性判断的词元（不依赖任何题材词表）。

    中文长词按 3 字滑窗切分，避免“奋斗者号”只凭“奋斗”二字就命中“奋斗图片素材”；
    短词与英文数字保持整词匹配。
    """
    raw = str(query or "").lower()
    words = re.findall(r"[0-9a-z]+|[\u4e00-\u9fff]+", raw)
    groups: list[set[str]] = []
    for word in words:
        if word in _GENERIC_QUERY_TERMS:
            continue
        if len(word) == 1:
            continue
        if re.fullmatch(r"[\u4e00-\u9fff]+", word) and len(word) >= 3:
            units = {word[i : i + 3] for i in range(len(word) - 2)}
        else:
            units = {word}
        if units:
            groups.append(units)
    return groups


def _title_relevance(title: str, query: str) -> float:
    groups = _title_terms(query)
    if not groups:
        return 0.0
    hay = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", str(title or "").lower())
    if not hay:
        return 0.0
    matched = 0.0
    for units in groups:
        if any(unit in hay for unit in units):
            matched += 1.0
    return matched


def get_web_image(
    query: str,
    *,
    index: int = 0,
    exclude: Iterable[str] | None = None,
    prefer_landscape: bool = False,
    limit: int = 12,
    title_filter: Iterable[str] | None = None,
) -> dict[str, Any] | None:
    """按查询词下载一张可用图片；优先从缓存命中，其次抓取候选直链。

    返回 `{path, sha1, width, height, caption, query, source}`。`exclude` 是已用图片
    sha1 集合，用于全册去重；`title_filter` 限定候选标题必须包含其中任一关键词，
    用于品牌/菜品等必须对准主体的检索。默认按检索词与标题的词元重合度重排并
    剔除零匹配的候选，避免“奋斗者号”搜到“奋斗图片”这类同字不同义的图。
    """
    excluded = set(exclude or [])
    candidates = search_images(query, limit=limit)
    if not candidates:
        return None
    scored = [(cand, _title_relevance(str(cand.get("title") or ""), query), i) for i, cand in enumerate(candidates)]
    if _title_terms(query):
        relevant = [row for row in scored if row[1] > 0]
        if not relevant:
            return None
        candidates = [cand for cand, _, _ in sorted(relevant, key=lambda row: (-row[1], row[2]))]
    # index 让同一查询可拿到不同候选；先按 index 偏移，再从其余里补选
    ordered = candidates[index:] + candidates[:index]
    min_w, min_h = (900, 500) if prefer_landscape else (640, 400)
    tried = 0
    filters = [str(t).strip().lower() for t in (title_filter or []) if str(t).strip()]
    bad_title_words = (
        "维修电话", "服务热线", "24小时人工", "400服务热线", "涨停", "股票推荐",
        "成人片", "av成本人", "图片下载", "免费下载", "在线观看平台", "高清1080p",
        "优惠券", "团购", "招聘启事", "加盟热线",
        "教材", "课本", "习题答案", "公式表", "公式大全", "电子版", "扫描版", "人教版",
    )
    for cand in ordered:
        title_lower = str(cand.get("title") or "").lower()
        if any(word in title_lower for word in bad_title_words):
            continue
        if filters and not any(term in title_lower for term in filters):
            continue
        urls = []
        for u in (cand.get("url"), cand.get("thumb")):
            if u and u not in urls:
                urls.append(u)
        for raw_url in urls:
            if tried >= 8:
                break
            tried += 1
            blob = _download_bytes(raw_url, timeout=2.8)
            if not blob:
                continue
            norm = _normalize_image_bytes(blob, min_w=min_w, min_h=min_h, prefer_landscape=prefer_landscape)
            if not norm:
                continue
            data, w, h = norm
            digest = hashlib.sha1(data).hexdigest()
            if digest in excluded:
                continue
            target = cache_dir() / f"{digest}.jpg"
            if not target.is_file():
                target.write_bytes(data)
            return {
                "path": target,
                "sha1": digest,
                "width": w,
                "height": h,
                "caption": cand.get("title") or query,
                "query": query,
                "source": cand.get("page") or raw_url,
            }
    return None


def get_logo_image(
    query: str,
    *,
    title_filter: Iterable[str] | None = None,
    limit: int = 12,
) -> dict[str, Any] | None:
    """按查询词下载一枚机构标识（校徽/Logo），保留透明背景并裁成方形 PNG。"""
    candidates = search_images(query, limit=limit)
    if not candidates:
        return None
    filters = [str(t).strip().lower() for t in (title_filter or []) if str(t).strip()]
    tried = 0
    for cand in candidates:
        title_lower = str(cand.get("title") or "").lower()
        if filters and not any(term in title_lower for term in filters):
            continue
        urls = [u for u in (cand.get("url"), cand.get("thumb")) if u]
        for raw_url in urls:
            if tried >= 10:
                break
            tried += 1
            blob = _download_bytes(raw_url, timeout=3.0, min_bytes=1500)
            if not blob:
                continue
            try:
                img = Image.open(io.BytesIO(blob))
                img.load()
                if min(img.size) < 120:
                    continue
                if img.mode != "RGBA":
                    img = img.convert("RGBA")
                # 常见校徽图是白底；先判断四角，再把近白背景抠成透明，圆形蒙版里不会露白块。
                w, h = img.size
                corners = [img.getpixel((x, y)) for x, y in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1))]
                if all(min(px[0], px[1], px[2]) > 225 for px in corners):
                    px = img.load()
                    for yy in range(h):
                        for xx in range(w):
                            r, g, b, a = px[xx, yy]
                            if min(r, g, b) > 238:
                                px[xx, yy] = (r, g, b, 0)
                alpha = img.split()[3]
                bbox = alpha.getbbox()
                if bbox:
                    img = img.crop(bbox)
                side = max(img.size)
                if side > 640:
                    img.thumbnail((640, 640), Image.Resampling.LANCZOS)
                    side = max(img.size)
                square = Image.new("RGBA", (side, side), (255, 255, 255, 0))
                square.paste(img, ((side - img.width) // 2, (side - img.height) // 2), img)
                out = io.BytesIO()
                square.save(out, format="PNG", optimize=True)
                data = out.getvalue()
                digest = hashlib.sha1(data).hexdigest()
                target = cache_dir() / f"logo_{digest}.png"
                if not target.is_file():
                    target.write_bytes(data)
                return {
                    "path": target,
                    "sha1": digest,
                    "width": square.width,
                    "height": square.height,
                    "caption": cand.get("title") or query,
                    "query": query,
                    "source": cand.get("page") or raw_url,
                }
            except Exception:  # noqa: BLE001
                continue
    return None


# ---------------------------------------------------------------------------
# 从封面图提取主色，生成每份 PPT 自己的配色（不再固定商务蓝/松林）
# ---------------------------------------------------------------------------


def palette_from_image(path: str | Path) -> dict[str, tuple[int, int, int]] | None:
    try:
        img = Image.open(path).convert("RGB")
        img.thumbnail((160, 160))
        quant = img.quantize(colors=6, method=Image.Quantize.MEDIANCUT)
        palette = quant.getpalette() or []
        counts = sorted(quant.getcolors() or [], reverse=True)
    except Exception:  # noqa: BLE001
        return None
    colors: list[tuple[int, int, int]] = []
    for _, idx in counts:
        if idx * 3 + 2 < len(palette):
            r, g, b = palette[idx * 3 : idx * 3 + 3]
            colors.append((r, g, b))
    if not colors:
        return None

    def sat(c: tuple[int, int, int]) -> float:
        mx, mn = max(c), min(c)
        return (mx - mn) / max(mx, 1)

    # 主色：饱和度最高的较亮颜色；过暗/过灰则回退
    vivid = [c for c in colors if sat(c) > 0.1 and 50 < sum(c) / 3 < 235]
    primary = max(vivid, key=sat) if vivid else colors[0]
    dark = min(colors, key=lambda c: sum(c))
    if sum(dark) > 240:
        dark = tuple(max(0, int(v * 0.35)) for v in primary)
    # 背景用主色极浅混合，保证全册统一且不是纯白
    bg = tuple(int(255 - (255 - v) * 0.06) for v in primary)
    tint = tuple(int(255 - (255 - v) * 0.16) for v in primary)
    ink = (22, 28, 36)
    muted = tuple(int((ink[i] + bg[i]) / 2) for i in range(3))
    return {
        "primary": primary,
        "dark": dark,
        "accent": _complement(primary),
        "bg": bg,
        "tint": tint,
        "ink": ink,
        "muted": muted,
    }


def _complement(c: tuple[int, int, int]) -> tuple[int, int, int]:
    r, g, b = c
    # 取一个协调的暖色/对比色，避免直接反色造成刺眼荧光
    if r >= g and r >= b:
        return (24, 128, 122)
    if b >= r and b >= g:
        return (222, 140, 54)
    return (198, 82, 58)