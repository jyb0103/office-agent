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
import numpy as np
from PIL import Image, ImageFilter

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


_STOCK_HOSTS = (
    "nipic.com", "58pic.com", "qiantu.com", "699pic.com", "ibaotu.com",
    "veer.com", "vcg.com", "huitu.com", "zcool.com.cn", "photophoto.cn",
    "hellorf.com", "58pic", "nipic",
)
_STOCK_TITLE_WORDS = (
    "昵图网", "昵图", "千库网", "千库", "千图网", "千图", "摄图网", "摄图",
    "包图网", "包图", "视觉中国", "汇图网", "素材网", "图行天下", "带水印",
    "有水印", "shutterstock", "dreamstime", "全景网",
)
#: 伪3D建模、沙盘、插画、渲染图等“非实景”候选：宣传文旅封面优先真实摄影。
_CG_HOSTS = (
    "sketchfab.com", "3dwarehouse", "turbosquid.com", "cgtrader.com", "free3d.com",
    "artstation.com", "behance.net", "zcool.com.cn", "blender", "clara.io",
)
_CG_TITLE_WORDS = (
    "3d模型", "3d 模型", "三维模型", "建筑模型", "模型制作", "沙盘模型", "沙盘",
    "微缩模型", "微缩景观", "积木", "乐高", "手办", "模型渲染", "渲染图", "效果图",
    "插画", "手绘", "卡通", "漫画", "矢量图", "水彩画", "素描", "建模", "纸模型",
    "blender", "sketchup", "c4d", "blender", "ai生成", "aigc", "midjourney",
)


def _is_cg_or_render_candidate(title: str, page: str = "", url: str = "") -> bool:
    hay = f"{title} {page} {url}".lower()
    tl = str(title or "").lower()
    if any(dom in hay for dom in _CG_HOSTS):
        return True
    return any(word in tl for word in _CG_TITLE_WORDS)


def _is_stock_candidate(host_or_page: str, title: str = "", page: str = "") -> bool:
    """过滤常见素材站/带水印图库：它们的预览图自带大号水印或编号，放进封面一眼假。"""
    hay = f"{host_or_page} {page}".lower()
    if any(dom in hay for dom in _STOCK_HOSTS):
        return True
    tl = str(title or "").lower()
    return any(word in tl for word in _STOCK_TITLE_WORDS)


_TRUSTED_ORIGIN_HOSTS = (
    "gov.cn", "xinhuanet.com", "news.cn", "people.com.cn", "cctv.com",
    "chinadaily.com.cn", "chinanews.com.cn", "wikipedia.org", "wikimedia.org",
    "unsplash.com", "pexels.com", "pixabay.com",
)


def _prefer_original_image(host_or_page: str) -> bool:
    """只对权威媒体/开放图库使用原图直链；自媒体原图常带巨型栏目横幅字，宁可退回小图跳过。"""
    hay = str(host_or_page or "").lower()
    return any(dom in hay for dom in _TRUSTED_ORIGIN_HOSTS)


