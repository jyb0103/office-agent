"""R81 在线免费 PPT 模板：按用户实际目的检索 → 下载缓存 → 用真实模板排版。

为什么要有这个模块
------------------
旧版 PPT 虽然有 4 个「版式家族」，但都是代码自造的固定骨架，换题材只换配色/卡片形状，
用户一眼看出是同一个模板。这里改成：按用户的实际目的（新能源 / 电商 / 答辩 / 科技…）
到优品PPT（www.ypppt.com，免费个人学习可商用转载的公开模板站）搜索**整套真实的 `.pptx` 模板**，
下载、校验、缓存，再用 python-pptx 把本次内容填进模板的封面 / 目录 / 章节 / 内容槽位，
保留模板原有的背景、图标、字体、配色与装饰，最后删掉没用到的模板页。

网络不可达 / 模板不可编辑 / 槽位不够时一律返回 None，由调用方回退到内置版式引擎，
绝不让一次模板检索失败把整个 PPT 生成卡死。
"""

from __future__ import annotations

import html
import io
import json
import logging
import re
import time
import zipfile
from copy import deepcopy
from pathlib import Path
from typing import Any
from urllib.parse import quote, urljoin

import requests

logger = logging.getLogger(__name__)

YPPT_BASE = "https://www.ypppt.com"
YPPT_SOURCE_NAME = "优品PPT"
_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)

# 模板站里的站方水印 / 广告文案（铺到每页、封面「汇报人：优品PPT」、末页广告）
_PROMO_RE = re.compile(
    r"ypppt\.com|优品PPT|更多精品PPT|更多精美PPT|第一PPT|1ppt\.com|站长素材|chinaz\.com|PPT模板下载"
    r"|[>》→]\s*$",
    re.I,
)
# 模板方框里常见的占位提示语——有这些句子说明这里就是给正文留的槽位
_FILLER_RE = re.compile(
    r"请输入|请在此输入|请在此处输入|在此输入|在此处输入|在此添加|添加标题|添加文本|添加文字|添加合适文字|"
    r"输入文字|输入文本|输入内容|输入详细|输入正文|输入说明|单击此处|点击此处|点击输入|点此输入|单击文本框|单击输入|"
    r"输入标题|请替换|替换文本|替换为|编辑文本|文本内容|您的内容|你的内容|内容描述|项目描述|阐述|双击输入|"
    r"占位显示|文字排版占位|此部分内容作为|标题文本预设|填入内容|此处添加合适文字|此处添加文字|"
    r"Lorem ipsum|Simple project coo|Click to add|Text here",
    re.I,
)

# 「单击输入标题 / 请输入标题 / 添加标题」是卡片小标题占位，不能当正文槽位
_FILLER_TITLE_RE = re.compile(
    r"(?:添加|输入|请输入|单击输入|点击输入|点此输入|单击此处输入|点击此处输入)(?:相关|主要|小)?标题|"
    r"标题文本预设|标题文字添加|标题占位|请添加标题|点击此处输入标题",
    re.I,
)
_EXCLUDED_TITLE_WORDS = ("素材", "图表", "背景", "教程", "字体", "课件", "图片", "元素", "图标", "模板包")

# 目的小词表：关键词 → 模板站搜索词
_PURPOSE_QUERIES: dict[str, tuple[str, ...]] = {
    "新能源": ("新能源", "风电", "光伏", "储能", "绿色发展", "碳中和", "电力", "电动汽车"),
    "电商": ("电商", "电子商务", "营销策划", "品牌策划", "品牌营销", "销售运营", "直播带货", "促销", "购物"),
    "美食": ("美食", "美食介绍", "地方特色美食", "餐饮美食", "美食文化", "美食推荐"),
    "高校宣传": ("学院介绍", "高校宣传", "大学宣传", "学校介绍", "校园宣传", "校园"),
    "科技": ("科技", "互联网", "人工智能", "大数据", "数字化", "软件科技", "智慧科技", "云计算"),
    "答辩": ("答辩", "毕业答辩", "开题报告", "学术汇报", "论文答辩", "课题研究"),
    "总结": ("工作总结", "工作汇报", "述职报告", "年终总结", "季度汇报", "月度总结", "项目汇报"),
    "商务": ("商务", "公司介绍", "项目介绍", "产品发布", "商业计划", "企业宣传", "融资路演", "产品介绍"),
    "国风": ("国风", "古风", "中国风", "传统文化", "水墨", "诗词", "新中式"),
    "党政": ("党建", "党政", "红色", "党课", "理论宣讲", "政务"),
    "教育": ("教育", "培训", "教学", "课程", "校园", "课件", "开学"),
    "医疗": ("医疗", "医院", "健康", "护理", "医学"),
    "环保": ("环保", "绿色低碳", "生态", "垃圾分类", "节约能源"),
    "运动": ("运动", "体育", "健身", "篮球", "赛事"),
}


_PURPOSE_CATEGORIES: dict[str, tuple[str, ...]] = {
    "新能源": ("/moban/shangwu/", "/moban/jingmei/"),
    "电商": ("/moban/shangwu/", "/moban/jingmei/"),
    "美食": ("/moban/jingmei/", "/moban/shangwu/"),
    "高校宣传": ("/moban/shangwu/",),
    "科技": ("/moban/kexue/",),
    "答辩": ("/moban/lunwen/", "/moban/kaiti/"),
    "总结": ("/moban/zongjie/",),
    "商务": ("/moban/shangwu/",),
    "国风": ("/moban/zhongguo/",),
    "党政": ("/moban/zongjie/", "/moban/shangwu/"),
    "教育": ("/moban/jingmei/", "/moban/shangwu/"),
    "医疗": ("/moban/jingmei/", "/moban/shangwu/"),
    "环保": ("/moban/jingmei/", "/moban/shangwu/"),
    "运动": ("/moban/jingmei/", "/moban/shangwu/"),
}


# ---------------------------------------------------------------------------
# 关键词 → 检索词
# ---------------------------------------------------------------------------


def derive_template_queries(
    template_query: str = "",
    title: str = "",
    body: str = "",
    subtitle: str = "",
) -> list[str]:
    """把「用户要做这份 PPT 的目的」转成模板站可搜的短关键词列表（有序去重）。

    模型显式给 template_query 时优先用它；没给时从标题/正文里按目的词表筛，
    再退到标题核心词，最后兜底「商务 / 总结」。
    """
    queries: list[str] = []

    def _add(word: str) -> None:
        word = re.sub(r"\s+", "", str(word or "").strip())
        if word and 1 < len(word) <= 14 and word not in queries:
            queries.append(word)

    raw_query = str(template_query or "")
    for token in re.split(r"[,，;；、|/\s]+", raw_query):
        _add(token)

    haystack = "\n".join(x for x in (raw_query, title, subtitle, body[:4000]) if x)
    for purpose, words in _PURPOSE_QUERIES.items():
        if any(w.lower() in haystack.lower() for w in words):
            if purpose == "新能源":
                # 新能源是用户明确点名的典型：优先抓「新能源 / 双碳 / 风电 / 光伏 / 电力」这类真实产业模板
                for extra in ("新能源", "双碳", "风电", "光伏", "电力"):
                    _add(extra)
            elif purpose == "电商":
                # 电商标题在模板站多为「营销策划 / 品牌策划」命名，顺带补这两类真实模板词
                _add("电商")
                for extra in ("营销策划", "品牌策划"):
                    _add(extra)
            elif purpose == "高校宣传":
                # 模板站没有「周口师范学院」专属模板；按学院/学校/高校宣传这一实际用途检索，
                # 把容易命中现代学院风版式的「学院介绍」放第一位，再补高校/大学/学校宣传词
                for extra in words:
                    _add(extra)
            elif purpose == "美食":
                # 美食/餐饮/地方菜：先搜「美食」「美食介绍」，再补地方特色美食/餐饮/美食文化
                for extra in words:
                    _add(extra)
            else:
                _add(purpose)
                _add(words[0])
            break

    # 标题里的核心名词（去掉编号、标点、常见虚词）作补充，不做硬凑
    clean_title = re.sub(r"[（(].*?[)）]|【.*?】|《|》|：.*$|:.*$", "", str(title or "")).strip()
    core = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", clean_title)
    for suffix in ("演示文稿", "汇报PPT", "PPT", "ppt", "报告", "总结", "方案"):
        if core.endswith(suffix) and len(core) > len(suffix) + 1:
            core = core[: -len(suffix)]
    if 2 <= len(core) <= 8:
        _add(core)

    if not queries:
        queries.extend(["商务", "工作总结"])
    return queries[:5]


# ---------------------------------------------------------------------------
# 搜索 / 解析下载直链 / 下载 / 校验
# ---------------------------------------------------------------------------


def _session() -> requests.Session:
    s = requests.Session()
    s.headers.update(
        {
            "User-Agent": _UA,
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.6",
        }
    )
    return s


