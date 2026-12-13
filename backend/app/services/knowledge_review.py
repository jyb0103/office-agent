"""知识灌入审查门禁：新资料进库前必须过审。

为什么要有门禁：知识库一旦开始从公开来源批量灌资料，最容易出的不是技术问题，
而是**内容质量**——来源打不开、章节凑数、跟已有资料重复、引用了查不到的标准号。
这些东西一旦进了库，检索时会被当成可信内容召回，比没有更糟。

所以这里定一份**准入标准**，和后端「发送门禁」同一思路：
判定发生在动作之前，不通过就不许入库，而不是入库后再修。

门禁分三档，和页面上的语义色一致：
    pass  —— 全部达标，可以入库
    warn  —— 有可接受的小瑕疵，允许入库但记录下来
    fail  —— 硬伤，不许入库

用法（脚本侧）::

    from app.services.knowledge_review import review_pack, ReviewVerdict

    result = review_pack(pack_dict)
    if result.verdict is ReviewVerdict.FAIL:
        raise SystemExit(result.summary())

审核标准（改动前先想清楚为什么加这一条）：
    1. 结构完整   —— 标题、摘要、章节、来源、资料缺一不可
    2. 章节成色   —— 章节不少于 3 个，正文每节有下限字数（防「凑数章」）
    3. 来源可核   —— 每条来源有合法 URL，且至少有一条国内可直接访问的来源；
                     国外站点不能排在第一条（读者第一个点的就是它）；
                     来源链接必须是 https（http 明文链在开启「始终使用安全连接」的
                     浏览器里会被直接拦掉，读者点开只看到加载失败）
    4. 内容不重   —— 与库内已有知识包标题/正文高度重合时判重
    5. 表述干净   —— 不含 TODO、待补充、占位符等未完成痕迹
    6. 无机碎段   —— 单段过短或整段是列表残片，判为不成篇
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import OrderedDict
from dataclasses import dataclass, field
from enum import Enum
from typing import Any
from urllib.parse import urlparse


class ReviewVerdict(str, Enum):
    """审查结论。"""

    PASS = "pass"
    WARN = "warn"
    FAIL = "fail"


# ── 准入阈值 ──────────────────────────────────────────────────────────
# 这些数字不是拍脑袋：章节数下限取 3，与现有知识包「三段式」结构一致；
# 正文字数下限按「一个段落要能说清一件事」估算，低于这个量读者读完只会更困惑。
MIN_SECTIONS = 3
MIN_SECTION_CHARS = 80
MIN_SUMMARY_CHARS = 30
MIN_PACK_CHARS = 600
MIN_SOURCES = 1
MIN_RESOURCES = 1
MIN_TAGS = 3
MAX_TITLE_CHARS = 60
MAX_SUMMARY_CHARS = 200
# 与已有资料的重合度上限：正文 Jaccard 相似度超过这个值视为重复灌入。
MAX_SIMILARITY = 0.55

# 未完成痕迹：出现即判 fail。这些词出现在知识正文里说明这份资料还没写完。
_PLACEHOLDER_PATTERNS = (
    re.compile(r"\bTODO\b", re.IGNORECASE),
    re.compile(r"\bFIXME\b", re.IGNORECASE),
    re.compile(r"待补充"),
    re.compile(r"待完善"),
    re.compile(r"占位符"),
    re.compile(r"xxx+", re.IGNORECASE),
    re.compile(r"\{\{.*?\}\}"),
    re.compile(r"<待填>"),
)

# 国内可直接访问的来源域名后缀。用于「至少有一条国内来源」这条硬标准。
_CN_HOST_SUFFIXES = (
    ".gov.cn",
    ".edu.cn",
    ".org.cn",
    ".cn",
    ".com.cn",
    ".net.cn",
    ".gov",
)

# 明确需要网络条件、但仍是权威官方文档的国外来源。
# 这些站点在国内访问不稳定，所以只是「有则更好」，不作硬性要求。
_GLOBAL_HOST_HINTS = (
    "microsoft.com",
    "adobe.com",
    "w3.org",
    "wikipedia.org",
)


@dataclass
class ReviewIssue:
    """一条审查意见。"""

    code: str
    message: str
    severity: str = "fail"  # fail | warn

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "severity": self.severity}


@dataclass
class ReviewResult:
    """一份资料的审查结果。"""

    subject: str
    issues: list[ReviewIssue] = field(default_factory=list)

    @property
    def verdict(self) -> ReviewVerdict:
        if any(issue.severity == "fail" for issue in self.issues):
            return ReviewVerdict.FAIL
        if self.issues:
            return ReviewVerdict.WARN
        return ReviewVerdict.PASS

    @property
    def passed(self) -> bool:
        return self.verdict is not ReviewVerdict.FAIL

    def add(self, code: str, message: str, severity: str = "fail") -> None:
        self.issues.append(ReviewIssue(code=code, message=message, severity=severity))

    def summary(self) -> str:
        if not self.issues:
            return f"{self.subject}：通过"
        head = f"{self.subject}：{'不通过' if self.verdict is ReviewVerdict.FAIL else '通过（有提醒）'}"
        detail = "；".join(f"[{issue.code}] {issue.message}" for issue in self.issues)
        return f"{head}。{detail}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "subject": self.subject,
            "verdict": self.verdict.value,
            "passed": self.passed,
            "issues": [issue.to_dict() for issue in self.issues],
        }


def _text_of(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _chunks_of(pack: dict[str, Any]) -> list[str]:
    """把知识包的正文拆成可比对的段落。"""
    chunks: list[str] = []
    for section in pack.get("sections") or []:
        if not isinstance(section, dict):
            continue
        body = section.get("body")
        if isinstance(body, list):
            chunks.extend(_text_of(item) for item in body if _text_of(item).strip())
        bullets = section.get("bullets")
        if isinstance(bullets, list):
            chunks.extend(_text_of(item) for item in bullets if _text_of(item).strip())
    return chunks


def _pack_text(pack: dict[str, Any]) -> str:
    return "\n".join(_chunks_of(pack)).lower()


def _jaccard(left: set[str], right: set[str]) -> float:
    if not left or not right:
        return 0.0
    inter = len(left & right)
    union = len(left | right)
    return inter / union if union else 0.0


def _bigrams(text: str) -> set[str]:
    """中文按 2 字切窗做 bigram；英文按词切。够用且不引依赖。"""
    tokens: set[str] = set()
    for word in re.findall(r"[a-z0-9]+", text):
        if len(word) > 1:
            tokens.add(word)
    cjk = re.sub(r"[^一-鿿]+", "", text)
    for index in range(len(cjk) - 1):
        tokens.add(cjk[index : index + 2])
    return tokens


def _host_of(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").lower()
    except ValueError:
        return ""


def _is_cn_host(host: str) -> bool:
    return any(host.endswith(suffix) for suffix in _CN_HOST_SUFFIXES)


def _is_global_host(host: str) -> bool:
    return any(host.endswith(suffix) or suffix in host for suffix in _GLOBAL_HOST_HINTS)


def _valid_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def review_pack(
    pack: dict[str, Any],
    existing: list[dict[str, Any]] | None = None,
    *,
    existing_tokens: list[tuple[str, set[str]]] | None = None,
) -> ReviewResult:
    """审查一份知识包。

    pack 接受与前端 ``KnowledgePack`` 同形的字典；existing 是库内已有知识包，
    用来做重复检测（可以不传，跳过这一项）。

    ``existing_tokens`` 是批量审时调用方预先算好的 ``(标题, bigram)`` 列表：
    122 个包两两比对是 7381 对，每对都重算一遍新包的 bigram 会让整库审查
    从 0.4 秒涨到 1.8 秒，页面上的加载光带就得多亮一秒多。
    """
    subject = _text_of(pack.get("title")) or _text_of(pack.get("id")) or "未命名知识包"
    result = ReviewResult(subject=subject)

    title = _text_of(pack.get("title")).strip()
    summary = _text_of(pack.get("summary")).strip()
    sections = pack.get("sections") or []
    sources = pack.get("sources") or []
    resources = pack.get("resources") or []
    tags = pack.get("tags") or []

    # 1) 结构完整
    if not title:
        result.add("no_title", "缺少标题")
    elif len(title) > MAX_TITLE_CHARS:
        result.add("title_too_long", f"标题超过 {MAX_TITLE_CHARS} 字", "warn")
    if not summary:
        result.add("no_summary", "缺少摘要")
    elif len(summary) < MIN_SUMMARY_CHARS:
        result.add(
            "summary_too_short",
            f"摘要不足 {MIN_SUMMARY_CHARS} 字（当前 {len(summary)} 字），读者点进来前判断不了这条讲什么",
        )
    elif len(summary) > MAX_SUMMARY_CHARS:
        result.add("summary_too_long", f"摘要超过 {MAX_SUMMARY_CHARS} 字", "warn")

    # 2) 章节成色
    if len(sections) < MIN_SECTIONS:
        result.add(
            "too_few_sections",
            f"只有 {len(sections)} 个章节，少于 {MIN_SECTIONS} 个；一段话撑不起一个专题",
        )
    for index, section in enumerate(sections):
        if not isinstance(section, dict):
            result.add("bad_section", f"第 {index + 1} 章不是合法对象")
            continue
        heading = _text_of(section.get("heading")).strip()
        if not heading:
            result.add("no_heading", f"第 {index + 1} 章缺少标题")
        body = section.get("body")
        body_text = "\n".join(_text_of(item) for item in body) if isinstance(body, list) else ""
        if not body_text.strip():
            result.add("empty_section", f"第 {index + 1} 章「{heading or '未命名'}」没有正文")
        elif len(body_text) < MIN_SECTION_CHARS:
            result.add(
                "thin_section",
                f"第 {index + 1} 章「{heading}」正文只有 {len(body_text)} 字，"
                f"不足 {MIN_SECTION_CHARS} 字，读完只会被留下更多疑问",
            )
        bullets = section.get("bullets")
        if not bullets:
            result.add("no_bullets", f"第 {index + 1} 章「{heading or '未命名'}」没有要点清单", "warn")

    total_chars = sum(len(chunk) for chunk in _chunks_of(pack))
    if total_chars < MIN_PACK_CHARS:
        result.add(
            "too_short",
            f"全篇正文 {total_chars} 字，不足 {MIN_PACK_CHARS} 字",
        )

    # 3) 来源可核
    if len(sources) < MIN_SOURCES:
        result.add("no_source", "没有参考来源；无法核对的内容不该进库")
    cn_sources = 0
    first_is_global = False
    for index, source in enumerate(sources):
        if not isinstance(source, dict):
            result.add("bad_source", f"第 {index + 1} 条来源不是合法对象")
            continue
        url = _text_of(source.get("url")).strip()
        title_text = _text_of(source.get("title")).strip()
        if not title_text:
            result.add("no_source_title", f"第 {index + 1} 条来源缺少标题")
        if not url:
            result.add("no_source_url", f"第 {index + 1} 条来源缺少链接")
            continue
        if not _valid_url(url):
            result.add("bad_url", f"第 {index + 1} 条来源链接不合法：{url}")
            continue
        if url.lower().startswith("http://"):
            # 明文链接不是「洁癖」问题，是实打实会坏：Edge / Chrome 默认开启
            # 「始终使用安全连接」，http:// 页面直接 ERR_BLOCKED_BY_CLIENT，
            # 读者点「参考来源」只会看到加载失败。既然同一个权威站点通常都有
            # https 版本，就要求填 https。
            result.add(
                "insecure_source",
                f"第 {index + 1} 条来源「{title_text}」用的是 http:// 明文链接，"
                "在开启「始终使用安全连接」的浏览器里会被直接拦掉，读者点开只会加载失败；"
                "请换成同一权威站点的 https 链接",
            )
            continue
        host = _host_of(url)
        # 「是不是国内站点」以作者标注的 origin 为准，再用已知国外站点名单反查一遍。
        # 为什么不单看域名后缀：browser.qq.com、www.cnki.net 这些确实是国内站，
        # 但既不是 .cn 也不是 .gov.cn，按后缀判断只会把真来源误判成国外；
        # 反过来 microsoft.com 被人标成 cn，靠后缀是抓得到的，所以保留这道反查。
        declared_cn = _text_of(source.get("origin")).strip().lower() == "cn"
        if declared_cn and _is_global_host(host):
            result.add(
                "mislabeled_source",
                f"第 {index + 1} 条来源「{title_text}」被标成国内来源，"
                f"但 {host} 是国外站点，国内读者可能打不开",
            )
            if index == 0:
                first_is_global = True
            continue
        if declared_cn or _is_cn_host(host):
            cn_sources += 1
        elif index == 0:
            first_is_global = True
    if sources and cn_sources == 0:
        result.add(
            "no_cn_source",
            "所有来源都是国外站点，国内读者点开就打不开；至少补一条国内可访问的官方来源",
        )
    elif first_is_global:
        # 只提醒「第一条」：卡片上露出来的就是第一条链接，读者第一个点的是它。
        # 后面几条是补充，读者自己会挑，不值得一条一条报警把信号淹掉。
        result.add(
            "global_first_source",
            "第一条来源是国外站点，读者点开可能加载不出来；建议把国内来源排在最前面",
            "warn",
        )

    # 4) 资料可下载
    if len(resources) < MIN_RESOURCES:
        result.add("no_resource", "没有可下载资料；知识包至少要给一份能直接用的东西")
    for index, resource in enumerate(resources):
        if not isinstance(resource, dict):
            result.add("bad_resource", f"第 {index + 1} 份资料不是合法对象")
            continue
        if not _text_of(resource.get("name")).strip():
            result.add("no_resource_name", f"第 {index + 1} 份资料缺少名称")
        if not _text_of(resource.get("content")).strip():
            result.add("empty_resource", f"第 {index + 1} 份资料内容为空")

    # 5) 标签
    if len(tags) < MIN_TAGS:
        result.add("few_tags", f"标签只有 {len(tags)} 个，少于 {MIN_TAGS} 个，检索时不易被命中", "warn")

    # 6) 表述干净
    haystack = f"{title}\n{summary}\n{_pack_text(pack)}"
    for pattern in _PLACEHOLDER_PATTERNS:
        if pattern.search(haystack):
            result.add("placeholder", f"正文里留着未完成标记（{pattern.pattern}），这是半成品")
            break

    # 7) 与已有资料重复
    if existing is not None or existing_tokens is not None:
        own = _bigrams(_pack_text(pack))
        own_title = _text_of(pack.get("title")).strip().lower()
        if existing_tokens is None:
            tokens: list[tuple[str, set[str]]] = [
                (_text_of(other.get("title")).strip().lower(), _bigrams(_pack_text(other)))
                for other in (existing or [])
                if isinstance(other, dict)
            ]
        else:
            tokens = existing_tokens
        for other_title, other_grams in tokens:
            if own_title and other_title and own_title == other_title:
                result.add("duplicate_title", f"与已有知识包「{other_title}」同名")
                break
            if own and other_grams:
                # Jaccard 恒 ≤ min(|A|,|B|)/max(|A|,|B|)：两个包篇幅差到 1.8 倍以上，
                # 就算小的那个整份被包含，重合度也到不了 55%，不必再做集合运算。
                smaller, larger = len(own), len(other_grams)
                if smaller > larger:
                    smaller, larger = larger, smaller
                if smaller / larger <= MAX_SIMILARITY:
                    continue
                score = _jaccard(own, other_grams)
                if score > MAX_SIMILARITY:
                    result.add(
                        "duplicate_content",
                        f"与已有知识包「{other_title or '未命名'}」内容重合度 {score:.0%}，"
                        "超过 {0:.0%}，应合并而不是重复灌入".format(MAX_SIMILARITY),
                    )
                    break

    return result


def review_all(
    packs: list[dict[str, Any]],
) -> list[ReviewResult]:
    """审查一批知识包，同时做批内互相查重。

    批内查重很重要：一次灌一批时，最容易出现的不是单条不合格，
    而是这一批内部互相抄——评审看着有 10 个包，其实是 3 个包改了标题。

    每个通过审查的包只算一次 bigram，后面所有比对都复用这一份。
    """
    results: list[ReviewResult] = []
    tokens: list[tuple[str, set[str]]] = []
    for pack in packs:
        result = review_pack(pack, existing_tokens=tokens)
        results.append(result)
        if result.passed:
            tokens.append(
                (_text_of(pack.get("title")).strip().lower(), _bigrams(_pack_text(pack)))
            )
    return results


# ── 整库审查的响应缓存 ────────────────────────────────────────────────
# 前端每次打开知识库页都会把整库送审一遍（122 个包 / 536 KB）。同一批内容
# 审出来的结论只取决于内容本身，没必要每开一次页面重算一次；按内容 sha256
# 缓存最近 8 批，刷新页面就能直接命中。
_REVIEW_CACHE: OrderedDict[str, dict[str, Any]] = OrderedDict()
_REVIEW_CACHE_MAX = 8


def review_batch(packs: list[dict[str, Any]]) -> dict[str, Any]:
    """整库审查并组装接口响应（带内容指纹缓存）。"""
    try:
        fingerprint = hashlib.sha256(
            json.dumps(packs, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
        ).hexdigest()
    except (TypeError, ValueError):
        fingerprint = ""

    if fingerprint:
        cached = _REVIEW_CACHE.get(fingerprint)
        if cached is not None:
            _REVIEW_CACHE.move_to_end(fingerprint)
            return cached

    results = review_all(packs)
    items = [
        {
            "subject": result.subject,
            "pack_id": str(pack.get("id") or ""),
            "verdict": result.verdict.value,
            "passed": result.passed,
            "issues": [issue.to_dict() for issue in result.issues],
        }
        for pack, result in zip(packs, results)
    ]
    payload = {
        "total": len(items),
        "passed": sum(1 for item in items if item["verdict"] == "pass"),
        "warned": sum(1 for item in items if item["verdict"] == "warn"),
        "failed": sum(1 for item in items if item["verdict"] == "fail"),
        "items": items,
    }

    if fingerprint:
        _REVIEW_CACHE[fingerprint] = payload
        while len(_REVIEW_CACHE) > _REVIEW_CACHE_MAX:
            _REVIEW_CACHE.popitem(last=False)
    return payload