def _search_baidu_images(q: str, timeout: float = 8.0, *, hd: bool = False) -> list[dict[str, Any]]:
    params = {
        "tn": "resultjson_com", "logid": "", "ipn": "rj", "ct": "201326592", "is": "",
        "fp": "result", "fr": "", "word": q, "queryWord": q, "cl": 2, "lm": -1,
        "ie": "utf-8", "oe": "utf-8", "adpicid": "", "st": -1, "z": "", "ic": "",
        "hd": "", "latest": "", "copyright": "", "s": "", "se": "", "tab": "",
        "width": "1920" if hd else "", "height": "1080" if hd else "",
        "face": 0, "istype": 2, "qc": "", "nc": 1,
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
    out: list[dict[str, Any]] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        thumb = str(item.get("middleURL") or item.get("thumbURL") or "").strip()
        if not thumb.startswith(("http://", "https://")):
            continue
        repl = item.get("replaceUrl") or []
        page = ""
        orig = ""
        if isinstance(repl, list) and repl and isinstance(repl[0], dict):
            page = str(repl[0].get("FromURL") or repl[0].get("FromUrl") or "").strip()
            orig = str(repl[0].get("ObjURL") or repl[0].get("ObjUrl") or "").strip()
        title = html.unescape(str(item.get("fromPageTitleEnc") or ""))
        host = str(item.get("fromURLHost") or page).lower()
        if _is_stock_candidate(host, title, page):
            continue
        try:
            meta_w = int(item.get("width") or 0)
            meta_h = int(item.get("height") or 0)
        except Exception:  # noqa: BLE001
            meta_w, meta_h = 0, 0
        # 百度 middleURL 固定裁到 750×500 左右；除了权威媒体外，凡标注为高清且比例正常的原图
        # 也优先取原图直链（失败/超尺寸时 get_web_image 会回退 thumb），否则封面放大必然发糊。
        orig_ok = orig.startswith(("http://", "https://")) and not any(
            orig.lower().split("?")[0].endswith(ext) for ext in _BAD_EXT
        )
        ratio = meta_w / max(meta_h, 1)
        use_orig = orig_ok and (
            _prefer_original_image(f"{host} {page}")
            or (meta_w >= 1000 and meta_h >= 560 and 1.05 <= ratio <= 2.6)
        )
        url = orig if use_orig else thumb
        out.append(
            {
                "url": url,
                "orig": orig if orig_ok else "",
                "page": page,
                "thumb": thumb,
                "title": title[:120],
                "width": meta_w,
                "height": meta_h,
                "hd": bool(hd),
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


def search_images(query: str, limit: int = 12, timeout: float = 8.0, *, hd: bool = False) -> list[dict[str, Any]]:
    """检索图片（百度图片 JSON 为主、Bing 图片为备），返回 `{url, page, thumb, title, width, height}`。
    `hd=True` 时向百度传 1920×1080 尺寸筛选，优先拿真正高清横图。"""
    q = str(query or "").strip()
    if not q:
        return []
    # 公式表 / 教材扫描页 / 习题答案类检索词只会把满屏黑字白纸的截图塞进幻灯片，直接不查
    if re.search(r"公式表|公式大全|定理证明|推导过程|教材|课本|电子版|习题|试卷|答案|课件|知识点总结", q):
        return []
    key = hashlib.sha1((("baidu4hd|" if hd else "baidu4|") + q).encode("utf-8")).hexdigest()
    cache_file = cache_dir() / f"q_{key}.json"
    if cache_file.is_file():
        try:
            cached = json.loads(cache_file.read_text(encoding="utf-8"))
            if isinstance(cached, list) and cached:
                return cached[:limit]
        except Exception:  # noqa: BLE001
            pass
    out = _search_baidu_images(q, timeout=timeout, hd=hd)
    if not out and not hd:
        out = _search_bing_images(q, timeout=min(timeout, 5.0))
    if out:
        try:
            cache_file.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
    return out[:limit]


def _corner_mark_metrics(img: Image.Image, box: tuple[int, int, int, int]) -> tuple[float, float, float]:
    cr = img.crop(box).convert("L")
    if cr.width != 448:
        cr = cr.resize((448, max(24, int(round(448 * cr.height / max(cr.width, 1))))), Image.Resampling.LANCZOS)
    arr = np.asarray(cr)
    bright = arr > 200
    frac = float(bright.mean())
    er1 = (
        bright[1:-1, 1:-1] & bright[:-2, 1:-1] & bright[2:, 1:-1]
        & bright[1:-1, :-2] & bright[1:-1, 2:]
    )
    s3 = float(er1.sum()) / max(1.0, float(bright[1:-1, 1:-1].sum()))
    er5a = (
        er1[1:-1, 1:-1] & er1[:-2, 1:-1] & er1[2:, 1:-1]
        & er1[1:-1, :-2] & er1[1:-1, 2:]
    )
    er5 = (
        er5a[1:-1, 1:-1] & er5a[:-2, 1:-1] & er5a[2:, 1:-1]
        & er5a[1:-1, :-2] & er5a[1:-1, 2:]
    )
    s5 = float(er5.sum()) / max(1.0, float(er1[2:-2, 2:-2].sum()))
    return frac, s3, s5


def _looks_watermarked(img: Image.Image) -> bool:
    """识别右下/左上角的白字、蓝底角标水印：只统计细笔画亮像素，正常天空/建筑不会触发。"""
    try:
        w, h = img.size
        if w < 420 or h < 260:
            return False
        frac, s3, s5 = _corner_mark_metrics(img, (int(w * 0.65), int(h * 0.84), w, h))
        if 0.010 <= frac <= 0.42 and s5 < 0.08 and (s3 < 0.26 or (frac > 0.10 and s3 < 0.36)):
            return True
        # 左上角台标/相机水印（如 OSMO POCKET、CCTV）：白字落在深色天空上时亮像素占比不高但笔画细。
        frac, s3, s5 = _corner_mark_metrics(img, (0, 0, int(w * 0.38), int(h * 0.18)))
        return 0.010 <= frac <= 0.25 and s5 < 0.10 and s3 < 0.42
    except Exception:  # noqa: BLE001
        return False


def _normalize_image_bytes(
    blob: bytes, *, min_w: int, min_h: int, prefer_landscape: bool, reject_watermark: bool = False
) -> tuple[bytes, int, int] | None:
    try:
        img = Image.open(io.BytesIO(blob))
        img.load()
        w, h = img.size
    except Exception:  # noqa: BLE001
        return None
    if reject_watermark and _looks_watermarked(img.convert("RGB")):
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
    # 控制体积并剥掉 EXIF/透明通道；保留 2560 长边 + Q92，封面/全幅图放大到 1920 仍足够清晰
    if max(img.size) > 2560:
        img.thumbnail((2560, 2560), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=92, optimize=True)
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

_CLEAN_PHOTO_HOSTS = (
    "bcebos.com", "people.com.cn", "cyol.com", "stdaily.com", "gmw.cn", "youth.cn",
    "sinaimg.cn", "ifengimg.com", "huanqiucdn.cn", "fznews.com.cn", "news.cn",
    "xinhuanet.com", "chinanews.com.cn", "chinadaily.com.cn", "gov.cn",
    "wikimedia.org", "unsplash.com", "pexels.com", "pixabay.com",
)
_WATERMARK_PHOTO_HOSTS = (
    "itc.cn", "sohucs.com", "rmb.bdstatic.com", "copyright.bdstatic.com",
    "aigc-image", "img0.baidu.com", "img1.baidu.com", "img2.baidu.com", "img3.baidu.com",
)

#: 标题里带这些词的图片多为统计图/信息图/封面海报，不适合当封面或内页实拍主图。
_INFOGRAPHIC_TITLE_WORDS = (
    "渗透率", "销量", "产销", "排行榜", "排名", "榜单", "图解", "一图读懂",
    "信息图", "图表", "数据图", "走势图", "统计图", "分析报告", "报告", "白皮书",
    "蓝皮书", "趋势展望", "展望", "预测", "市场规模", "竞争格局", "盘点", "ppt", "模板",
    "迎来", "结构性", "洞察", "前瞻", "研报", "图谱", "全景图", "年度图景", "梳理",
)


def _looks_like_chart_bytes(data: bytes) -> bool:
    """用像素特征识别白底统计图/信息图：大面积浅底 + 高边缘密度 + 低饱和。"""
    try:
        with Image.open(io.BytesIO(data)) as im:
            im = im.convert("RGB")
            w, h = im.size
            if w < 320 or h < 220:
                return False
            sm = im.resize((192, max(1, int(192 * h / w))))
            px = list(sm.getdata())
            n = max(1, len(px))
            white = sum(1 for r, g, b in px if min(r, g, b) > 225) / n
            sat = sum(max(p) - min(p) for p in px) / n
            gray = sm.convert("L").filter(ImageFilter.FIND_EDGES)
            gp = list(gray.getdata())
            edge = sum(1 for v in gp if v > 50) / max(1, len(gp))
            return white >= 0.42 and edge >= 0.15 and sat <= 40
    except Exception:  # noqa: BLE001
        return False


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
    avoid_infographic: bool = False,
    photo_only: bool = False,
    limit: int = 12,
    title_filter: Iterable[str] | None = None,
) -> dict[str, Any] | None:
    """按查询词下载一张可用图片；优先从缓存命中，其次抓取候选直链。

    返回 `{path, sha1, width, height, caption, query, source}`。`exclude` 是已用图片
    sha1 集合，用于全册去重；`title_filter` 限定候选标题必须包含其中任一关键词，
    用于品牌/菜品等必须对准主体的检索。默认按检索词与标题的词元重合度重排并
    剔除零匹配的候选，避免“奋斗者号”搜到“奋斗图片”这类同字不同义的图。
    `photo_only` 用于宣传/文旅/内容页实拍优先：检索词补“实景 实拍”，并过滤
    3D 建模、沙盘、渲染图、插画等非实景候选。
    """
    excluded = set(exclude or [])
    search_query = query
    if photo_only and re.search(r"[\u4e00-\u9fff]", query) and not any(
        key in query for key in ("实景", "实拍", "摄影", "照片")
    ):
        search_query = f"{query} 实景 实拍"
    candidates = search_images(search_query, limit=max(limit, 20))
    if photo_only:
        # 常规结果里常混着 750×500 缩略图；再补一轮 1920×1080 尺寸筛选，由质量分统一排序。
        hd_candidates = search_images(search_query, limit=16, hd=True)
        if hd_candidates:
            seen: set[str] = set()
            merged: list[dict[str, Any]] = []
            for cand in list(hd_candidates) + list(candidates):
                key = str(cand.get("orig") or cand.get("url") or cand.get("thumb") or cand.get("page") or "")
                if not key or key in seen:
                    continue
                seen.add(key)
                merged.append(cand)
            candidates = merged
    if not candidates:
        return None

    def _meta_quality(cand: dict[str, Any]) -> float:
        try:
            w = int(cand.get("width") or 0)
            h = int(cand.get("height") or 0)
        except Exception:  # noqa: BLE001
            w, h = 0, 0
        if w <= 0 or h <= 0:
            return 0.0
        ratio = w / max(h, 1)
        q = min(1.5, w / 1600.0) + min(0.8, h / 1000.0)
        if w >= 1200 and h >= 650:
            q += 1.2
        if w >= 1920 and h >= 1000:
            q += 0.8
        if prefer_landscape:
            if 1.3 <= ratio <= 2.2:
                q += 0.6
            elif ratio < 1.05:
                q -= 0.9
        elif 0.66 <= ratio <= 2.2:
            q += 0.2
        if cand.get("hd"):
            q += 0.25
        # 实拍大图优先选正规媒体/百科图库原图；自媒体聚合站常把水印烧进原图，降权并跳过。
        raw_urls = " ".join(str(cand.get(k) or "") for k in ("url", "orig", "thumb", "page")).lower()
        if any(host in raw_urls for host in _CLEAN_PHOTO_HOSTS):
            q += 1.8
        if any(host in raw_urls for host in _WATERMARK_PHOTO_HOSTS):
            q -= 2.5
        return q

    scored = [
        (cand, _title_relevance(str(cand.get("title") or ""), query), _meta_quality(cand), i)
        for i, cand in enumerate(candidates)
    ]
    if _title_terms(query):
        relevant = [row for row in scored if row[1] > 0]
        if not relevant:
            return None
        # 同等相关度下优先大图/高清原图，其次才是搜索原始顺序。
        candidates = [
            cand for cand, _, _, _ in sorted(relevant, key=lambda row: (-row[1], -row[2], row[3]))
        ]
    # index 让同一查询可拿到不同候选；先按 index 偏移，再从其余里补选
    ordered = candidates[index:] + candidates[:index]
    min_w, min_h = (900, 500) if prefer_landscape else (640, 400)
    if photo_only and prefer_landscape:
        # 加“实景 实拍”后百度返回的多为 750×500 左右的媒体实拍缩略图，略放宽横图下限，避免全部被尺寸过滤。
        min_w, min_h = 720, 450
    filters = [str(t).strip().lower() for t in (title_filter or []) if str(t).strip()]
    bad_title_words = (
        "维修电话", "服务热线", "24小时人工", "400服务热线", "涨停", "股票推荐",
        "成人片", "av成本人", "图片下载", "免费下载", "在线观看平台", "高清1080p",
        "优惠券", "团购", "招聘启事", "加盟热线", "枪杀", "猎杀", "杀害", "捕杀",
        "尸体", "剥皮", "剔骨", "非法获利",
        "教材", "课本", "习题答案", "公式表", "公式大全", "电子版", "扫描版", "人教版",
    )
    video_title_words = (
        "视频", "纪录片", "混剪", "影视剪辑", "在线观看", "直播回放", "mv", "短片", "vlog",
        "新闻直播间", "朝闻天下", "新闻联播", "正午国防", "新闻30分", "焦点访谈", "央视新闻",
    )
    video_page_words = (
        "tv.sohu.com", "v.qq.com", "ixigua.com", "douyin.com", "bilibili.com",
        "youtube.com", "haokan.baidu.com", "/video/", "cctv.com", "cntv.cn", "tv.cctv",
        "phtv.ifeng.com", "ifeng.com/c/", "v.ifeng.com",
    )

    def _is_infographic_title(title: str) -> bool:
        low = str(title or "").lower()
        return any(word in low for word in _INFOGRAPHIC_TITLE_WORDS)

    base_passes = [ordered]
    if avoid_infographic:
        photos = [c for c in ordered if not _is_infographic_title(str(c.get("title") or ""))]
        infos = [c for c in ordered if _is_infographic_title(str(c.get("title") or ""))]
        # 实拍候选优先；一张都拿不到时再回退到带统计图/报告词的候选，避免封面开天窗。
        base_passes = [photos, infos] if photos else [ordered]
    if photo_only:
        # 每组先只走无水印风险的正规图库，全部失败再回退全量候选。
        clean_passes = []
        for group in base_passes:
            clean = [
                c for c in group
                if not any(h in " ".join(str(c.get(k) or "") for k in ("url", "orig", "thumb", "page")).lower() for h in _WATERMARK_PHOTO_HOSTS)
            ]
            if clean:
                clean_passes.append(clean)
        passes = clean_passes + base_passes
    else:
        passes = base_passes
    for pass_candidates in passes:
        tried = 0
        for cand in pass_candidates:
            title_lower = str(cand.get("title") or "").lower()
            if any(word in title_lower for word in bad_title_words):
                continue
            if _is_stock_candidate("", title_lower, str(cand.get("page") or "")):
                continue
            if photo_only and _is_cg_or_render_candidate(
                str(cand.get("title") or ""), str(cand.get("page") or ""), str(cand.get("url") or "")
            ):
                continue
            if photo_only and any(word in title_lower for word in video_title_words):
                continue
            if photo_only and any(word in str(cand.get("page") or "").lower() for word in video_page_words):
                continue
            if filters and not any(term in title_lower for term in filters):
                continue
            urls = []
            for u in (cand.get("url"), cand.get("thumb")):
                if u and u not in urls:
                    urls.append(u)
            max_tries = 18 if photo_only else 8
            for raw_url in urls:
                if tried >= max_tries:
                    break
                tried += 1
                blob = _download_bytes(raw_url, timeout=4.0)
                if not blob:
                    continue
                norm = _normalize_image_bytes(
                    blob, min_w=min_w, min_h=min_h,
                    prefer_landscape=prefer_landscape, reject_watermark=photo_only,
                )
                if not norm:
                    continue
                data, w, h = norm
                if avoid_infographic and _looks_like_chart_bytes(data):
                    continue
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