def _clean_html(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", text or ""))).strip()


def search_ypppt(query: str, *, limit: int = 8, timeout: float = 10.0, session: requests.Session | None = None) -> list[dict[str, Any]]:
    """在优品PPT搜模板，返回候选 [{title, href, aid, score}]（按相关度排序）。"""
    sess = session or _session()
    url = f"{YPPT_BASE}/p/search.php?kwtype=1&q={quote(query)}"
    try:
        resp = sess.get(url, timeout=timeout)
        if resp.status_code != 200:
            return []
        page = resp.content.decode("utf-8", errors="ignore")
    except Exception as exc:  # noqa: BLE001
        logger.info("ypppt search failed q=%s err=%s", query, exc)
        return []

    rows = re.findall(
        r'<a\s+href="(/article/\d+/\d+\.html)"\s+class="p-title"[^>]*>(.*?)</a>',
        page,
        re.S,
    )
    out: list[dict[str, Any]] = []
    q_low = query.lower()
    for href, raw_title in rows:
        title = _clean_html(raw_title)
        if not title or any(bad in title for bad in _EXCLUDED_TITLE_WORDS):
            continue
        aid_match = re.search(r"/article/\d+/(\d+)\.html", href)
        if not aid_match:
            continue
        aid = aid_match.group(1)
        t_low = title.lower()
        score = 0.0
        if q_low in t_low:
            score += 6.0
        score += sum(0.5 for ch in set(query) if ch in title)
        if "模板" in title or "ppt" in t_low:
            score += 0.5
        if "总结" in title or "汇报" in title:
            score += 0.2
        out.append(
            {
                "title": title,
                "href": href,
                "aid": aid,
                "detail_url": urljoin(YPPT_BASE, href),
                "score": score,
            }
        )
    # 去重（同 aid 只留第一条）
    seen: set[str] = set()
    deduped: list[dict[str, Any]] = []
    for item in out:
        if item["aid"] in seen:
            continue
        seen.add(item["aid"])
        deduped.append(item)
    deduped.sort(key=lambda x: x["score"], reverse=True)
    return deduped[:limit]


def list_ypppt_category(
    path: str, *, limit: int = 18, timeout: float = 8.0, session: requests.Session | None = None
) -> list[dict[str, Any]]:
    """抓一个模板分类列表页（最新在前），给搜索命中太少的关键词补充真实可下载候选。"""
    sess = session or _session()
    url = urljoin(YPPT_BASE, path)
    try:
        resp = sess.get(url, timeout=timeout)
        if resp.status_code != 200:
            return []
        page = resp.content.decode("utf-8", errors="ignore")
    except Exception as exc:  # noqa: BLE001
        logger.info("ypppt category failed path=%s err=%s", path, exc)
        return []
    rows = re.findall(r'<a[^>]+href="(/article/\d+/\d+\.html)"[^>]*>(.*?)</a>', page, re.S)
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for href, raw_title in rows:
        title = _clean_html(raw_title)
        if not title or len(title) > 48 or any(bad in title for bad in _EXCLUDED_TITLE_WORDS):
            continue
        aid_match = re.search(r"/article/\d+/(\d+)\.html", href)
        if not aid_match:
            continue
        aid = aid_match.group(1)
        if aid in seen:
            continue
        seen.add(aid)
        out.append(
            {
                "title": title,
                "href": href,
                "aid": aid,
                "detail_url": urljoin(YPPT_BASE, href),
                "score": 0.0,
            }
        )
        if len(out) >= limit:
            break
    return out


def resolve_ypppt_download_urls(
    detail_url: str, aid: str, *, timeout: float = 10.0, session: requests.Session | None = None
) -> list[str]:
    """进入详情页的下载跳转接口，解析出可直接 GET 的 .pptx 直链（优先 pptx）。"""
    sess = session or _session()
    dl_page = f"{YPPT_BASE}/p/d.php?aid={quote(str(aid))}"
    try:
        resp = sess.get(
            dl_page,
            headers={"Referer": detail_url},
            timeout=timeout,
        )
        if resp.status_code != 200:
            return []
        page = resp.content.decode("utf-8", errors="ignore")
    except Exception as exc:  # noqa: BLE001
        logger.info("ypppt detail failed aid=%s err=%s", aid, exc)
        return []
    raw_urls = re.findall(r'https?://[^\s"\'<>]+?\.(?:pptx|zip|rar)(?:\?[^\s"\'<>]*)?', page, re.I)
    urls: list[str] = []
    for raw in raw_urls:
        u = html.unescape(raw)
        if u.startswith("//"):
            u = "https:" + u
        if u not in urls:
            urls.append(u)
    urls.sort(key=lambda u: (0 if u.lower().endswith(".pptx") else 1))
    return urls


def _probe_url(url: str, referer: str, *, timeout: float, session: requests.Session) -> bool:
    try:
        r = session.get(
            url,
            headers={"Referer": referer, "Range": "bytes=0-1023"},
            timeout=timeout,
            stream=True,
        )
        ok = r.status_code in (200, 206)
        r.close()
        return ok
    except Exception:  # noqa: BLE001
        return False


def _download_raw(
    url: str, dest: Path, referer: str, *, timeout: float, session: requests.Session, max_bytes: int = 60 * 1024 * 1024
) -> bool:
    """流式下载到 dest（.pptx 或打包的 .zip 原文件都先落盘，后面再校验/解包）。"""
    part = dest.with_suffix(dest.suffix + ".part")
    try:
        with session.get(
            url,
            headers={"Referer": referer},
            timeout=(timeout, timeout),
            stream=True,
        ) as resp:
            if resp.status_code not in (200, 206):
                return False
            total = 0
            with part.open("wb") as fh:
                for chunk in resp.iter_content(chunk_size=64 * 1024):
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > max_bytes:
                        fh.close()
                        part.unlink(missing_ok=True)
                        return False
                    fh.write(chunk)
        if total < 8 * 1024:
            part.unlink(missing_ok=True)
            return False
        part.replace(dest)
        return True
    except Exception as exc:  # noqa: BLE001
        logger.info("ypppt download failed url=%s err=%s", url, exc)
        part.unlink(missing_ok=True)
        return False


def _extract_zip_pptx(zip_path: Path, dest_pptx: Path) -> bool:
    """从模板站打包的 .zip 里取出最大的 .pptx（很多老模板只提供 zip 包）。"""
    try:
        with zipfile.ZipFile(zip_path) as zf:
            infos = [
                info for info in zf.infolist()
                if not info.is_dir()
                and info.filename.lower().endswith(".pptx")
                and not info.filename.startswith("__MACOSX")
                and not Path(info.filename).name.startswith("~$")
            ]
            if not infos:
                return False
            infos.sort(key=lambda i: i.file_size, reverse=True)
            dest_pptx.write_bytes(zf.read(infos[0]))
            return dest_pptx.stat().st_size > 8 * 1024
    except Exception as exc:  # noqa: BLE001
        logger.info("ypppt unzip failed path=%s err=%s", zip_path, exc)
        return False


def _template_stats(path: Path) -> dict[str, Any] | None:
    """校验 .pptx 可被 python-pptx 打开并统计「可真正套用」的内容页数量。

    除了有槽位，还要求：槽位带模板占位提示词或有成对的小标题+正文（说明是结构化可编辑模板），
    或者有一张原生表格且没有图表；这样会淘汰掉图文装饰稿、技术图解稿这类「看似能填其实改不动」的模板。
    """
    try:
        from pptx import Presentation

        prs = Presentation(str(path))
        slides = list(prs.slides)
        total = len(slides)
        text_slides = 0
        slot_slides = 0
        good_slides = 0
        total_pairs = 0
        filler_total = 0
        for idx, slide in enumerate(slides):
            texts = _slide_texts(slide)
            if idx > 0 and len(texts) >= 2:
                text_slides += 1
            if idx <= 0:
                continue
            try:
                kind = _classify_slide(slide, idx, total)
                if kind != "content":
                    continue
                info = _analyze_content_slide(slide)
                if info.get("slots"):
                    slot_slides += 1
                total_pairs += int(info.get("pairs") or 0)
                filler_total += int(info.get("filler_hits") or 0)
                if _is_usable_content_info(info):
                    good_slides += 1
            except Exception:  # noqa: BLE001
                continue
        if total < 5 or good_slides < 1:
            return None
        return {
            "slides": total,
            "text_slides": text_slides,
            "slot_slides": slot_slides,
            "good_slides": good_slides,
            "pairs": total_pairs,
            "filler_hits": filler_total,
        }
    except Exception as exc:  # noqa: BLE001
        logger.info("template validate failed path=%s err=%s", path, exc)
        return None


def _template_meets(stats: dict[str, Any] | None, need: int) -> bool:
    """模板质量门槛：够用的结构化内容页 + 足够多模板占位提示词（纯图文/技术图解稿会被淘汰）。"""
    if not stats:
        return False
    min_filler = max(2, int(need))
    return (
        int(stats.get("good_slides") or 0) >= max(1, int(need))
        and int(stats.get("filler_hits") or 0) >= min_filler
    )


def _is_usable_content_info(info: dict[str, Any]) -> bool:
    """结构化可编辑模板页：有占位提示词的槽位 / 有成对槽位 / 单张原生表格（无图表）。"""
    slots = info.get("slots") or []
    if slots and ((info.get("filler_hits") or 0) >= 1 or (info.get("pairs") or 0) >= 1):
        return True
    tables = info.get("tables") or []
    if len(tables) == 1 and not info.get("charts"):
        return True
    return False


_SCHOOL_SKIP_TITLE_RE = re.compile(
    r"小学|小学生|初中|高中|幼儿|儿童|卡通|猫|狗|班会|安全|欺凌|法制|传染病|节日|茶道|礼仪|自我介绍|简历|兴趣班|辅导班|培训|职业生涯|入党|相册|毕业旅行|同学聚会|"
    r"企业|公司|商务|营销|招商|产品|品牌|职场|招聘|环保|环境日|世界环境|画册|年终|述职|工作总结|会议|发布会"
)
_FOOD_SKIP_TITLE_RE = re.compile(
    r"水果|西瓜|果汁|蔬菜|食材|马卡龙|夏季|夏天|春节|花朵|儿童|卡通|幼儿|小学|节日|圣诞|中秋|甜品|烘焙|奶茶|咖啡|蛋糕"
)


def _skip_candidate_title(title: str, queries: list[str]) -> bool:
    """按实际用途过滤明显错位的模板标题（高校宣传不要小学/卡通/自我介绍，美食不要水果/蔬菜/节日）。"""
    if not title:
        return False
    qtext = " ".join(queries[:3])
    if any(k in qtext for k in ("高校宣传", "学院介绍", "大学宣传", "学校介绍", "校园宣传", "师范")):
        return bool(_SCHOOL_SKIP_TITLE_RE.search(title))
    if any(k in qtext for k in ("美食", "地方特色美食", "餐饮美食", "美食文化")):
        return bool(_FOOD_SKIP_TITLE_RE.search(title))
    return False


def _collect_candidates(
    queries: list[str],
    *,
    timeout: float,
    session: requests.Session,
    deadline: float,
) -> list[dict[str, Any]]:
    """搜索候选（相关度优先）+ 对应分类列表（最新可下载优先）。"""
    ordered: list[dict[str, Any]] = []
    seen: set[str] = set()
    for query in queries[:5]:
        rem = deadline - time.monotonic()
        if rem < 2:
            break
        for cand in search_ypppt(query, limit=10, timeout=min(6.0, rem), session=session):
            title = str(cand.get("title") or "")
            # 明确要风电/光伏/储能/电力时，跳过「电动新能源汽车」这种主题错位的模板
            energy_focus = any(
                any(k in q for k in ("风电", "光伏", "风能", "太阳能", "储能", "电力", "发电"))
                for q in queries
            )
            if energy_focus and re.search(r"汽车|电动车|电动", title):
                continue
            if _skip_candidate_title(title, queries):
                continue
            if cand["aid"] not in seen:
                seen.add(cand["aid"])
                ordered.append({**cand, "_query": query})

    category_paths: list[str] = []
    front = queries[0] if queries else ""
    matched = False
    for purpose, words in _PURPOSE_QUERIES.items():
        if front == purpose or any(front == w or front in w or w in front for w in words):
            matched = True
            for p in _PURPOSE_CATEGORIES.get(purpose, ("/moban/shangwu/",)):
                if p not in category_paths:
                    category_paths.append(p)
            break
    if not matched:
        category_paths = ["/moban/shangwu/"]
    for path in category_paths[:2]:
        rem = deadline - time.monotonic()
        if rem < 2:
            break
        for cand in list_ypppt_category(path, limit=16, timeout=min(6.0, rem), session=session):
            title = str(cand.get("title") or "")
            if _skip_candidate_title(title, queries):
                continue
            if cand["aid"] not in seen:
                seen.add(cand["aid"])
                ordered.append({**cand, "_query": front})
    return ordered


def find_template(
    queries: list[str],
    cache_dir: Path,
    *,
    timeout: float = 22.0,
    min_content_slides: int = 3,
    max_candidates: int = 18,
) -> dict[str, Any] | None:
    """按关键词搜索免费模板并下载一份可用 .pptx（zip 包自动解包），带缓存与总超时预算。

    候选顺序：搜索命中（相关度）→ 分类列表最新模板（补充可下载的新文件）→ 本地缓存命中直接复用。
    """
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + max(8.0, float(timeout))
    sess = _session()
    candidates = _collect_candidates(queries, timeout=timeout, session=sess, deadline=deadline)
    tried: set[str] = set()
    checked = 0
    download_tries = 0

    for cand in candidates:
        if checked >= max_candidates or deadline - time.monotonic() < 2:
            break
        aid = str(cand["aid"])
        if aid in tried:
            continue
        tried.add(aid)
        cached = cache_dir / f"ypppt_{aid}.pptx"
        meta_file = cache_dir / f"ypppt_{aid}.json"
        stats: dict[str, Any] | None = None
        if cached.is_file():
            stats = _template_stats(cached)
            if _template_meets(stats, min_content_slides):
                meta = _read_meta(meta_file) or {}
                return {
                    "path": cached,
                    "title": meta.get("title") or cand["title"],
                    "source": YPPT_SOURCE_NAME,
                    "site": "ypppt",
                    "aid": aid,
                    "url": meta.get("url") or cand["detail_url"],
                    "detail_url": cand["detail_url"],
                    "queries": [cand.get("_query") or (queries[0] if queries else "")],
                    "stats": stats,
                }
            meta = _read_meta(meta_file) or {}
            meta.update({"aid": aid, "title": cand["title"], "url": cand["detail_url"], "rejected": True})
            _write_meta(meta_file, meta)
            continue
        if (_read_meta(meta_file) or {}).get("rejected"):
            continue

        if download_tries >= 5:
            break
        checked += 1
        rem = deadline - time.monotonic()
        if rem < 2:
            break
        urls = resolve_ypppt_download_urls(cand["detail_url"], aid, timeout=min(6.0, rem), session=sess)
        # 只下载 .pptx 或 .zip 包；.rar 在无解压工具的环境直接跳过，换下一个候选
        usable_urls = [u for u in urls if u.lower().split("?")[0].endswith((".pptx", ".zip"))]
        for url in usable_urls[:2]:
            rem = deadline - time.monotonic()
            if rem < 2:
                break
            if not _probe_url(url, cand["detail_url"], timeout=min(4.0, rem), session=sess):
                continue
            rem = deadline - time.monotonic()
            if rem < 2:
                break
            download_tries += 1
            is_zip = url.lower().split("?")[0].endswith(".zip")
            raw = cache_dir / f"ypppt_{aid}.dl.{'zip' if is_zip else 'pptx'}"
            tmp = cache_dir / f"ypppt_{aid}.extract.pptx"
            if not _download_raw(url, raw, cand["detail_url"], timeout=min(10.0, rem), session=sess):
                raw.unlink(missing_ok=True)
                continue
            ok = _extract_zip_pptx(raw, tmp) if is_zip else (tmp.write_bytes(raw.read_bytes()) > 0)
            raw.unlink(missing_ok=True)
            if not ok:
                tmp.unlink(missing_ok=True)
                continue
            stats = _template_stats(tmp)
            if not _template_meets(stats, min_content_slides):
                tmp.unlink(missing_ok=True)
                _write_meta(meta_file, {
                    "aid": aid, "title": cand["title"], "url": cand["detail_url"],
                    "rejected": True, "reason": "quality_gate", "stats": stats or {},
                })
                continue
            tmp.replace(cached)
            meta = {
                "aid": aid,
                "title": cand["title"],
                "url": cand["detail_url"],
                "file_url": url,
                "stats": stats,
                "query": cand.get("_query", ""),
            }
            _write_meta(meta_file, meta)
            return {
                "path": cached,
                "title": cand["title"],
                "source": YPPT_SOURCE_NAME,
                "site": "ypppt",
                "aid": aid,
                "url": cand["detail_url"],
                "detail_url": cand["detail_url"],
                "queries": [cand.get("_query") or (queries[0] if queries else "")],
                "stats": stats,
            }
        if download_tries >= 5:
            break
    return None


def _read_meta(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None


def _write_meta(path: Path, data: dict[str, Any]) -> None:
    try:
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------------------
# 模板页面结构识别
# ---------------------------------------------------------------------------


def _emu_in(v: Any) -> float:
    try:
        return float(v) / 914400.0
    except Exception:  # noqa: BLE001
        return 0.0


def _shape_text(shape: Any) -> str:
    if not getattr(shape, "has_text_frame", False):
        return ""
    try:
        return shape.text_frame.text.strip()
    except Exception:  # noqa: BLE001
        return ""


def _first_font_size(shape: Any) -> float:
    try:
        for p in shape.text_frame.paragraphs:
            for r in p.runs:
                if r.font.size is not None:
                    return float(r.font.size.pt)
            if p.font.size is not None:
                return float(p.font.size.pt)
    except Exception:  # noqa: BLE001
        pass
    return 0.0


def _fnum(v: Any, default: float = 0.0) -> float:
    try:
        return float(v) if v is not None else default
    except Exception:  # noqa: BLE001
        return default


def _iter_leaf_shapes(
    shapes: Any,
    *,
    ox: float = 0.0,
    oy: float = 0.0,
    sx: float = 1.0,
    sy: float = 1.0,
    chx: float = 0.0,
    chy: float = 0.0,
):
    """递归展开组合形状（group），产出 (shape, 绝对左, 绝对上, 绝对宽, 绝对高)（单位英寸）。

    很多真实模板把卡片/正文都编进组合形状里；只扫顶层形状会误以为「没有可填槽位」。
    """
    for sh in shapes:
        try:
            raw_l = _fnum(sh.left)
            raw_t = _fnum(sh.top)
            raw_w = _fnum(sh.width)
            raw_h = _fnum(sh.height)
        except Exception:  # noqa: BLE001
            raw_l = raw_t = raw_w = raw_h = 0.0
        al = ox + (raw_l - chx) * sx
        at = oy + (raw_t - chy) * sy
        aw = raw_w * sx
        ah = raw_h * sy
        is_group = hasattr(sh, "shapes") and int(_fnum(getattr(sh, "shape_type", 0))) == 6
        if is_group:
            try:
                xfrm = sh._element.grpSpPr.xfrm  # noqa: SLF001
                gx = _fnum(xfrm.off.x, raw_l)
                gy = _fnum(xfrm.off.y, raw_t)
                gcx = _fnum(xfrm.ext.cx, raw_w)
                gcy = _fnum(xfrm.ext.cy, raw_h)
                c_off_x = _fnum(xfrm.chOff.x)
                c_off_y = _fnum(xfrm.chOff.y)
                c_ext_x = _fnum(xfrm.chExt.cx)
                c_ext_y = _fnum(xfrm.chExt.cy)
                gal = ox + (gx - chx) * sx
                gat = oy + (gy - chy) * sy
                gaw = gcx * sx
                gah = gcy * sy
                nsx = (gaw / c_ext_x) if c_ext_x else sx
                nsy = (gah / c_ext_y) if c_ext_y else sy
                yield from _iter_leaf_shapes(
                    sh.shapes, ox=gal, oy=gat, sx=nsx, sy=nsy, chx=c_off_x, chy=c_off_y
                )
            except Exception:  # noqa: BLE001
                yield from _iter_leaf_shapes(sh.shapes, ox=al, oy=at, sx=sx, sy=sy, chx=chx, chy=chy)
        else:
            yield (sh, al / 914400.0, at / 914400.0, aw / 914400.0, ah / 914400.0)


def _shape_info(shape: Any, geo: tuple[float, float, float, float] | None = None) -> dict[str, Any]:
    left, top, width, height = (
        geo if geo is not None else (
            _emu_in(getattr(shape, "left", 0)),
            _emu_in(getattr(shape, "top", 0)),
            _emu_in(getattr(shape, "width", 0)),
            _emu_in(getattr(shape, "height", 0)),
        )
    )
    return {
        "shape": shape,
        "key": id(shape._element),  # noqa: SLF001
        "text": _shape_text(shape),
        "name": str(getattr(shape, "name", "") or ""),
        "size": _first_font_size(shape),
        "left": left,
        "top": top,
        "width": width,
        "height": height,
    }


def _is_ascii_text(text: str) -> bool:
    letters = [ch for ch in text if ch.isalpha()]
    if not letters:
        return False
    return sum(1 for ch in letters if ord(ch) < 128) / len(letters) >= 0.7


def _slide_texts(slide: Any) -> list[str]:
    out: list[str] = []
    for sh, *_ in _iter_leaf_shapes(slide.shapes):
        if not getattr(sh, "has_text_frame", False):
            continue
        text = _shape_text(sh)
        if text and not _PROMO_RE.search(text):
            out.append(text)
    return out


def _classify_slide(slide: Any, idx: int, total: int) -> str:
    layout = str(getattr(slide.slide_layout, "name", "") or "").lower()
    texts = _slide_texts(slide)
    joined = "\n".join(texts)
    if idx == 0:
        return "cover"
    if not joined.strip():
        return "blank"
    if any(k in layout for k in ("结尾", "结束", "致谢", "thanks", "end")):
        return "closing"
    if any(k in layout for k in ("目录", "contents")):
        return "toc"
    if re.search(r"谢谢观看|谢谢聆听|感谢聆听|感谢观看|感谢您的观看|感谢您的聆听|谢谢您的观赏|谢谢观赏|感谢您的观赏|谢谢您的观看|演示完毕|THANKS\b|Thank you", joined, re.I):
        return "closing"
    if any(k in layout for k in ("章节", "过渡", "section", "节标题")) or re.search(r"\bPART\s*\d|\bPART\s+(?:ONE|TWO|THREE|FOUR|FIVE)", joined, re.I):
        return "section"
    if re.search(r"^\s*第[一二三四五六七八九十\d]+部分\s*$", joined, re.M) and len(texts) <= 8:
        return "section"
    if re.search(r"\b目录\b|\bCONTENTS\b|\bCATALOG\b", joined, re.I) and len(texts) >= 4:
        return "toc"
    return "content"


def _analyze_content_slide(slide: Any) -> dict[str, Any]:
    """识别内容页的页眉标题与「小标题 + 正文」配对槽位 / 独立正文槽位（支持组合形状）。"""
    infos: list[dict[str, Any]] = []
    table_shapes: list[dict[str, Any]] = []
    chart_infos: list[dict[str, Any]] = []
    charts = 0
    for sh, al, at, aw, ah in _iter_leaf_shapes(slide.shapes):
        try:
            if getattr(sh, "has_table", False):
                table_shapes.append({"shape": sh, "key": id(sh._element)})  # noqa: SLF001
                continue
            if getattr(sh, "has_chart", False):
                charts += 1
                n_series = 0
                n_cats = 0
                chart_type = ""
                try:
                    ch = sh.chart
                    chart_type = str(ch.chart_type)
                    n_series = len(ch.series)
                    plot = ch.plots[0]
                    cats = list(plot.categories)
                    n_cats = len(cats)
                except Exception:  # noqa: BLE001
                    pass
                chart_infos.append(
                    {
                        "shape": sh,
                        "key": id(sh._element),  # noqa: SLF001
                        "left": al,
                        "top": at,
                        "width": aw,
                        "height": ah,
                        "chart_type": chart_type,
                        "n_series": n_series,
                        "n_cats": n_cats,
                        "overlap_ratio": 0.0,
                        "main": False,
                    }
                )
                continue
        except Exception:  # noqa: BLE001
            pass
        if not getattr(sh, "has_text_frame", False):
            continue
        text = _shape_text(sh)
        if not text or _PROMO_RE.search(text):
            continue
        infos.append(_shape_info(sh, (al, at, aw, ah)))

    # 页眉：贴顶的标题行（不预设靠左，有些模板标题居中）+ 紧跟的英文小字
    top_row = [
        s for s in infos
        if s["top"] < 1.05 and s["left"] < 6.0 and len(s["text"]) <= 40 and not _is_ascii_only_digits(s["text"])
    ]
    top_row.sort(key=lambda s: (round(s["top"], 1), s["left"]))
    header_zh = top_row[0] if top_row else None
    header_en = None
    if header_zh is not None:
        for s in top_row[1:]:
            if s is header_zh:
                continue
            if (s["top"] - header_zh["top"] < 0.9 and s["left"] >= header_zh["left"] - 0.5) or _is_ascii_text(s["text"]):
                if len(s["text"]) <= 36:
                    header_en = s
                    break
    header_ids = {id(header_zh), id(header_en)}
    rest = [s for s in infos if id(s) not in header_ids]
    # 有些真实模板把页眉标题放在「幻灯片版式」里（不是当前页形状），直接改会改到同版式的其它页；
    # 这里记录版式标题位置，填充时在当前页用同底色色块覆盖并写本次的页标题。
    layout_header = None
    if header_zh is None and header_en is None:
        try:
            layers = [slide.slide_layout.shapes]
            try:
                layers.append(slide.slide_layout.slide_master.shapes)
            except Exception:  # noqa: BLE001
                pass
            cands: list[tuple[float, float, str, float, float, float, float]] = []
            for shapes in layers:
                for lsh in shapes:
                    if not getattr(lsh, "has_text_frame", False):
                        continue
                    ltxt = _shape_text(lsh)
                    if not ltxt or _PROMO_RE.search(ltxt):
                        continue
                    if re.search(r"单击|点击|Click|母版|模板标题|标题样式", ltxt, re.I):
                        continue
                    if len(ltxt) > 30:
                        continue
                    ll = _emu_in(getattr(lsh, "left", None))
                    lt = _emu_in(getattr(lsh, "top", None))
                    lw = _emu_in(getattr(lsh, "width", None))
                    lh = _emu_in(getattr(lsh, "height", None))
                    if ll is None or lt is None or lw is None or lh is None:
                        continue
                    if 0.0 <= lt <= 1.6 and 0.0 <= ll <= 3.5 and lw >= 1.0 and lh >= 0.2:
                        cands.append((lt, ll, ltxt, ll, lt, lw, lh))
            if cands:
                cands.sort(key=lambda c: (c[0], c[1]))
                _, _, ltxt, ll, lt, lw, lh = cands[0]
                layout_header = {
                    "text": ltxt,
                    "left": ll,
                    "top": lt,
                    "width": lw,
                    "height": lh,
                }
        except Exception:  # noqa: BLE001
            layout_header = None

    def _is_filler(s: dict[str, Any]) -> bool:
        return bool(_FILLER_RE.search(s["text"]))

    def _is_filler_title(s: dict[str, Any]) -> bool:
        t = re.sub(r"\s+", "", s["text"])
        return len(t) <= 20 and bool(_FILLER_TITLE_RE.search(t))

    body_cands = [
        s for s in rest
        if not _is_filler_title(s)
        and (_is_filler(s) or (0 < s["size"] <= 16 and len(s["text"]) >= 14 and not _is_ascii_only_digits(s["text"])))
    ]
    body_ids = {id(s) for s in body_cands}
    head_cands = [
        s for s in rest
        if id(s) not in body_ids
        and (
            (_is_filler_title(s) and s["top"] > 0.6)
            or (
                2 <= len(s["text"]) <= 18
                and "\n" not in s["text"]
                and not _is_ascii_text(s["text"])
                and not _is_ascii_only_digits(s["text"])
                and s["top"] > 1.0
                and s["top"] < 6.9
                and (s["size"] >= 16 or s["size"] == 0)
            )
        )
    ]

    used_bodies: set[int] = set()
    slots: list[dict[str, Any]] = []
    for h in sorted(head_cands, key=lambda s: (s["top"], s["left"])):
        best = None
        best_dist = 9.9
        for b in body_cands:
            if id(b) in used_bodies:
                continue
            dy = b["top"] - h["top"]
            if not (0.02 <= dy <= 1.85):
                continue
            # 横向要基本同列（允许框比标题宽/略偏）
            if b["left"] < h["left"] - 1.2 or b["left"] > h["left"] + 1.5:
                continue
            dist = dy + abs(b["left"] - h["left"]) * 0.5
            if dist < best_dist:
                best_dist = dist
                best = b
        if best is not None:
            used_bodies.add(id(best))
            slots.append({"h": h, "b": best})

    for b in body_cands:
        if id(b) not in used_bodies:
            slots.append({"h": None, "b": b})

    slots.sort(key=lambda sl: (round(sl["b"]["top"] / 1.1), sl["b"]["left"]))
    used_in_slots = set()
    for sl in slots:
        if sl["h"] is not None:
            used_in_slots.add(sl["h"]["key"])
        used_in_slots.add(sl["b"]["key"])
    free = [
        s for s in rest
        if s["key"] not in used_in_slots and not _is_ascii_only_digits(s["text"])
    ]
    pairs = sum(1 for sl in slots if sl["h"] is not None)
    # 有些版式在若干「配对标题+正文」卡片上方/下方横跨整页放一段导语（例如 14359 第22页）。
    # 这段宽导语不应占掉一个条目槽位，否则第 1 条内容会被塞到顶部、后面的卡片整体错位。
    if pairs >= 2:
        kept_slots: list[dict[str, Any]] = []
        paired_tops = [
            float(sl["h"]["top"] if sl.get("h") is not None else sl["b"]["top"])
            for sl in slots
            if sl.get("h") is not None
        ]
        min_pair_top = min(paired_tops) if paired_tops else 0.0
        for sl in slots:
            if sl.get("h") is not None:
                kept_slots.append(sl)
                continue
            b = sl["b"]
            if float(b["width"]) >= 3.5 and float(b["top"]) + float(b["height"]) <= min_pair_top + 0.25:
                free.append(b)
            else:
                kept_slots.append(sl)
        slots = kept_slots
        pairs = sum(1 for sl in slots if sl["h"] is not None)
    filler_hits = sum(1 for s in rest if _is_filler(s) or _is_filler_title(s))
    # 原生图表页可复用性：图表要够大，且不被标题/正文槽位大面积压住
    # （有些模板把折线图当装饰背景、上面压 5 段文字，这种不能当数据图表页）
    text_boxes = [s for s in (rest + [s for s in (header_zh, header_en) if s is not None])]
    for ci in chart_infos:
        cx, cy, cw, ch = ci["left"], ci["top"], ci["width"], ci["height"]
        carea = max(cw * ch, 1e-6)
        inter = 0.0
        for s in text_boxes:
            ix = max(0.0, min(cx + cw, s["left"] + s["width"]) - max(cx, s["left"]))
            iy = max(0.0, min(cy + ch, s["top"] + s["height"]) - max(cy, s["top"]))
            inter += ix * iy
        ci["overlap_ratio"] = min(1.0, inter / carea)
        ci["main"] = bool(cw >= 3.2 and ch >= 2.2 and carea >= 8.0 and ci["overlap_ratio"] <= 0.22)
    return {
        "headers": [s for s in (header_zh, header_en) if s is not None],
        "slots": slots,
        "free": free,
        "pairs": pairs,
        "filler_hits": filler_hits,
        "tables": table_shapes,
        "charts": charts,
        "chart_infos": chart_infos,
        "layout_header": layout_header,
        "kind": "content",
    }


def _is_ascii_only_digits(text: str) -> bool:
    t = re.sub(r"[\s%.,+\-]", "", text or "")
    return bool(t) and t.isdigit() and not any("\u4e00" <= ch <= "\u9fff" for ch in (text or ""))


# ---------------------------------------------------------------------------
# 文本写入：保留模板 run 的字体/字号/颜色，按文本框大小自动缩字号
# ---------------------------------------------------------------------------


def _weighted_len(text: str) -> float:
    total = 0.0
    for ch in text:
        total += 1.0 if ord(ch) > 127 else 0.55
    return max(1.0, total)


def _fit_scale(
    box_w: float,
    box_h: float,
    lines: list[str],
    font_pt: float,
) -> float:
    if font_pt <= 0 or box_w <= 0.05 or box_h <= 0.05 or not lines:
        return 1.0
    width_pt = box_w * 72.0 * 0.92
    height_pt = box_h * 72.0 * 0.92
    chars_per_line = max(2.0, width_pt / (font_pt * 0.98))
    needed_lines = 0.0
    for line in lines:
        if not line:
            needed_lines += 0.5
            continue
        needed_lines += max(1.0, -(-_weighted_len(line) // chars_per_line))
    capacity = max(1.0, height_pt / (font_pt * 1.28))
    if needed_lines <= capacity:
        return 1.0
    scale = (capacity / needed_lines) ** 0.5
    return max(0.5, min(1.0, scale))


def _choose_font_pt(lines: list[str], box_w: float, box_h: float, base_pt: float, max_lines: int = 0) -> float:
    """在给定文本框里选一个尽量大、又不溢出的字号（逐档收缩，避免多行挤出框）。"""
    if base_pt <= 0 or box_w <= 0.05 or box_h <= 0.05 or not lines:
        return 0.0
    # 中文字重、左右内边距都会吃宽度：按可用宽高保守估算，宁小勿溢出
    usable_w = max(0.2, box_w - 0.18)
    width_pt = usable_w * 72.0 * 0.95
    height_pt = box_h * 72.0 * 0.9
    for step in range(0, 120):
        pt = base_pt * (1.0 - step * 0.02)
        if pt < 8.0:
            break
        cpl = max(2.0, width_pt / (pt * 1.12))
        nlines = 0.0
        for line in lines:
            if not line:
                nlines += 0.5
            else:
                nlines += max(1.0, -(-_weighted_len(line) // cpl))
        capacity = height_pt / (pt * 1.3)
        if max_lines > 0:
            capacity = min(capacity, float(max_lines))
        if nlines <= capacity + 0.02:
            return pt
    return 8.0


def _set_shape_lines(
    shape: Any,
    lines: list[str],
    *,
    box_h: float = 0.0,
    box_w: float = 0.0,
    base_pt: float = 0.0,
    force_size: bool = False,
    max_lines: int = 0,
) -> None:
    """把多行文本写进 shape，沿用模板原段落的项目符号 / 字体 / 颜色。"""
    from pptx.oxml.ns import qn
    from lxml import etree

    try:
        tx_body = shape.text_frame._txBody  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        return
    paragraphs = tx_body.findall(qn("a:p"))
    proto = None
    for p in paragraphs:
        if p.find(qn("a:r")) is not None:
            proto = p
            break
    if proto is None and paragraphs:
        proto = paragraphs[0]
    if proto is None:
        return
    proto_copy = deepcopy(proto)
    proto_run = proto_copy.find(qn("a:r"))
    proto_rpr = None
    if proto_run is not None:
        proto_rpr = proto_run.find(qn("a:rPr"))
    # 原字号：run 的 rPr → 段末 endParaRPr → 调用方给的经验字号
    orig_pt = 0.0
    for rpr_src in (proto_rpr, proto.find(qn("a:endParaRPr"))):
        if rpr_src is not None and rpr_src.get("sz"):
            try:
                orig_pt = int(rpr_src.get("sz")) / 100.0
                break
            except Exception:  # noqa: BLE001
                orig_pt = 0.0
    if force_size and base_pt > 0:
        target_pt = _choose_font_pt(lines, box_w, box_h, base_pt, max_lines)
    elif orig_pt > 0 and box_w and box_h:
        target_pt = _choose_font_pt(lines, box_w, box_h, orig_pt, max_lines)
    elif base_pt > 0 and box_w and box_h:
        target_pt = _choose_font_pt(lines, box_w, box_h, base_pt, max_lines)
    else:
        target_pt = orig_pt

    # 清掉旧段落，逐行重建（保留原型段落的项目符号与段间距）
    for p in paragraphs:
        tx_body.remove(p)
    for line in lines or [""]:
        new_p = deepcopy(proto_copy)
        end_para = new_p.find(qn("a:endParaRPr"))
        for tag in ("a:r", "a:br", "a:fld"):
            for el in new_p.findall(qn(tag)):
                new_p.remove(el)
        r = etree.SubElement(new_p, qn("a:r"))
        if end_para is not None:
            # a:r 必须排在 a:endParaRPr 之前
            end_para.addprevious(r)
        if proto_rpr is not None:
            rpr = deepcopy(proto_rpr)
            r.append(rpr)
        else:
            rpr = etree.SubElement(r, qn("a:rPr"))
        # 给 run 补上显式颜色/字号：无 proto_rpr 时从段末属性借样式不保险，直接只写字号
        if target_pt > 0 and (force_size or orig_pt > 0 or base_pt > 0):
            rpr.set("sz", str(int(round(max(8.0, target_pt) * 100))))
        t_el = etree.SubElement(r, qn("a:t"))
        t_el.text = str(line)
        tx_body.append(new_p)
    try:
        shape.text_frame.word_wrap = True
    except Exception:  # noqa: BLE001
        pass


def _iter_all_shapes(shapes: Any) -> Any:
    """递归展开组合形状（group），组里的文字也要能清掉，避免残留模板示例数字。"""
    for sh in shapes:
        try:
            is_group = int(getattr(sh, "shape_type", 0) or 0) == 6 or hasattr(sh, "shapes")
        except Exception:  # noqa: BLE001
            is_group = False
        if is_group and hasattr(sh, "shapes"):
            yield from _iter_all_shapes(sh.shapes)
        else:
            yield sh


def _wipe_stray_text(slide: Any, keep_keys: set[int]) -> None:
    """把该页没被我们填充、也没被保留的模板示例文字清空（含组合形状内部）。"""
    for sh in _iter_all_shapes(slide.shapes):
        if not getattr(sh, "has_text_frame", False):
            continue
        key = id(sh._element)  # noqa: SLF001
        if key in keep_keys:
            continue
        try:
            if sh.text_frame.text.strip():
                _set_shape_lines(sh, [""])
        except Exception:  # noqa: BLE001
            continue


def _is_decor_number(text: str) -> bool:
    """「2030」这类年份/大数字水印只是装饰，不能当封面主标题或结尾主文字。"""
    t = re.sub(r"\s+", "", str(text or ""))
    if not t:
        return False
    if _is_ascii_only_digits(t):
        return True
    return bool(re.fullmatch(r"20\d{2}|19\d{2}|20XX", t, re.I))


def _slide_bg_rgb(slide: Any) -> tuple[int, int, int]:
    """尽量读取幻灯片/版式/母版的纯色背景；读不到按白底处理。"""
    try:
        layers = [slide, slide.slide_layout, slide.slide_layout.slide_master]
    except Exception:  # noqa: BLE001
        return (255, 255, 255)
    for obj in layers:
        try:
            xml = obj._element.xml  # noqa: SLF001
            m = re.search(r"<p:bg\b.*?</p:bg>", xml, re.S)
            if not m:
                continue
            solid = re.search(r"<a:solidFill>\s*<a:srgbClr\s+val=\"([0-9A-Fa-f]{6})\"", m.group(0))
            if solid:
                h = solid.group(1)
                return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
            scheme = re.search(r"<a:schemeClr\s+val=\"([a-zA-Z0-9]+)\"", m.group(0))
            if scheme and scheme.group(1) in ("bg1", "lt1"):
                return (255, 255, 255)
            if scheme and scheme.group(1) in ("bg2", "lt2"):
                return (248, 248, 248)
        except Exception:  # noqa: BLE001
            continue
    return (255, 255, 255)


def _add_text_box(
    slide: Any,
    text: str,
    x: float,
    y: float,
    w: float,
    h: float,
    *,
    pt: float,
    bold: bool = False,
    color: tuple[int, int, int] = (34, 34, 34),
    align: Any = None,
) -> Any:
    from pptx.dml.color import RGBColor
    from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
    from pptx.util import Inches, Pt

    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    try:
        tf.clear()
        tf.word_wrap = True
        tf.auto_size = MSO_AUTO_SIZE.NONE
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        tf.margin_left = Inches(0.02)
        tf.margin_right = Inches(0.02)
        tf.margin_top = Inches(0.01)
        tf.margin_bottom = Inches(0.01)
        p = tf.paragraphs[0]
        p.alignment = align if align is not None else PP_ALIGN.LEFT
        run = p.add_run()
        run.text = str(text or "")
        run.font.size = Pt(max(8.0, pt))
        run.font.bold = bold
        run.font.name = "Microsoft YaHei"
        run.font.color.rgb = RGBColor(*color)
    except Exception:  # noqa: BLE001
        pass
    return tb


def _fill_layout_header_overlay(
    info: dict[str, Any], lh: dict[str, Any], display_title: str, subtitle: str
) -> bool:
    """覆盖版式自带静态页眉（如 14359 的「市场运营模式」），写成本次的页标题与副题。"""
    slide = info.get("slide")
    if slide is None:
        return False
    try:
        from pptx.dml.color import RGBColor
        from pptx.enum.shapes import MSO_SHAPE
        from pptx.enum.text import PP_ALIGN
        from pptx.util import Inches

        prs = slide.part.package.presentation_part.presentation
        slide_w = _emu_in(prs.slide_width) or 13.333
        lx = float(lh.get("left") or 1.0)
        ly = float(lh.get("top") or 0.65)
        lw = float(lh.get("width") or 3.5)
        lh_h = float(lh.get("height") or 0.7)
        x = max(0.22, lx - 0.14)
        y = max(0.18, ly - 0.14)
        w = min(max(lw + 0.34, 6.8), slide_w - x - 0.45)
        h = max(lh_h + 0.28, 0.94)
        r, g, b = _slide_bg_rgb(slide)
        rect = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
        rect.fill.solid()
        rect.fill.fore_color.rgb = RGBColor(r, g, b)
        rect.line.fill.background()
        try:
            rect.name = "oa_header_cover"
        except Exception:  # noqa: BLE001
            pass
        title_h = min(0.56, h - 0.22)
        title_w = max(1.5, w - 0.28)
        pt = _choose_font_pt([display_title], title_w, title_h, 24.0, max_lines=1)
        tb = _add_text_box(
            slide, display_title, x + 0.14, y + 0.02, title_w, title_h,
            pt=pt, bold=True, color=(30, 30, 30), align=PP_ALIGN.LEFT,
        )
        keep: set[int] = set()
        keep.add(id(tb._element))  # noqa: SLF001
        sub_clean = str(subtitle or "").strip()
        if sub_clean:
            sub_h = max(0.20, h - title_h - 0.04)
            spt = _choose_font_pt([sub_clean], title_w, sub_h, 12.5, max_lines=1)
            sb = _add_text_box(
                slide, sub_clean, x + 0.14, y + 0.02 + title_h, title_w, sub_h,
                pt=spt, bold=False, color=(105, 105, 105), align=PP_ALIGN.LEFT,
            )
            keep.add(id(sb._element))  # noqa: SLF001
            info["_header_keep_refs"] = [rect, tb, sb]
        else:
            info["_header_keep_refs"] = [rect, tb]
        info["_header_keep"] = keep
        info["_header_keep"].add(id(rect._element))  # noqa: SLF001
        return True
    except Exception as exc:  # noqa: BLE001
        logger.info("layout header overlay failed: %s", exc)
        return False


def _expand_header_shape(shape: Any, left: float, cur_w: float) -> float:
    """把左对齐的短页眉文本框向右拓宽，避免长标题被挤成小字或折成多行。"""
    try:
        if left > 6.0:
            return cur_w
        target = min(9.4, 10.6 - max(0.0, left))
        if target <= cur_w + 0.4:
            return cur_w
        parent = shape._element.getparent()
        if parent is None or not str(parent.tag).endswith("spTree"):
            return cur_w
        from pptx.util import Inches

        shape.width = Inches(target)
        return target
    except Exception:  # noqa: BLE001
        return cur_w


def _fill_header(info: dict[str, Any], title: str, subtitle: str = "") -> None:
    headers = info.get("headers") or []
    keep: set[int] = set()
    display_title = str(title or "").strip()
    if len(display_title) > 15:
        for sep in ("，", ",", "；", ";"):
            if sep in display_title:
                head = display_title.split(sep, 1)[0].strip()
                if 6 <= len(head) <= 26:
                    display_title = head
                    break
    if not headers and info.get("layout_header"):
        if _fill_layout_header_overlay(info, info["layout_header"], display_title, subtitle):
            return
    if headers:
        h0 = headers[0]
        keep.add(h0["key"])
        w0 = _expand_header_shape(h0["shape"], h0["left"], h0["width"] or 5.0)
        h0["width"] = w0
        _set_shape_lines(
            h0["shape"], [display_title], box_w=max(0.5, w0),
            box_h=max(0.3, h0["height"] or 0.5), base_pt=24.0, force_size=True, max_lines=1,
        )
    if len(headers) > 1:
        h1 = headers[1]
        keep.add(h1["key"])
        w1 = _expand_header_shape(h1["shape"], h1["left"], h1["width"] or 4.0)
        h1["width"] = w1
        _set_shape_lines(
            h1["shape"],
            [str(subtitle or "").strip()],
            box_w=max(0.5, w1),
            box_h=max(0.25, h1["height"] or 0.35),
            base_pt=15.0,
            force_size=True,
            max_lines=1,
        )
    info["_header_keep"] = keep


def _split_lead(text: str) -> tuple[str, str]:
    t = str(text or "").strip().lstrip("-•·●▪ ").strip()
    t = re.sub(r"\*\*(.+?)\*\*", r"\1", t)
    for sep in ("：", ":"):
        if sep in t:
            head, tail = t.split(sep, 1)
            if 0 < len(head.strip()) <= 22 and tail.strip():
                return head.strip(), tail.strip()
    return "", t


def _page_items(page: dict[str, Any]) -> list[dict[str, str]]:
    """把任意内容页统一成 [{lead, desc}]，供模板槽位分配。"""
    layout = str(page.get("layout") or "")
    raw: list[str] = []
    if layout == "kpi":
        raw = [str(x) for x in (page.get("kpis") or [])]
    elif layout == "cards":
        raw = [str(x) for x in (page.get("cards") or [])]
    elif layout == "bullets":
        raw = [str(x) for x in (page.get("bullets") or [])]
    elif layout == "two_col":
        items: list[dict[str, str]] = []
        for col in page.get("columns") or []:
            if not isinstance(col, dict):
                continue
            c_title = str(col.get("title") or "").strip()
            c_items = [str(x).strip() for x in (col.get("items") or []) if str(x).strip()]
            if c_title or c_items:
                items.append({"lead": c_title, "desc": "\n".join(c_items)})
        if items:
            return items
    elif layout == "table":
        table = page.get("table") or {}
        rows = list(table.get("rows") or [])
        header = [str(h).strip() for h in (table.get("header") or [])]
        if not header and rows:
            header = [str(h).strip() for h in rows[0]]
        body_rows = rows[1:] if header and rows and [str(h).strip() for h in rows[0]] == header else rows
        items = []
        for row in body_rows[:6]:
            cells = [str(c).strip() for c in row]
            if not any(cells):
                continue
            lead = cells[0][:18]
            others = cells[1:]
            if header and len(header) > 1:
                pairs = []
                for hi, val in zip(header[1:], others):
                    if val:
                        pairs.append(f"{re.sub(r'[（(].*?[)）]', '', hi).strip()} {val}")
                desc = "\n".join(pairs) if pairs else ""
            else:
                desc = "｜".join(v for v in others if v)
            items.append({"lead": lead, "desc": desc or lead})
        if items:
            return items
    elif layout == "chart":
        raw = [str(x) for x in (page.get("bullets") or [])]
        table = page.get("table") or {}
        rows = list(table.get("rows") or [])
        if not raw:
            for row in rows[:5]:
                cells = [str(c).strip() for c in row if str(c).strip()]
                if len(cells) >= 2:
                    raw.append(f"{cells[0]}：{' / '.join(cells[1:3])}")
        if not raw:
            raw = ["数据图表：" + str(page.get("title") or "")] if rows else []
    elif layout == "timeline":
        items = []
        for it in page.get("items") or []:
            if not isinstance(it, dict):
                continue
            stamp = str(it.get("time") or it.get("title") or "").strip()
            title = str(it.get("title") or "").strip()
            desc = str(it.get("desc") or "").strip()
            if "｜" in title and title != stamp:
                left, right = title.split("｜", 1)
                if left.strip() and right.strip():
                    title, desc = left.strip(), (f"{right.strip()}；{desc}" if desc else right.strip())
            if title and title != stamp:
                body = f"{title}：{desc}" if desc else title
            else:
                body = desc or title or stamp
            items.append({"lead": stamp[:16], "desc": body})
        if items:
            return items
    elif layout == "matrix":
        items = []
        for cell in page.get("cells") or []:
            if not isinstance(cell, dict):
                continue
            c_title = str(cell.get("title") or "").strip()
            c_items = [str(x).strip() for x in (cell.get("items") or []) if str(x).strip()]
            items.append({"lead": c_title, "desc": "\n".join(c_items)})
        if items:
            return items
    elif layout == "quote":
        quote_text = str(page.get("quote") or "").strip()
        attribution = str(page.get("attribution") or "").strip()
        if quote_text:
            return [{"lead": "", "desc": quote_text + (f"\n—— {attribution}" if attribution else "")}]
    elif layout == "statement":
        statement = str(page.get("statement") or page.get("title") or "").strip()
        if statement:
            return [{"lead": "", "desc": statement}]
    elif layout == "image":
        caption = ""
        image = page.get("image")
        if isinstance(image, dict):
            caption = str(image.get("caption") or "").strip()
        return [{"lead": "", "desc": caption}] if caption else []
    elif layout == "gallery":
        caps = []
        for it in page.get("images") or []:
            if isinstance(it, dict) and str(it.get("caption") or "").strip():
                caps.append(str(it["caption"]).strip())
        return [{"lead": "", "desc": "\n".join(caps)}] if caps else []
    return [{"lead": (lambda p: p[0])(_split_lead(x)), "desc": _split_lead(x)[1]} for x in raw if str(x).strip()]


def _inject_slot_icons(info: dict[str, Any], slot_texts: list[tuple[dict[str, Any], str, str]]) -> list[str]:
    """R82：给真实模板的槽位标题旁补充 GitHub 开源 3D 图标（失败不影响成稿）。"""
    if not slot_texts:
        return []
    try:
        from app.services import ppt_icons
        slide = info["slide"]
        prs = slide.part.package.presentation_part.presentation
        slide_w = _emu_in(prs.slide_width) or 13.333
        slide_h = _emu_in(prs.slide_height) or 7.5
        leaf_shapes = list(_iter_leaf_shapes(slide.shapes))
        return ppt_icons.inject_slot_icons(
            slide,
            slot_texts,
            leaf_shapes,
            slide_w=slide_w,
            slide_h=slide_h,
            theme=str(info.get("_icon_theme") or "general"),
            page_title=str(info.get("_page_title") or ""),
        )
    except Exception as exc:  # noqa: BLE001
        logger.info("ppt icon inject skipped: %s", exc)
        return []


def _apply_items_to_content(
    info: dict[str, Any], page: dict[str, Any]
) -> None:
    title = str(page.get("title") or "").strip()
    subtitle = str(page.get("subtitle") or "").strip()
    _fill_header(info, title, subtitle)
    keep: set[int] = set(info.get("_header_keep") or set())
    items = _page_items(page)
    slots: list[dict[str, Any]] = info.get("slots") or []
    if not slots:
        _wipe_stray_text(info["slide"], keep)
        return
    for sl in slots:
        if sl.get("h") is not None:
            keep.add(sl["h"]["key"])
        keep.add(sl["b"]["key"])

    # 分配规则：条目数 <= 槽位数时一槽一条；条目多时均分到各槽
    n = len(slots)
    if items and len(items) > n:
        size = -(-len(items) // n)
        chunks = [items[i * size : (i + 1) * size] for i in range(n)]
    else:
        chunks = [[item] if i < len(items) else [] for i, item in enumerate(items)]
        if len(chunks) < n:
            chunks.extend([[] for _ in range(n - len(chunks))])

    slot_texts: list[tuple[dict[str, Any], str, str]] = []
    for slot, chunk in zip(slots, chunks):
        h = slot.get("h")
        b = slot["b"]
        if not chunk:
            # 模板额外的单行彩色落款条（如 14359 第23页热锅图上的黄条）：写入本页导语，别清空成空色块
            if (
                h is None and subtitle
                and float(b.get("width") or 0) >= 2.4 and float(b.get("height") or 0) <= 0.8
                and float(b.get("top") or 0) >= 4.0
            ):
                keep.add(b["key"])
                _set_shape_lines(
                    b["shape"], [subtitle],
                    box_w=b["width"], box_h=b["height"],
                    base_pt=min(max(float(b.get("size") or 16.0), 12.0), 18.0),
                    force_size=True, max_lines=1,
                )
                continue
            if h is not None:
                _set_shape_lines(h["shape"], [""], box_w=h["width"], box_h=h["height"], base_pt=(h["size"] or 24.0), force_size=True)
            _set_shape_lines(b["shape"], [""], box_w=b["width"], box_h=b["height"], base_pt=(b["size"] or 15.0), force_size=True)
            continue
        first = chunk[0]
        lines: list[str] = []
        for idx, item in enumerate(chunk):
            lead = str(item.get("lead") or "").strip()
            desc = str(item.get("desc") or "").strip()
            if h is None:
                if lead and desc and lead != desc:
                    if "\n" in desc:
                        parts = desc.splitlines()
                        lines.append(f"{lead}：{parts[0]}")
                        lines.extend(parts[1:])
                    else:
                        lines.append(f"{lead}：{desc}")
                else:
                    lines.append(desc or lead)
            else:
                if idx == 0:
                    if desc:
                        lines.extend(desc.splitlines() or [desc])
                    elif lead:
                        lines.append(lead)
                else:
                    lines.append(f"{lead}：{desc}" if lead and desc else (desc or lead))
        head_text = str(first.get("lead") or "").strip()
        if h is not None:
            # 没有小标题（陈述句 / 引用）时不要拿正文开头硬当小标题，避免同一句话出现两遍
            _set_shape_lines(
                h["shape"], [head_text] if head_text else [],
                box_w=h["width"], box_h=h["height"], base_pt=(h["size"] or 24.0), force_size=True,
            )
            if head_text:
                slot_texts.append((slot, head_text, " ".join(lines)))
        _set_shape_lines(
            b["shape"], lines or [""],
            box_w=b["width"], box_h=b["height"], base_pt=(b["size"] or 15.0), force_size=True,
        )

    # 有些模板卡片上方还有一排等宽的彩色标题条/编号块（如 14359 第19页的黄色块），
    # 它们不对应正文槽位但被当作 free 文字清空会留下空色块；块数与条目数一致时写入 01/02/03 恢复秩序。
    big_free = [
        f for f in (info.get("free") or [])
        if 1.0 <= float(f.get("width") or 0) <= 3.4
        and 0.45 <= float(f.get("height") or 0) <= 1.9
        and 1.2 <= float(f.get("top") or 0) <= 6.2
    ]
    if items and len(big_free) == len(items) and len(big_free) >= 2:
        big_free.sort(key=lambda f: (int(round(float(f.get("top") or 0) / 0.4)), float(f.get("left") or 0)))
        for idx, f in enumerate(big_free):
            keep.add(f["key"])
            _set_shape_lines(
                f["shape"], [f"{idx + 1:02d}"],
                box_w=float(f.get("width") or 1.5), box_h=float(f.get("height") or 0.6),
                base_pt=min(max(float(f.get("size") or 24.0), 16.0), 28.0),
                force_size=True, max_lines=1,
            )
    # 底部整条彩色落款条（如 14359 第23页热锅图上的黄条）：写入本页导语，避免清空后留一块空色块
    if subtitle and not big_free:
        for f in (info.get("free") or []):
            try:
                fw, fh, ft = float(f.get("width") or 0), float(f.get("height") or 0), float(f.get("top") or 0)
                solid = int(getattr(f["shape"].fill, "type", 0) or 0) == 1
            except Exception:  # noqa: BLE001
                continue
            if solid and 2.6 <= fw <= 9.5 and 0.3 <= fh <= 0.95 and ft >= 4.2:
                keep.add(f["key"])
                _set_shape_lines(
                    f["shape"], [subtitle],
                    box_w=fw, box_h=fh,
                    base_pt=min(max(float(f.get("size") or 16.0), 12.0), 18.0),
                    force_size=True, max_lines=1,
                )
    # 没被槽位用到的模板示例文字（88%、78%、「关键词」、组合形状里的示例数字）一律清空
    _wipe_stray_text(info["slide"], keep)
    info["_page_title"] = title
    _inject_slot_icons(info, slot_texts)


def _fill_native_table(shape: Any, table_data: dict[str, Any]) -> None:
    """把内容页的表格数据写进模板自带的原生表格，保留模板的表格样式。"""
    try:
        table = shape.table
    except Exception:  # noqa: BLE001
        return
    header = [str(x) for x in (table_data.get("header") or [])]
    raw_rows = table_data.get("rows") or []
    rows: list[list[str]] = []
    for r in raw_rows:
        if isinstance(r, (list, tuple)):
            rows.append([str(c) for c in r])
    # 如果 rows 第一行和表头相同，去掉避免重复
    if header and rows and [str(x) for x in rows[0]] == header:
        rows = rows[1:]
    grid: list[list[str]] = ([header] if header else []) + rows
    t_rows = len(table.rows)
    t_cols = len(table.columns)
    for ri in range(t_rows):
        for ci in range(t_cols):
            value = ""
            if ri < len(grid) and ci < len(grid[ri]):
                value = grid[ri][ci]
            try:
                cell = table.cell(ri, ci)
                _set_shape_lines(cell, [value] if value else [""])
            except Exception:  # noqa: BLE001
                continue


def _apply_table_page(info: dict[str, Any], page: dict[str, Any]) -> None:
    """表格页：标题写入页眉，数据写入模板原生表格，清掉其余模板样例文字。"""
    title = str(page.get("title") or "").strip()
    subtitle = str(page.get("subtitle") or "").strip()
    _fill_header(info, title, subtitle)
    keep: set[int] = set(info.get("_header_keep") or set())
    tables = info.get("tables") or []
    if tables:
        keep.add(tables[0]["key"])
        _fill_native_table(tables[0]["shape"], page.get("table") or {})
    _wipe_stray_text(info["slide"], keep)


# ---------------------------------------------------------------------------
# R82：原生图表页（复用模板自带图表样式，改写图表 XML 缓存数据）
# ---------------------------------------------------------------------------

_C_NS = "http://schemas.openxmlformats.org/drawingml/2006/chart"


def _parse_num_cell(text: Any) -> float | None:
    s = str(text or "").strip().replace(",", "").replace("，", "")
    if not s:
        return None
    m = re.search(r"-?\d+(?:\.\d+)?", s)
    if not m:
        return None
    try:
        return float(m.group(0))
    except Exception:  # noqa: BLE001
        return None


def _parse_chart_series(page: dict[str, Any]) -> tuple[list[str], list[tuple[str, list[float]]]]:
    """把内容页的 Markdown 表格解析成 (categories, [(series_name, values)])。"""
    table = page.get("table") or {}
    header = [str(x).strip() for x in (table.get("header") or [])]
    rows_raw = table.get("rows") or []
    rows: list[list[str]] = []
    for r in rows_raw:
        if isinstance(r, (list, tuple)):
            rows.append([str(c).strip() for c in r])
    if not rows and not header:
        return [], []
    if not header and rows:
        header = rows[0]
        rows = rows[1:]
    if header and rows and [str(x).strip() for x in rows[0]] == header:
        rows = rows[1:]
    if len(header) < 2 or not rows:
        return [], []
    # 只保留分类非空的行
    rows = [r for r in rows if any(str(c).strip() for c in r)]
    if not rows:
        return [], []
    cats = [str(r[0]).strip() or f"第{i + 1}项" for i, r in enumerate(rows)]
    series: list[tuple[str, list[float]]] = []
    for ci in range(1, len(header)):
        vals: list[float] = []
        ok = True
        for r in rows:
            cell = r[ci] if ci < len(r) else ""
            num = _parse_num_cell(cell)
            if num is None:
                ok = False
                break
            vals.append(num)
        if ok and vals:
            name = re.sub(r"\s+", "", header[ci]) or f"系列{ci}"
            series.append((name, vals))
    return cats, series


def _chart_set_cache_values(cache: Any, values: list[Any]) -> None:
    """重写 c:strCache / c:numCache / c:strLit / c:numLit 的 ptCount 与 pt 列表，保留 formatCode。"""
    from lxml import etree

    ns = _C_NS
    for pt in cache.findall(f"{{{ns}}}pt"):
        cache.remove(pt)
    pc = cache.find(f"{{{ns}}}ptCount")
    if pc is None:
        pc = etree.Element(f"{{{ns}}}ptCount")
        fc = cache.find(f"{{{ns}}}formatCode")
        idx = 0
        if fc is not None:
            idx = list(cache).index(fc) + 1
        cache.insert(idx, pc)
    pc.set("val", str(len(values)))
    for i, val in enumerate(values):
        pt = etree.SubElement(cache, f"{{{ns}}}pt")
        pt.set("idx", str(i))
        node = etree.SubElement(pt, f"{{{ns}}}v")
        node.text = str(val)


def _chart_find_cache(container: Any, kinds: tuple[str, ...]) -> Any | None:
    if container is None:
        return None
    for kind in kinds:
        el = container.find(f".//{{{_C_NS}}}{kind}")
        if el is not None:
            return el
    return None


def _update_native_chart(
    chart_info: dict[str, Any],
    categories: list[str],
    series: list[tuple[str, list[float]]],
) -> bool:
    """直接改写模板图表 XML 缓存（不依赖模板内嵌 xlsx，也不破坏模板配色/图例/数据标签）。"""
    try:
        chart = chart_info["shape"].chart
        root = chart._chartSpace  # noqa: SLF001
        sers = root.findall(f".//{{{_C_NS}}}ser")
        if not sers or not categories or not series:
            return False
        use_n = min(len(sers), len(series))
        for i, ser in enumerate(list(sers)):
            if i >= use_n:
                parent = ser.getparent()
                if parent is not None and len(parent.findall(f"{{{_C_NS}}}ser")) > 1:
                    parent.remove(ser)
                continue
            name, values = series[i]
            tx = ser.find(f"{{{_C_NS}}}tx")
            tx_cache = _chart_find_cache(tx, ("strCache", "strLit"))
            if tx_cache is not None:
                _chart_set_cache_values(tx_cache, [name])
            cat = ser.find(f"{{{_C_NS}}}cat")
            cat_cache = _chart_find_cache(cat, ("strCache", "strLit"))
            if cat_cache is not None:
                _chart_set_cache_values(cat_cache, categories)
            else:
                num_cache = _chart_find_cache(cat, ("numCache", "numLit"))
                if num_cache is not None:
                    try:
                        _chart_set_cache_values(num_cache, [float(c) for c in categories])
                    except Exception:  # noqa: BLE001
                        pass
            val = ser.find(f"{{{_C_NS}}}val")
            val_cache = _chart_find_cache(val, ("numCache", "numLit"))
            if val_cache is not None:
                _chart_set_cache_values(val_cache, values[: len(categories)])
        # 柱状/条形图自动显示数值标签，避免图表只有柱子没有可读数据
        try:
            ct = str(chart.chart_type)
            if len(categories) <= 8 and ("COLUMN" in ct or "BAR" in ct):
                from pptx.dml.color import RGBColor
                from pptx.util import Pt

                plot = chart.plots[0]
                plot.has_data_labels = True
                dl = plot.data_labels
                dl.show_value = True
                dl.show_series_name = False
                dl.show_category_name = False
                dl.show_legend_key = False
                try:
                    dl.font.size = Pt(10)
                    dl.font.bold = True
                    dl.font.color.rgb = RGBColor(0x33, 0x33, 0x33)
                except Exception:  # noqa: BLE001
                    pass
        except Exception:  # noqa: BLE001
            pass
        return True
    except Exception as exc:  # noqa: BLE001
        logger.info("native chart xml update failed: %s", exc)
        return False


def _chart_insights(
    categories: list[str], series: list[tuple[str, list[float]]]
) -> list[dict[str, str]]:
    """从表格数值自动算出可核对的峰值/变化解读，补足图表页文字密度。"""
    out: list[dict[str, str]] = []
    for name, vals in series[:1]:
        if not vals:
            continue
        try:
            imax = max(range(len(vals)), key=lambda i: vals[i])
            cat = categories[imax] if imax < len(categories) else f"第{imax + 1}项"
            out.append({"lead": "峰值表现", "desc": f"{cat}的{name}为 {vals[imax]:g}，是表内最高值。"})
        except Exception:  # noqa: BLE001
            pass
        if len(vals) >= 2 and vals[0] != 0:
            delta = (vals[-1] - vals[0]) / abs(vals[0]) * 100.0
            c0 = categories[0] if categories else "首项"
            c1 = categories[-1] if categories else "末项"
            out.append(
                {
                    "lead": "首尾对比",
                    "desc": f"{name}从{c0}的 {vals[0]:g} 变为{c1}的 {vals[-1]:g}，变化 {delta:+.1f}%。",
                }
            )
    return out


def _apply_chart_page(info: dict[str, Any], page: dict[str, Any]) -> bool:
    """图表页：把表格写进模板原生图表，同时把要点/自动解读填进图表旁的文字槽位。"""
    cats, series = _parse_chart_series(page)
    charts = [
        ci for ci in (info.get("chart_infos") or [])
        if ci.get("main") and int(ci.get("n_series") or 0) > 0
    ]
    charts.sort(key=lambda c: -(float(c.get("width") or 0) * float(c.get("height") or 0)))
    if not cats or not series or not charts:
        _apply_items_to_content(info, page)
        return False
    if not _update_native_chart(charts[0], cats, series):
        _apply_items_to_content(info, page)
        return False
    items = [it for it in _page_items(page) if str(it.get("lead") or it.get("desc") or "").strip()]
    if not (page.get("bullets") or []):
        insights = _chart_insights(cats, series)
        if insights:
            items = insights
    pair_slots = sum(1 for sl in (info.get("slots") or []) if sl.get("h") is not None)
    if pair_slots > 0 and len(items) < pair_slots:
        for ins in _chart_insights(cats, series):
            if len(items) >= pair_slots:
                break
            if any(str(it.get("lead") or "") == ins["lead"] for it in items):
                continue
            items.append(ins)
    synth = dict(page)
    synth["bullets"] = [
        (f"{it['lead']}：{it['desc']}" if it.get("lead") and it.get("desc") else (it.get("desc") or it.get("lead") or ""))
        for it in items
        if str(it.get("lead") or it.get("desc") or "").strip()
    ]
    _apply_items_to_content(info, synth)
    return True


# ---------------------------------------------------------------------------
# 封面 / 目录 / 章节 / 结尾
# ---------------------------------------------------------------------------


def _polish_logo_badges(slide: Any, text: str) -> None:
    """把模板里很小的「LOGO」图片徽标替换成主题短名，保留其背后的胶囊底色。"""
    label = str(text or "").strip()[:6]
    if not label:
        return
    try:
        from pptx.dml.color import RGBColor
        from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
        from pptx.util import Pt

        leaves = list(_iter_leaf_shapes(slide.shapes))
        small_pics = []
        for sh, al, at, aw, ah in leaves:
            if str(sh.shape_type).startswith("PICTURE") and aw <= 0.85 and ah <= 0.6 and at <= 2.3:
                small_pics.append((sh, al, at, aw, ah))
        for pic, pl, pt_, pw, ph in small_pics:
            pcx, pcy = pl + pw / 2.0, pt_ + ph / 2.0
            pill = None
            for sh, al, at, aw, ah in leaves:
                if sh is pic or not getattr(sh, "has_text_frame", False):
                    continue
                if 0.6 <= aw <= 2.4 and 0.22 <= ah <= 0.65 and abs(al - pl) <= 0.45 and abs(at - pt_) <= 0.35:
                    if not _shape_text(sh).strip() or "LOGO" in _shape_text(sh).upper():
                        pill = (sh, al, at, aw, ah)
                        break
            if pill is None:
                continue
            sh, al, at, aw, ah = pill
            try:
                tf = sh.text_frame
                tf.clear()
                tf.word_wrap = False
                tf.vertical_anchor = MSO_ANCHOR.MIDDLE
                p = tf.paragraphs[0]
                p.alignment = PP_ALIGN.CENTER
                run = p.add_run()
                run.text = label
                run.font.size = Pt(9.5)
                run.font.bold = True
                run.font.name = "Microsoft YaHei"
                run.font.color.rgb = RGBColor(255, 255, 255)
                parent = pic._element.getparent()
                if parent is not None:
                    parent.remove(pic._element)
            except Exception:  # noqa: BLE001
                continue
        # 模板里也有直接把「LOGO」写在胶囊文本框上的，同样换成本次主题短名
        for sh, al, at, aw, ah in leaves:
            if not getattr(sh, "has_text_frame", False):
                continue
            t = _shape_text(sh).strip()
            if t.upper() not in ("LOGO", "BRAND", "YOUR LOGO") or aw > 2.4 or ah > 0.7:
                continue
            try:
                tf = sh.text_frame
                tf.clear()
                tf.word_wrap = False
                tf.vertical_anchor = MSO_ANCHOR.MIDDLE
                p = tf.paragraphs[0]
                p.alignment = PP_ALIGN.CENTER
                run = p.add_run()
                run.text = label
                run.font.size = Pt(9.5)
                run.font.bold = True
                run.font.name = "Microsoft YaHei"
                run.font.color.rgb = RGBColor(255, 255, 255)
            except Exception:  # noqa: BLE001
                continue
    except Exception:  # noqa: BLE001
        pass


def _replace_layout_english(slide: Any, replacement: str) -> None:
    """把只被当前页使用的版式里的英文装饰词（如 work summary）换成本次主题词。"""
    try:
        prs = slide.part.package.presentation_part.presentation
        lay = slide.slide_layout
        partname = lay.part.partname
        used = sum(1 for sl in prs.slides if sl.slide_layout.part.partname == partname)
        if used != 1:
            return
        for lsh, _al, _at, lw, lh in _iter_leaf_shapes(lay.shapes):
            if getattr(lsh, "is_placeholder", False) or not getattr(lsh, "has_text_frame", False):
                continue
            t = _shape_text(lsh).strip()
            if not t or len(t) > 40 or not _is_ascii_text(t):
                continue
            if _PROMO_RE.search(t):
                continue
            _set_shape_lines(
                lsh, [str(replacement or "").strip()],
                box_w=max(0.5, lw or 2.0), box_h=max(0.25, lh or 0.4),
                base_pt=14.0, force_size=True, max_lines=1,
            )
    except Exception:  # noqa: BLE001
        pass


# 部分在线模板在版式页脚/装饰里写死了与用途无关的口号，成稿需要替换为本次主题
_TEMPLATE_SLOGANS = ("互联世界，无惧未来",)


def _replace_template_slogans(prs: Any, replacement: str) -> None:
    """把母版/版式里写死的模板口号替换成当前主题名（保留原字体格式）。"""
    new_text = str(replacement or "").strip()
    if not new_text:
        return
    try:
        for master in prs.slide_masters:
            for lay in master.slide_layouts:
                for sh, *_rest in _iter_leaf_shapes(lay.shapes):
                    if not getattr(sh, "has_text_frame", False):
                        continue
                    t = _shape_text(sh)
                    if not t or not any(s in t for s in _TEMPLATE_SLOGANS):
                        continue
                    for slogan in _TEMPLATE_SLOGANS:
                        for p in sh.text_frame.paragraphs:
                            for r in p.runs:
                                if slogan in r.text:
                                    r.text = r.text.replace(slogan, new_text)
    except Exception:  # noqa: BLE001
        pass


def _fill_cover(slide: Any, page: dict[str, Any], deck_title: str, meta_line: str = "") -> None:
    infos = []
    promo_infos: list[dict[str, Any]] = []
    for sh, al, at, aw, ah in _iter_leaf_shapes(slide.shapes):
        if not getattr(sh, "has_text_frame", False):
            continue
        text = _shape_text(sh)
        if not text:
            continue
        if _PROMO_RE.search(text):
            if "汇报人" in text or "演讲人" in text:
                text = "汇报人："
            else:
                promo_infos.append(_shape_info(sh, (al, at, aw, ah)))
                continue
        infos.append(_shape_info(sh, (al, at, aw, ah)))
    if not infos:
        return
    title = str(page.get("title") or deck_title or "").strip()
    subtitle = str(page.get("subtitle") or "").strip()
    meta_date = str(page.get("meta") or meta_line or "").strip()

    title_sh = next(
        (s for s in infos if "标题" in s["name"] and "副" not in s["name"] and (s["size"] or 0) >= 40),
        None,
    )
    if title_sh is None:
        cands = [
            s for s in infos
            if not _is_presenter_or_meta(s["text"]) and not _is_decor_number(s["text"])
        ]
        if not cands:
            cands = infos
        zh_cands = [s for s in cands if not _is_ascii_text(s["text"])]
        pool = zh_cands or cands
        title_sh = max(
            pool,
            key=lambda s: ((s["size"] or 40.0) * max(1.0, s["width"] * s["height"])),
        )
    sub_sh = next(
        (s for s in infos if "副标题" in s["name"] and s["key"] != title_sh["key"]), None
    )
    if sub_sh is None:
        rest = [
            s for s in infos
            if s["key"] != title_sh["key"]
            and not _is_presenter_or_meta(s["text"])
            and not _is_decor_number(s["text"])
        ]
        if rest:
            # 离主标题最近、字号较大/宽度较大的一行当副标题
            rest.sort(key=lambda s: -max(1.0, s["width"] * s["height"]))
            sub_sh = rest[0]
    used = {title_sh["key"], sub_sh["key"] if sub_sh is not None else -1}
    _set_shape_lines(
        title_sh["shape"], [title],
        box_w=title_sh["width"], box_h=title_sh["height"],
        base_pt=(title_sh["size"] or 40.0), force_size=True,
        max_lines=1 if len(title) <= 20 else 2,
    )
    if sub_sh is not None:
        _set_shape_lines(
            sub_sh["shape"], [subtitle] if subtitle else [""],
            box_w=sub_sh["width"], box_h=sub_sh["height"],
            base_pt=(sub_sh["size"] or 16.0), force_size=True,
        )
    for s in infos:
        if s["key"] in used:
            continue
        text = s["text"]
        if _is_decor_number(text):
            # 模板自带的大号年份水印（如 16239 的 2030）是设计元素，原样保留，别写成日期
            used.add(s["key"])
            continue
        if re.search(r"汇报人|演讲人|答辩人|汇报者|主讲人", text):
            _set_shape_lines(
                s["shape"], ["汇报人：Office Agent"],
                box_w=s["width"], box_h=s["height"], base_pt=(s["size"] or 14.0), force_size=True,
            )
            used.add(s["key"])
        elif re.search(r"20\d{2}[年./-]|20XX|年\s*\d{1,2}\s*月", text) or text.strip().isdigit():
            _set_shape_lines(
                s["shape"], [meta_date.split(" · ")[0] if meta_date else text],
                box_w=s["width"], box_h=s["height"], base_pt=(s["size"] or 14.0), force_size=True,
            )
            used.add(s["key"])
    # 封面上的模板品牌/栏目胶囊（优品PPT、餐饮美食宣传 > 等）不直接留空，改成主题词/副题
    tag_values = [
        str(deck_title or title or "").strip()[:8] or "主题分享",
        (subtitle or meta_date or "主题分享").strip()[:14],
    ]
    promo_infos.sort(key=lambda s: (round(s["top"], 1), s["left"]))
    for i, s in enumerate(promo_infos):
        used.add(s["key"])
        if i < len(tag_values):
            _set_shape_lines(
                s["shape"], [tag_values[i]],
                box_w=s["width"], box_h=s["height"],
                base_pt=min(max(s["size"] or 12.0, 9.0), 13.0), force_size=True, max_lines=1,
            )
        else:
            _set_shape_lines(s["shape"], [""])
    _wipe_stray_text(slide, used)
    _polish_logo_badges(slide, deck_title or title)
    _replace_layout_english(slide, deck_title or subtitle or "")


def _is_presenter_or_meta(text: str) -> bool:
    return bool(
        re.search(r"汇报人|演讲人|答辩人|汇报者|主讲人|20\d{2}[年./-]|20XX|年\s*\d{1,2}\s*月", text or "")
    )


def _fill_closing(slide: Any, page: dict[str, Any] | None) -> None:
    infos = []
    for sh, al, at, aw, ah in _iter_leaf_shapes(slide.shapes):
        if not getattr(sh, "has_text_frame", False):
            continue
        text = _shape_text(sh)
        if not text:
            continue
        if _PROMO_RE.search(text) and not re.search(r"汇报人|演讲人|答辩人|汇报者|主讲人", text):
            if at >= 3.6 and aw <= 3.6 and ah <= 1.0:
                try:
                    el = sh._element
                    el.getparent().remove(el)
                except Exception:  # noqa: BLE001
                    pass
            continue
        infos.append(_shape_info(sh, (al, at, aw, ah)))
    if not infos:
        _wipe_stray_text(slide, set())
        return
    # 年份水印（2030/2021…）不是主标题，排除后再按字号/位置挑结尾主文字
    usable = [s for s in infos if not _is_decor_number(s["text"])]
    if not usable:
        usable = infos
    usable.sort(key=lambda s: (-(s["size"] or 0), s["top"]))
    main = usable[0]
    main_text = str((page or {}).get("title") or "").strip()
    if not main_text or main_text in ("结尾", "致谢"):
        main_text = "谢谢观看"
    keep = {main["key"]}
    _set_shape_lines(
        main["shape"], [main_text],
        box_w=main["width"], box_h=main["height"], base_pt=(main["size"] or 40.0), force_size=True,
    )
    presenters = [
        s for s in usable[1:]
        if s["key"] != main["key"] and re.search(r"汇报人|演讲人|答辩人|汇报者|主讲人", s["text"])
    ]
    presenter_keys = {s["key"] for s in presenters}
    second = next(
        (
            s for s in usable[1:]
            if s["key"] != main["key"] and s["key"] not in presenter_keys
            and s["width"] >= 1.2 and s["height"] >= 0.28
        ),
        None,
    )
    if second is not None:
        keep.add(second["key"])
        sub = str((page or {}).get("subtitle") or "").strip() or "感谢您的聆听"
        _set_shape_lines(
            second["shape"], [sub],
            box_w=second["width"], box_h=second["height"], base_pt=(second["size"] or 18.0), force_size=True,
        )
    for s in presenters:
        keep.add(s["key"])
        _set_shape_lines(
            s["shape"], ["汇报人：Office Agent"],
            box_w=s["width"], box_h=s["height"], base_pt=(s["size"] or 14.0), force_size=True,
        )
    _wipe_stray_text(slide, keep)


def _short_toc_item(text: str) -> str:
    t = re.sub(r"^(?:\d+[.、)）]|[-•·●▪])\s*", "", str(text or "")).strip()
    if len(t) > 16:
        for sep in ("，", ",", "；", ";", "。", "：", ":"):
            if sep in t:
                head = t.split(sep, 1)[0].strip()
                if 4 <= len(head) <= 18:
                    t = head
                    break
    return t[:20]


def _fill_toc(slide: Any, items: list[str], labels: list[str] | None = None) -> None:
    from collections import defaultdict

    infos = []
    keep: set[int] = set()
    for sh, al, at, aw, ah in _iter_leaf_shapes(slide.shapes):
        if not getattr(sh, "has_text_frame", False):
            continue
        text = _shape_text(sh)
        if not text:
            continue
        if _PROMO_RE.search(text):
            continue
        infos.append(_shape_info(sh, (al, at, aw, ah)))
    # 目录页码/序号（01-09）原样保留，不改字号、不重排，避免把「01」拆成两行
    num_like = [s for s in infos if _is_ascii_only_digits(s["text"]) and len(s["text"].strip()) <= 2]
    for s in num_like:
        keep.add(s["key"])
    title_like = [
        s for s in infos
        if s["key"] not in keep
        and s["top"] > 1.0
        and not _is_ascii_text(s["text"])
        and not _is_ascii_only_digits(s["text"])
        and 1 <= len(s["text"]) <= 24
        and s["width"] >= 1.3
        and s["height"] >= 0.28
        and not re.search(r"目录|CONTENTS?|CATALOG", s["text"], re.I)
    ]
    en_like = [
        s for s in infos
        if s["key"] not in keep
        and _is_ascii_text(s["text"])
        and not re.search(r"^\s*(?:table\s+of\s+)?(?:contents?|catalog(?:ue)?)\s*$", s["text"], re.I)
        and s["width"] < 4.5
    ]
    # 模板目录常见「标题行 + 描述行」两排，按纵向带分组后挑占位框更宽的那一排填目录项；
    # 若没有成排的（如 6 个图标沿弧线散落），则所有标题占位框按阅读顺序一一填。
    bands: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for s in title_like:
        bands[int(round(s["top"] / 0.35))].append(s)
    row_bands = [g for g in bands.values() if len(g) >= 3]
    chosen: list[dict[str, Any]] = []
    if row_bands:
        def _band_key(group: list[dict[str, Any]]) -> tuple[float, float]:
            avg_w = sum(x["width"] for x in group) / len(group)
            avg_h = sum(x["height"] for x in group) / len(group)
            return (avg_w * max(avg_h, 0.2), -min(x["top"] for x in group))
        chosen = sorted(max(row_bands, key=_band_key), key=lambda s: (s["top"], s["left"]))
    elif title_like:
        # 纵向/2x2 网格目录：同一列里既有大字号标题占位又有小字号描述占位，只取大字号那行；
        # 但同一行的左右两列（如 14359 的 2x2 四象限）要全部保留，否则只会填到左边两格。
        # 注意有些模板的标题占位没写显式字号（size=0，继承母版），不能把它当小字过滤掉。
        sized = [s for s in title_like if s["size"] <= 0.1 or s["size"] >= 16]
        pool = sized or title_like
        ordered = sorted(pool, key=lambda s: (int(round(s["top"] / 0.35)), s["left"]))
        seen_slots: list[tuple[int, float]] = []
        for s in ordered:
            band = int(round(s["top"] / 0.35))
            if any(b == band and abs(s["left"] - c_left) < 1.6 for b, c_left in seen_slots):
                continue
            seen_slots.append((band, s["left"]))
            chosen.append(s)
            if len(chosen) >= max(1, len(items)):
                break
    def _split_toc_parts(raw: str) -> tuple[str, str]:
        t = str(raw or "").strip()
        m = re.split(r"[｜|]", t, maxsplit=1)
        if len(m) == 2:
            return m[0].strip(), m[1].strip()
        return t, ""
    parsed_items = [_split_toc_parts(x) for x in items]
    clean_items = [_short_toc_item(a) for a, _ in parsed_items]
    clean_descs = [b[:30] for _, b in parsed_items]
    # 只有一个大文本框的目录模板：把全部目录项逐行写进同一个框
    if len(title_like) == 1 and len(items) > 1:
        s = title_like[0]
        keep.add(s["key"])
        max_lines = max(2, len(clean_items))
        _set_shape_lines(
            s["shape"], clean_items, box_w=s["width"], box_h=max(s["height"], 0.38 * len(clean_items)),
            base_pt=(s["size"] or 20.0), force_size=True, max_lines=max_lines,
        )
        for x in en_like:
            keep.add(x["key"])
            _set_shape_lines(x["shape"], [""], box_w=x["width"], box_h=x["height"])
        for x in infos:
            if re.search(r"目录|CONTENTS?|CATALOG|大纲", x["text"], re.I):
                keep.add(x["key"])
        _wipe_stray_text(slide, keep)
        return
    # 统一目录项字号：先算出让所有框都放得下的最小字号，再统一写入，避免出现一大一小
    explicit_sizes = [s["size"] for s in chosen if s["size"] >= 16]
    base_pt = min(explicit_sizes) if explicit_sizes else 20.0
    fit_pt = base_pt
    for i, s in enumerate(chosen):
        value = clean_items[i] if i < len(clean_items) else ""
        if not value:
            continue
        fit_pt = min(
            fit_pt,
            _choose_font_pt(
                [value], max(0.5, s["width"]), max(0.28, s["height"]),
                base_pt, max_lines=1,
            ),
        )
    fit_pt = max(8.0, fit_pt)
    for s in chosen:
        keep.add(s["key"])
        idx_c = chosen.index(s)
        value = clean_items[idx_c] if idx_c < len(clean_items) else ""
        _set_shape_lines(
            s["shape"], [value] if value else [""],
            box_w=s["width"], box_h=s["height"], base_pt=fit_pt, force_size=True, max_lines=1,
        )
    # 填充/清空目录标题下方的说明行（模板里可能是 "Add your text content..." 或英文副题）
    desc_used: set[int] = set()
    matched_desc_keys: set[int] = set()
    for i, s in enumerate(chosen):
        cands_desc = []
        s_bottom = s["top"] + s["height"]
        s_cx = s["left"] + s["width"] / 2.0
        for d in infos:
            if d["key"] in keep or d["key"] in desc_used:
                continue
            dy = d["top"] - s_bottom
            if -0.28 <= dy <= 0.85:
                d_cx = d["left"] + d["width"] / 2.0
                if abs(d_cx - s_cx) <= max(1.2, s["width"] * 0.75) and d["width"] >= 1.1:
                    cands_desc.append((abs(dy), d))
        if cands_desc:
            cands_desc.sort(key=lambda x: x[0])
            d = cands_desc[0][1]
            desc_used.add(d["key"])
            matched_desc_keys.add(d["key"])
            keep.add(d["key"])
            dtext = clean_descs[i] if i < len(clean_descs) else ""
            if dtext:
                _set_shape_lines(
                    d["shape"], [dtext],
                    box_w=d["width"], box_h=max(d["height"], 0.28),
                    base_pt=min(max(d["size"] or 11.0, 9.0), 12.0), force_size=True, max_lines=1,
                )
            else:
                _set_shape_lines(d["shape"], [""], box_w=d["width"], box_h=d["height"])
    for s in en_like:
        keep.add(s["key"])
        if s["key"] in matched_desc_keys:
            continue
        _set_shape_lines(s["shape"], [""], box_w=s["width"], box_h=s["height"])
    for s in infos:
        if re.search(r"目录|CONTENTS?|CATALOG|大纲", s["text"], re.I):
            keep.add(s["key"])
    _wipe_stray_text(slide, keep)


_SECTION_EN = ["ONE", "TWO", "THREE", "FOUR", "FIVE", "SIX", "SEVEN", "EIGHT", "NINE", "TEN"]


def _fill_section(slide: Any, page: dict[str, Any], index: int) -> None:
    infos = []
    for sh, al, at, aw, ah in _iter_leaf_shapes(slide.shapes):
        if not getattr(sh, "has_text_frame", False):
            continue
        text = _shape_text(sh)
        if not text:
            continue
        if _PROMO_RE.search(text):
            continue
        infos.append(_shape_info(sh, (al, at, aw, ah)))
    if not infos:
        _wipe_stray_text(slide, set())
        return
    keep: set[int] = set()
    # 大号数字 01 / PART ONE
    for s in infos:
        t = s["text"].strip()
        if re.match(r"^\d{1,2}$", t) and (s["size"] >= 48 or s["height"] >= 1.2):
            keep.add(s["key"])
            _set_shape_lines(s["shape"], [f"{index:02d}"], box_w=s["width"], box_h=s["height"], base_pt=s["size"] or 120.0, force_size=True)
        elif re.match(r"^PART\b", t, re.I):
            en = _SECTION_EN[(index - 1) % len(_SECTION_EN)]
            keep.add(s["key"])
            _set_shape_lines(s["shape"], [f"PART {en}"], box_w=s["width"], box_h=s["height"], base_pt=s["size"] or 60.0, force_size=True)
    remaining = [s for s in infos if s["key"] not in keep]
    # 中文章节标题：字号最大 / 位置最靠上；英文副题清空或用副标题
    zh = [s for s in remaining if not _is_ascii_text(s["text"]) and not _is_ascii_only_digits(s["text"])]
    zh.sort(key=lambda s: (-(s["size"] or 0), s["top"]))
    title_sh = zh[0] if zh else None
    en_sh = next((s for s in remaining if _is_ascii_text(s["text"]) and s is not title_sh), None)
    if title_sh is not None:
        keep.add(title_sh["key"])
        _set_shape_lines(
            title_sh["shape"],
            [str(page.get("title") or "").strip()],
            box_w=title_sh["width"],
            box_h=title_sh["height"],
            base_pt=(title_sh["size"] or 40.0),
            force_size=True,
        )
    if en_sh is not None:
        keep.add(en_sh["key"])
        sub = str(page.get("subtitle") or "").strip()
        _set_shape_lines(
            en_sh["shape"], [sub] if sub else [],
            box_w=en_sh["width"], box_h=en_sh["height"],
            base_pt=(en_sh["size"] or 22.0), force_size=True,
        )
    _wipe_stray_text(slide, keep)


# ---------------------------------------------------------------------------
# 图片页：把用户的真实素材图放进模板（保持比例，不拉伸）
# ---------------------------------------------------------------------------


def _image_source(item: Any) -> Any:
    if not isinstance(item, dict):
        return None
    data = item.get("data")
    if data:
        return io.BytesIO(data)
    p = str(item.get("path") or "").strip()
    if p and Path(p).is_file():
        return p
    return None


def _insert_user_images(slide: Any, images: list[Any], slide_w: float, slide_h: float) -> None:
    from PIL import Image
    from .ppt_masks import add_caption_pill, add_masked_picture

    items = []
    for raw in images:
        src = _image_source(raw)
        if src is None:
            continue
        try:
            if hasattr(src, "seek"):
                src.seek(0)
            with Image.open(src) as im:
                w_px, h_px = im.size
            if hasattr(src, "seek"):
                src.seek(0)
            caption = str(raw.get("caption") or "").strip() if isinstance(raw, dict) else ""
            items.append((src, max(1.0, float(w_px)), max(1.0, float(h_px)), caption))
        except Exception:  # noqa: BLE001
            continue
    if not items:
        return
    area_l, area_t = 0.55, 1.5
    area_w = max(1.0, slide_w - area_l * 2)
    area_h = max(1.0, slide_h - area_t - 0.5)
    n = len(items)
    cols = 1 if n == 1 else (2 if n <= 4 else 3)
    rows = -(-n // cols)
    cell_w = area_w / cols
    cell_h = area_h / rows
    gap = 0.18
    for i, (src, w_px, h_px, caption) in enumerate(items[:6]):
        r, c = divmod(i, cols)
        max_w = max(0.5, cell_w - gap)
        max_h = max(0.5, cell_h - gap)
        ratio = min(max_w / w_px, max_h / h_px)
        draw_w = w_px * ratio
        draw_h = h_px * ratio
        left = area_l + c * cell_w + (cell_w - draw_w) / 2
        top = area_t + r * cell_h + (cell_h - draw_h) / 2
        # R84：用户/素材图统一套圆角蒙版 + 白色细描边，和宣传模板的实景卡语言一致。
        pic = add_masked_picture(
            slide, src, left, top, draw_w, draw_h,
            mask="roundRect", radius=0.085, border=(255, 255, 255), border_pt=1.6,
            name="oa_masked_picture",
        )
        if pic is None:
            continue
        if caption:
            pill_w = min(max(0.62, draw_w - 0.16), max(0.70, 0.155 * len(caption) + 0.30))
            add_caption_pill(
                slide, left + 0.08, top + draw_h - 0.31, pill_w, 0.23, caption,
                font_pt=8.4, fill=(15, 23, 42), fill_alpha=0.66,
                name="oa_image_caption",
            )


# ---------------------------------------------------------------------------
# 主流程：渲染
# ---------------------------------------------------------------------------


def _prune_and_reorder(prs: Any, order: list[int]) -> None:
    sld_id_lst = prs.slides._sldIdLst  # type: ignore[attr-defined]
    ids = list(sld_id_lst)
    keep_ids = []
    seen: set[int] = set()
    for idx in order:
        if 0 <= idx < len(ids) and idx not in seen:
            seen.add(idx)
            keep_ids.append(ids[idx])
    for el in list(ids):
        if el not in keep_ids:
            r_id = el.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
            try:
                prs.part.drop_rel(r_id)
            except Exception:  # noqa: BLE001
                pass
            sld_id_lst.remove(el)
    for el in keep_ids:
        sld_id_lst.remove(el)
    for el in keep_ids:
        sld_id_lst.append(el)


def _fill_cloned_statement(slide: Any, page: dict[str, Any]) -> None:
    """模板没有单槽位金句页 / 引用页时，复制封面做一页「大字观点页」（保留模板主视觉）。"""
    infos = []
    for sh, al, at, aw, ah in _iter_leaf_shapes(slide.shapes):
        if not getattr(sh, "has_text_frame", False):
            continue
        text = _shape_text(sh)
        if not text:
            continue
        infos.append(_shape_info(sh, (al, at, aw, ah)))
    if not infos:
        return
    usable = [s for s in infos if not _is_decor_number(s["text"])] or infos
    usable.sort(key=lambda s: (-(s["size"] or 0), s["top"]))
    main = usable[0]
    title = str(page.get("title") or page.get("quote") or "").strip()
    body = str(page.get("statement") or page.get("quote") or "").strip()
    if body and body == title:
        body = str(page.get("subtitle") or "").strip()
    keep = {main["key"]}
    _set_shape_lines(
        main["shape"], [title] if title else [""],
        box_w=main["width"], box_h=max(main["height"], 1.2),
        base_pt=(main["size"] or 48.0), force_size=True,
        max_lines=1 if len(title) <= 16 else 2,
    )
    presenter_keys = [s["key"] for s in usable[1:] if _is_presenter_or_meta(s["text"]) or re.search(r"汇报人|演讲人|答辩人|主讲人", s["text"])]
    second = next(
        (
            s for s in usable[1:]
            if s["key"] != main["key"] and s["key"] not in presenter_keys
            and s["width"] >= 1.5 and s["height"] >= 0.35
        ),
        None,
    )
    if second is not None and body:
        keep.add(second["key"])
        _set_shape_lines(
            second["shape"], [body],
            box_w=second["width"], box_h=second["height"],
            base_pt=min(max(second["size"] or 20.0, 20.0), 32.0), force_size=True, max_lines=2,
        )
    # 封面上的汇报人胶囊/署名是封面专属，大字观点页直接删掉对应形状，避免留白胶囊
    for s in usable[1:]:
        if s["key"] in keep:
            continue
        if s["key"] in presenter_keys or _PROMO_RE.search(s["text"]):
            try:
                el = s["shape"]._element
                el.getparent().remove(el)
            except Exception:  # noqa: BLE001
                pass
    _wipe_stray_text(slide, keep)


def _clone_cover_as_closing(prs: Any, cover_slide: Any) -> Any:
    """模板没有结尾页时，复制封面（沿用同一套背景/图片/装饰）改造成「谢谢观看」结尾页。"""
    from copy import deepcopy
    from pptx.oxml.ns import qn

    new_slide = prs.slides.add_slide(cover_slide.slide_layout)
    for sh in list(new_slide.shapes):
        el = sh._element
        el.getparent().remove(el)
    src_csld = cover_slide._element.cSld
    dst_csld = new_slide._element.cSld
    src_bg = src_csld.find(qn("p:bg"))
    if src_bg is not None:
        dst_bg = dst_csld.find(qn("p:bg"))
        if dst_bg is not None:
            dst_csld.remove(dst_bg)
        dst_csld.insert(0, deepcopy(src_bg))
    r_ns = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    src_tree = cover_slide.shapes._spTree
    dst_tree = new_slide.shapes._spTree
    for el in list(src_tree)[2:]:
        copied = deepcopy(el)
        for node in copied.iter():
            for attr_name, val in list(node.attrib.items()):
                if not attr_name.startswith("{" + r_ns + "}"):
                    continue
                rel = cover_slide.part.rels.get(val)
                if rel is None:
                    continue
                if getattr(rel, "is_external", False):
                    new_rid = new_slide.part.relate_to(rel.target_ref, rel.reltype, is_external=True)
                else:
                    new_rid = new_slide.part.relate_to(rel.target_part, rel.reltype)
                node.set(attr_name, new_rid)
        dst_tree.append(copied)
    return new_slide


def _fill_cloned_closing(slide: Any, page: dict[str, Any] | None) -> None:
    """把复制来的封面改写成结尾页：主标题写谢谢观看，副标题写致谢，其余文字清掉。"""
    infos = []
    for sh, al, at, aw, ah in _iter_leaf_shapes(slide.shapes):
        if not getattr(sh, "has_text_frame", False):
            continue
        text = _shape_text(sh)
        if not text:
            continue
        infos.append(_shape_info(sh, (al, at, aw, ah)))
    if not infos:
        return
    usable = [s for s in infos if not _is_decor_number(s["text"])] or infos
    usable.sort(key=lambda s: (-(s["size"] or 0), s["top"]))
    main = usable[0]
    main_text = str((page or {}).get("title") or "").strip()
    if not main_text or main_text in ("结尾", "致谢"):
        main_text = "谢谢观看"
    keep = {main["key"]}
    main_pt = _choose_font_pt(
        [main_text], main["width"], max(main["height"], 1.2),
        main["size"] or 60.0, max_lines=1,
    ) or (main["size"] or 60.0)
    _set_shape_lines(
        main["shape"], [main_text],
        box_w=main["width"], box_h=max(main["height"], 1.2),
        base_pt=(main["size"] or 60.0), force_size=True, max_lines=1,
    )
    presenters = [
        s for s in usable[1:]
        if s["key"] != main["key"] and re.search(r"汇报人|演讲人|答辩人|汇报者|主讲人", s["text"])
    ]
    presenter_keys = {s["key"] for s in presenters}
    second = next(
        (
            s for s in usable[1:]
            if s["key"] != main["key"] and s["key"] not in presenter_keys
            and s["width"] >= 1.5 and s["height"] >= 0.4
        ),
        None,
    )
    if second is not None:
        keep.add(second["key"])
        sub = str((page or {}).get("subtitle") or "").strip() or "感谢聆听 · 敬请指正"
        # 封面原有大标题占位很低，改成单行「谢谢观看」后副标题容易贴上去：按主标题实际字高下移避让
        needed_top = main["top"] + main_pt / 72.0 * 1.15 + 0.12
        if second["top"] < needed_top:
            try:
                from pptx.util import Inches

                second["shape"].top = Inches(min(needed_top, 6.4))
                second["top"] = min(needed_top, 6.4)
            except Exception:  # noqa: BLE001
                pass
        _set_shape_lines(
            second["shape"], [sub],
            box_w=second["width"], box_h=min(max(second["height"], 0.6), 1.2),
            base_pt=min(second["size"] or 36.0, 32.0), force_size=True, max_lines=1,
        )
    for s in presenters:
        keep.add(s["key"])
        _set_shape_lines(
            s["shape"], ["汇报人：Office Agent"],
            box_w=s["width"], box_h=s["height"], base_pt=(s["size"] or 14.0), force_size=True,
        )
    _wipe_stray_text(slide, keep)


def fill_template_pptx(
    template_path: Path,
    out_path: Path,
    pages: list[dict[str, Any]],
    *,
    deck_title: str = "",
    deck_body: str = "",
    template_query: str = "",
) -> dict[str, Any]:
    """用真实模板填充整份 PPT；返回填充统计。槽位不够等无法套用时抛 ValueError。"""
    from pptx import Presentation

    prs = Presentation(str(template_path))
    slide_w = _emu_in(prs.slide_width) or 13.333
    slide_h = _emu_in(prs.slide_height) or 7.5
    slides = list(prs.slides)
    if not slides:
        raise ValueError("模板没有幻灯片")
    slide_layouts: dict[int, str] = {}

    analysis: list[dict[str, Any]] = []
    for idx, slide in enumerate(slides):
        kind = _classify_slide(slide, idx, len(slides))
        info: dict[str, Any] = {"kind": kind, "index": idx, "slide": slide}
        if kind == "content":
            info.update(_analyze_content_slide(slide))
            if not _is_usable_content_info(info):
                info["kind"] = "blank"
        analysis.append(info)

    cover_info = next((x for x in analysis if x["kind"] == "cover"), None)
    toc_infos = [x for x in analysis if x["kind"] == "toc"]
    section_infos = [x for x in analysis if x["kind"] == "section"]
    closing_infos = [x for x in analysis if x["kind"] == "closing"]
    content_infos = [
        x for x in analysis if x["kind"] == "content" and _is_usable_content_info(x)
    ]
    deck_icon_theme = "general"
    try:
        from app.services import ppt_icons
        deck_icon_theme = ppt_icons.detect_theme(
            deck_title,
            *[
                f"{p.get('title') or ''} {p.get('subtitle') or ''}"
                for p in pages
                if isinstance(p, dict)
            ],
        )
    except Exception:  # noqa: BLE001
        deck_icon_theme = "general"
    for x in analysis:
        x["_icon_theme"] = deck_icon_theme

    content_pages = [
        p for p in pages
        if str(p.get("layout") or "") not in ("cover", "toc", "section", "closing")
    ]
    if not cover_info or not content_infos:
        raise ValueError("模板缺少封面或可填充内容页")
    if len(content_pages) > len(content_infos):
        raise ValueError(f"模板内容页不足：需要 {len(content_pages)}，仅 {len(content_infos)}")
    if len(content_pages) == 0:
        raise ValueError("没有可填充的内容页")

    # 模板是否有真正适合「一句观点」的单槽位页；没有就别硬塞进多栏页（会留下半页空卡片）
    has_quote_page = any(
        len(x.get("slots") or []) == 1 and _is_usable_content_info(x) for x in content_infos
    )
    clone_statement = any(
        str(p.get("layout") or "") in ("statement", "quote") for p in content_pages
    ) and not has_quote_page
    # 在填封面之前先把「原汁原味」的封面克隆好：填完封面后副标题会被清空，再克隆就缺槽位了
    cloned_statement_slide = None
    cloned_statement_idx: int | None = None
    statement_clone_used = False
    if clone_statement and cover_info is not None:
        cloned_statement_slide = _clone_cover_as_closing(prs, cover_info["slide"])
        cloned_statement_idx = len(prs.slides) - 1
    cloned_closing_slide = None
    cloned_closing_idx: int | None = None
    need_closing_clone = (not closing_infos) and any(
        str(p.get("layout") or "") == "closing" for p in pages
    )
    if need_closing_clone and cover_info is not None:
        cloned_closing_slide = _clone_cover_as_closing(prs, cover_info["slide"])
        cloned_closing_idx = len(prs.slides) - 1

    # 先按槽位数量匹配每个内容页 → 模板内容页（一对一）
    used_content: set[int] = set()
    assigned: dict[int, dict[str, Any]] = {}
    statement_skip_done = False
    for pi, page in enumerate(content_pages):
        layout = str(page.get("layout") or "")
        if clone_statement and layout in ("statement", "quote") and not statement_skip_done:
            statement_skip_done = True
            continue
        chart_cats, chart_series = _parse_chart_series(page) if layout == "chart" else ([], [])
        want_chart_type = str(page.get("chart_type") or "").lower()
        if layout == "chart" and not want_chart_type:
            ttl = str(page.get("title") or "")
            if any(k in ttl for k in ("占比", "构成", "结构", "份额")):
                want_chart_type = "pie"
            elif any(k in ttl for k in ("趋势", "走势", "变化", "增长")):
                want_chart_type = "line"
            else:
                want_chart_type = "bar"
        want = max(1, len(_page_items(page)))
        best = None
        best_score = -1e9
        for info in content_infos:
            if info["index"] in used_content:
                continue
            n_slots = len(info["slots"])
            pairs = info.get("pairs", 0)
            filler_hits = info.get("filler_hits", 0)
            tables = info.get("tables") or []
            charts = info.get("charts", 0)
            chart_main = [
                ci for ci in (info.get("chart_infos") or [])
                if ci.get("main") and int(ci.get("n_series") or 0) > 0
            ]
            if layout == "chart" and chart_cats and chart_series and chart_main:
                ci = max(chart_main, key=lambda c: float(c.get("width") or 0) * float(c.get("height") or 0))
                score = 10.0
                score -= abs(int(ci.get("n_series") or 1) - len(chart_series)) * 0.9
                ct = str(ci.get("chart_type") or "").upper()
                if want_chart_type in ("pie", "doughnut"):
                    score += 2.0 if ("PIE" in ct or "DOUGHNUT" in ct) else -1.5
                elif want_chart_type == "line":
                    score += 2.0 if ("LINE" in ct or "AREA" in ct) else 0.4
                else:
                    if "COLUMN" in ct or "BAR" in ct:
                        score += 2.0
                    elif "AREA" in ct:
                        score -= 1.0
                    else:
                        score += 0.4
                pair_slots = sum(1 for sl in info["slots"] if sl.get("h") is not None)
                score -= abs(pair_slots - min(max(want, 1), 4)) * 0.6
                score -= float(ci.get("overlap_ratio") or 0) * 4.0
                area = float(ci.get("width") or 0) * float(ci.get("height") or 0)
                score -= (1.0 - min(1.0, area / 20.0)) * 1.2
            elif layout == "table":
                has_table = len(tables) == 1 and not charts
                if has_table:
                    score = 4.0
                    try:
                        tr = len(tables[0]["shape"].table.rows)
                        tc = len(tables[0]["shape"].table.columns)
                        score -= abs(tr - 5) * 0.2 + abs(tc - 4) * 0.2
                    except Exception:  # noqa: BLE001
                        pass
                else:
                    score = -abs(n_slots - min(want, 6)) * 1.4
                    if pairs >= min(want, 4):
                        score += 1.2
                    # 表格行内容长：槽位过小（小圆圈/细条）会把文字挤爆，直接避开
                    small = 0
                    for sl in info["slots"]:
                        box = sl.get("b") or {}
                        if float(box.get("width") or 0) < 1.4 or float(box.get("height") or 0) < 0.5:
                            small += 1
                    if small:
                        score -= small * 1.5
                    if tables or charts:
                        score -= 6.0  # 不把别的页塞进带样例表格/图表的模板页
            else:
                if tables or charts:
                    score = -8.0  # 避免模板样例表格/图表数据残留在普通内容页上
                else:
                    score = -abs(n_slots - min(want, 6)) * 2.0
                    if want > 1 and n_slots >= min(want, 4):
                        score += 0.8
                    if want == 1 and n_slots == 1:
                        score += 1.2
                    if n_slots > want:
                        # 多出的结构化卡片/时间线槽位会留下空白卡片：尽量选与要点数一致的版式
                        score -= (n_slots - want) * (
                            1.3 if layout in ("kpi", "cards", "timeline", "matrix") else 0.4
                        )
                    if layout in ("kpi", "cards", "timeline", "matrix") and pairs >= 2:
                        score += 0.6
                    if layout in ("kpi", "cards", "timeline", "matrix"):
                        if pairs < min(want, n_slots):
                            score -= 0.9
                        # 槽位数与要点数一致时优先，避免多出一个配对的空卡片
                        if n_slots == want:
                            score += 1.2
                    # 每个槽位都有配对的标题/正文时，避免“正文槽被当成额外条目”或底部大段落款
                    if want >= 2 and n_slots == pairs and pairs >= min(want, 4):
                        score += 0.35
                    if layout in ("statement", "quote"):
                        if n_slots == 1:
                            score += 3.0
                    if filler_hits >= 1:
                        score += 0.5
            # 同分时优先模板里靠前的页面，保持模板原本的节奏
            score -= info["index"] * 0.001
            if score > best_score:
                best_score = score
                best = info
        if best is None:
            raise ValueError("没有可用的模板内容页")
        used_content.add(best["index"])
        assigned[pi] = best

    order: list[int] = []
    toc_used = 0
    section_used = 0
    closing_used = False
    meta_line = ""
    for page in pages:
        layout = str(page.get("layout") or "")
        if layout == "cover":
            if cover_info["index"] not in order:
                meta_line = str(page.get("meta") or "")
                _fill_cover(cover_info["slide"], page, deck_title, meta_line)
                order.append(cover_info["index"])
                slide_layouts[cover_info["index"]] = "cover"
        elif layout == "toc":
            if toc_used < len(toc_infos):
                info = toc_infos[toc_used]
                toc_used += 1
                raw_items = [str(x) for x in (page.get("items") or []) if str(x).strip()]
                # 目录项去掉序号/项目符号，交给模板排版
                clean_items = [re.sub(r"^(?:\d+[.、)）]|[-•·●▪])\s*", "", it).strip() for it in raw_items]
                _fill_toc(info["slide"], clean_items)
                if info["index"] not in order:
                    order.append(info["index"])
                    slide_layouts[info["index"]] = "toc"
        elif layout == "section":
            if section_used < len(section_infos):
                info = section_infos[section_used]
                section_used += 1
                _fill_section(info["slide"], page, section_used)
                if info["index"] not in order:
                    order.append(info["index"])
                    slide_layouts[info["index"]] = "section"
        elif (
            layout in ("statement", "quote")
            and cloned_statement_slide is not None
            and not statement_clone_used
        ):
            statement_clone_used = True
            _fill_cloned_statement(cloned_statement_slide, page)
            if cloned_statement_idx is not None and cloned_statement_idx not in order:
                order.append(cloned_statement_idx)
                slide_layouts[cloned_statement_idx] = layout
        elif layout == "closing":
            if closing_infos and not closing_used:
                info = closing_infos[0]
                closing_used = True
                _fill_closing(info["slide"], page)
                if info["index"] not in order:
                    order.append(info["index"])
                    slide_layouts[info["index"]] = "closing"
            elif cloned_closing_slide is not None and not closing_used:
                # 模板本身没有结尾页（如 15034 末页是广告页）：用预克隆的封面改成结尾页
                closing_used = True
                _fill_cloned_closing(cloned_closing_slide, page)
                if cloned_closing_idx is not None and cloned_closing_idx not in order:
                    order.append(cloned_closing_idx)
                    slide_layouts[cloned_closing_idx] = "closing"
        else:
            pi = content_pages.index(page)
            info = assigned.get(pi)
            if info is None:
                continue
            tables = info.get("tables") or []
            chart_main = [
                ci for ci in (info.get("chart_infos") or [])
                if ci.get("main") and int(ci.get("n_series") or 0) > 0
            ]
            if layout == "chart" and chart_main:
                _apply_chart_page(info, page)
            elif layout == "table" and len(tables) == 1 and not info.get("charts"):
                _apply_table_page(info, page)
            else:
                _apply_items_to_content(info, page)
            if layout == "image":
                img = page.get("image")
                _insert_user_images(info["slide"], [img] if isinstance(img, dict) else [], slide_w, slide_h)
            elif layout == "gallery":
                _insert_user_images(info["slide"], list(page.get("images") or []), slide_w, slide_h)
            if info["index"] not in order:
                order.append(info["index"])
                slide_layouts[info["index"]] = layout or "content"
    if cover_info["index"] not in order:
        # 页面列表里没写 cover 时也保留模板封面
        fake_cover = {"layout": "cover", "title": deck_title or "演示文稿", "subtitle": "", "meta": meta_line}
        _fill_cover(cover_info["slide"], fake_cover, deck_title, meta_line)
        order.insert(0, cover_info["index"])
        slide_layouts[cover_info["index"]] = "cover"
    if closing_infos and not closing_used:
        _fill_closing(closing_infos[0]["slide"], None)
        order.append(closing_infos[0]["index"])
        slide_layouts[closing_infos[0]["index"]] = "closing"

    # 全篇统一收尾：替换模板 LOGO 徽标、处理只在单页版式里的英文装饰词
    for idx in order:
        try:
            sl = prs.slides[idx]
            _polish_logo_badges(sl, deck_title)
            _replace_layout_english(sl, deck_title)
        except Exception:  # noqa: BLE001
            continue
    _replace_template_slogans(prs, deck_title)

    _prune_and_reorder(prs, order)

    # R84：宣传类模板的品牌锁合与图片蒙版编排（学校/美食/文旅）。普通汇报保持原样。
    ordered_layouts = [slide_layouts.get(idx, "") for idx in order]
    promo_stats: dict[str, Any] = {}
    try:
        from .ppt_brand import enhance_promo_deck

        promo_stats = enhance_promo_deck(
            prs, ordered_layouts,
            title=deck_title, body=deck_body, template_query=template_query,
        )
    except Exception as exc:  # noqa: BLE001
        logger.info("promo deck enhancement failed: %s", exc)
        promo_stats = {"promo_kind": "", "promo_error": str(exc)[:160]}

    out_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_path))
    icon_count = 0
    masked_pictures = 0
    mask_layers = 0
    try:
        for s in prs.slides:
            for sh in s.shapes:
                nm = str(getattr(sh, "name", "") or "")
                if nm.startswith("oa_icon_"):
                    icon_count += 1
                elif nm in ("oa_masked_picture", "oa_brand_masked_photo"):
                    masked_pictures += 1
                elif nm.startswith("oa_mask_"):
                    mask_layers += 1
    except Exception:  # noqa: BLE001
        icon_count = 0
    result = {
        "slides": len(order),
        "source": "online",
        "site": YPPT_SOURCE_NAME,
        "icons": icon_count,
        "masked_pictures": masked_pictures,
        "mask_layers": mask_layers,
        "assignments": [
            (
                str(p.get("layout") or ""),
                str(p.get("title") or "")[:16],
                assigned[pi]["index"] if pi in assigned else 0,
            )
            for pi, p in enumerate(content_pages)
        ],
    }
    result.update(promo_stats)
    return result


def render_with_online_template(
    pages: list[dict[str, Any]],
    out_path: Path,
    *,
    title: str,
    template_query: str = "",
    body: str = "",
    subtitle: str = "",
    cache_dir: Path,
    timeout: float = 24.0,
) -> dict[str, Any] | None:
    """检索免费真实模板并填充；任何环节失败都返回 None（调用方回退内置引擎）。"""
    queries = derive_template_queries(template_query, title, body, subtitle)
    if not queries:
        return None
    # 图片页也能放进模板槽位，所以按全部内容页计数
    need_content = sum(
        1 for p in pages if str(p.get("layout") or "") not in ("cover", "toc", "section", "closing")
    )
    t0 = time.monotonic()
    info = find_template(queries, cache_dir, timeout=timeout, min_content_slides=max(1, need_content))
    if info is None:
        return None
    try:
        stats = fill_template_pptx(
            info["path"], out_path, pages, deck_title=title,
            deck_body=body, template_query=template_query,
        )
    except Exception as exc:  # noqa: BLE001
        logger.info("online template fill failed template=%s err=%s", info.get("title"), exc)
        return None
    stats.update(
        {
            "template_title": info.get("title") or "",
            "template_url": info.get("url") or "",
            "template_site": info.get("source") or YPPT_SOURCE_NAME,
            "queries": queries,
            "elapsed_s": round(time.monotonic() - t0, 2),
        }
    )
    return stats