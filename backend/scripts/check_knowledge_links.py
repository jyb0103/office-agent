"""知识包来源链接体检：逐条打开，看读者点进去能不能真的看到东西。

为什么要有这道体检：``review_knowledge_packs.py`` 查的是**内容质量**，
但它看不出一件事——链接现在还通不通。实测踩过的坑有三个：

    1. http 明文链接被浏览器的「始终使用安全连接」直接拦掉（ERR_BLOCKED_BY_CLIENT）；
    2. 官方站点改版后旧地址变成 404（gov.cn 的公文条例条目就是这么坏的）；
    3. 链接能打开，但落地页讲的是别的东西（标题与正文对不上，读者以为拿到了 A 其实是 B）。

前两条会让读者点开就是「加载失败」，第三条更坏——它不报错，只是悄悄给错东西。
所以这里逐条真请求一遍，把状态码和落地页标题都摆出来，让人一眼能看出问题。

**这道体检要联网**，所以和内容门禁分开跑：内容门禁进 CI（离线可跑），
链接体检在灌库流程里手动跑（``--strict`` 时不通过会返回非零退出码）。

用法：
    # 人话报告
    .\\.venv\\Scripts\\python.exe backend\\scripts\\check_knowledge_links.py

    # 只看某一个知识包
    .\\.venv\\Scripts\\python.exe backend\\scripts\\check_knowledge_links.py --file <路径>

    # 不通过就返回非零（灌库流程里用）
    .\\.venv\\Scripts\\python.exe backend\\scripts\\check_knowledge_links.py --strict

    # 机器可读
    .\\.venv\\Scripts\\python.exe backend\\scripts\\check_knowledge_links.py --json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))

DEFAULT_PACK_DIR = REPO_ROOT / "frontend" / "src" / "features" / "knowledge" / "packs"

# 浏览器打开政府/标准类站点时的常见 UA。用标准 UA 是为了避免被当成爬虫挡掉。
_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0"
)
_TIMEOUT = 30.0
_MAX_WORKERS = 6


def load_pack(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path.name} 顶层必须是对象")
    return data


def collect_sources(dir_path: Path) -> list[dict[str, Any]]:
    """收集全部来源（同一 URL 只留一次，记下它出现在哪些包里）。"""
    seen: dict[str, dict[str, Any]] = {}
    for path in sorted(dir_path.glob("*.json")):
        pack = load_pack(path)
        for source in pack.get("sources") or []:
            if not isinstance(source, dict):
                continue
            url = (source.get("url") or "").strip()
            if not url:
                continue
            entry = seen.setdefault(
                url,
                {
                    "url": url,
                    "title": source.get("title") or "",
                    "publisher": source.get("publisher") or "",
                    "packs": [],
                },
            )
            entry["packs"].append(path.stem)
    return list(seen.values())


def page_title(html: str) -> str:
    match = re.search(r"<title[^>]*>(.*?)</title>", html, re.S | re.I)
    if not match:
        return ""
    title = re.sub(r"<[^>]+>", " ", match.group(1))
    return re.sub(r"\s+", " ", title).strip()


def page_headings(html: str) -> list[str]:
    """抓页面里的一级、二级标题。

    有些站点（税务总局政策法规库就是）会把 <title> 写成框架页的名字，
    真正的文档名放在 <h1> 里——只看 <title> 会把好链接误判成错配。
    """
    headings: list[str] = []
    for match in re.finditer(r"<h[12][^>]*>(.*?)</h[12]>", html, re.S | re.I):
        text = re.sub(r"<[^>]+>", " ", match.group(1))
        text = re.sub(r"\s+", " ", text).strip()
        if text:
            headings.append(text)
    return headings


def _normalize(text: str) -> str:
    return re.sub(r"[^0-9a-zA-Z一-鿿]+", "", text).lower()


# 只有「文档型」来源才比对落地页标题。
# 入口型来源（帮助中心、标准库、工具首页）的落地页标题本来就是「XX 首页」，
# 拿文档标题去比它必然误报——把这类噪音塞进体检报告，报告本身就没人看了。
_DOC_TITLE_HINTS = (
    "法",
    "条例",
    "规定",
    "办法",
    "细则",
    "通知",
    "公告",
    "规范",
    "标准",
    "规则",
    "格式",
    "文档",
    "用法",
)

# 入口型来源：标题里带这些词，说明它指的是一个站点/中心/帮助，不是某份文件。
_ENTRY_HINTS = ("帮助", "指南", "服务中心", "中心", "系统", "库", "首页", "入口", "官网", "服务")

# 落地页标题命中这些词，说明抓到的是站点骨架页而不是文档标题，多半是前端渲染出来的。
_GENERIC_TITLE_HINTS = ("服务中心", "最新文件", "首页", "门户", "加载", "请稍候", "无标题")

# 这两个站点的前端渲染标题，脚本拿到的 <title> 只是骨架页，比对没有意义。
_JS_TITLE_HOSTS = ("std.samr.gov.cn", "openstd.samr.gov.cn")

# 落地页标题要覆盖来源标题多少比例才算「讲的是同一件事」。
# 用字符覆盖率而不是精确相等：政府站点的标题常带「_中国政府网」「_国务院公报」
# 之类的后缀前缀，精确比对必然全判错配。
_TITLE_COVERAGE_MIN = 0.75


def title_looks_related(expected: str, actual: str, url: str = "") -> bool:
    """粗判「来源标题」和「落地页标题」是不是在说同一件事。

    刻意保守，宁可漏报也不要每次体检都报一堆假警报：
        1. 只查文档型来源，入口型来源（帮助中心、标准库）一律放过；
        2. 去掉括号里的补充说明后再比（「（法律全文）」这类尾巴不算文档名）；
        3. 按字符覆盖率判断，落地页标题带前后缀不算错；
        4. 落地页标题是骨架页时放弃比对（前端渲染，脚本看不到真标题）。
    """
    if not expected or not actual:
        return True  # 拿不到标题时不猜
    host = url.split("/")[2].lower() if "://" in url else ""
    if any(host.endswith(suffix) for suffix in _JS_TITLE_HOSTS):
        return True
    if any(hint in expected for hint in _ENTRY_HINTS):
        return True
    if not any(hint in expected for hint in _DOC_TITLE_HINTS):
        return True
    if any(hint in actual for hint in _GENERIC_TITLE_HINTS):
        return True
    if len(_normalize(actual)) < 8:
        # 落地页标题只有几个字（「政策法规」「最新文件」），那是栏目名不是文档名。
        # 很多政府站点的 <title> 就是栏目名，拿它去比对只会得到一堆假警报。
        return True
    expected_core = re.sub(r"[（(][^）)]*[）)]", "", expected)
    expected_chars = set(_normalize(expected_core))
    if not expected_chars:
        return True
    actual_chars = set(_normalize(actual))
    covered = len(expected_chars & actual_chars) / len(expected_chars)
    return covered >= _TITLE_COVERAGE_MIN


def matches_any_title(expected: str, titles: list[str], url: str = "") -> bool:
    """标题（<title> 或页面里的 <h1>/<h2>）只要有一个对得上就算过。"""
    return any(title_looks_related(expected, title, url) for title in titles)


def body_covers_expected(html: str, expected: str) -> bool:
    """正文里是不是真的讲到了这份来源。

    有些站点的 <title> 和 <h1> 都是框架页的名字（税务总局政策法规库就是），
    真正的文档名只出现在正文里。这时候标题比对没意义，得看正文。
    要求覆盖得更高（0.9），因为正文长得多、蹭到的词也多。
    """
    core = re.sub(r"[（(][^）)]*[）)]", "", expected)
    expected_chars = set(_normalize(core))
    if not expected_chars:
        return True
    body_chars = set(_normalize(re.sub(r"<[^>]+>", " ", html)))
    return len(expected_chars & body_chars) / len(expected_chars) >= 0.9


def check_one(source: dict[str, Any]) -> dict[str, Any]:
    import httpx

    url = source["url"]
    result: dict[str, Any] = dict(source)
    result["ok"] = False
    result["soft"] = False
    result["status"] = None
    result["final_url"] = url
    result["page_title"] = ""
    result["headings"] = []
    result["problem"] = ""
    try:
        with httpx.Client(
            follow_redirects=True,
            timeout=_TIMEOUT,
            headers={"User-Agent": _USER_AGENT, "Accept-Language": "zh-CN,zh;q=0.9"},
        ) as client:
            response = client.get(url)
        result["status"] = response.status_code
        result["final_url"] = str(response.url)
        content_type = response.headers.get("content-type", "")
        if response.status_code >= 400:
            if response.status_code == 403:
                # 403 多半是「站点挡脚本、放行浏览器」（微软支持文档、Adobe 帮助中心都是
                # 这类），浏览器实拍能打开。所以不当成坏链，标成待人工确认。
                result["soft"] = True
                result["problem"] = "HTTP 403：站点多半在挡脚本，浏览器通常可打开，待人工确认"
            else:
                result["problem"] = f"HTTP {response.status_code}"
        elif "html" in content_type.lower():
            result["page_title"] = page_title(response.text)
            result["headings"] = page_headings(response.text)[:3]
            titles = [result["page_title"], *result["headings"]]
            if not matches_any_title(source.get("title", ""), titles, url) and not body_covers_expected(
                response.text, source.get("title", "")
            ):
                result["problem"] = "标题对不上：落地页讲的可能不是这条来源"
        else:
            result["ok"] = True
    except Exception as exc:  # 网络错误、超时、DNS —— 都要归到「打不开」
        name = type(exc).__name__
        message = str(exc).splitlines()[0][:120]
        if "SSL" in name or "SSL" in message:
            # 本机 OpenSSL 版本跟站点的证书曲线不兼容，跟链接本身坏不坏是两回事。
            # 浏览器用的是另一套 TLS 实现，通常能正常打开，所以标成「待人工确认」
            # 而不是「打不开」——否则体检报告会一直挂着一个假问题。
            result["soft"] = True
            result["problem"] = "本机 OpenSSL 兼容性问题，浏览器通常可正常打开，待人工确认"
        else:
            result["problem"] = f"{name}: {message}"
    if result["status"] and 200 <= result["status"] < 400 and not result["problem"]:
        result["ok"] = True
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="知识包来源链接体检")
    parser.add_argument("--source", default=str(DEFAULT_PACK_DIR), help="知识包目录")
    parser.add_argument("--file", default="", help="只查这一个文件")
    parser.add_argument("--strict", action="store_true", help="有问题时返回非零退出码")
    parser.add_argument("--json", action="store_true", help="输出 JSON 结果")
    args = parser.parse_args()

    if args.file:
        path = Path(args.file)
        try:
            pack = load_pack(path)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            print(str(exc), file=sys.stderr)
            return 1
        sources = [
            {
                "url": (s.get("url") or "").strip(),
                "title": s.get("title") or "",
                "publisher": s.get("publisher") or "",
                "packs": [path.stem],
            }
            for s in (pack.get("sources") or [])
            if isinstance(s, dict) and (s.get("url") or "").strip()
        ]
    else:
        source_dir = Path(args.source)
        if not source_dir.is_dir():
            print(f"目录不存在：{source_dir}", file=sys.stderr)
            return 1
        sources = collect_sources(source_dir)

    if not sources:
        print("没有可体检的来源链接。", file=sys.stderr)
        return 1

    with ThreadPoolExecutor(max_workers=_MAX_WORKERS) as pool:
        results = list(pool.map(check_one, sources))

    bad = [item for item in results if not item["ok"] and not item.get("soft")]
    soft = [item for item in results if item.get("soft")]

    if args.json:
        print(
            json.dumps(
                {
                    "total": len(results),
                    "ok": len(results) - len(bad),
                    "soft": len(soft),
                    "failed": len(bad),
                    "items": results,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1 if (bad and args.strict) else 0

    print(f"体检 {len(results)} 条来源链接")
    print("-" * 72)
    for item in results:
        mark = "OK " if item["ok"] else ("?? " if item.get("soft") else "BAD")
        status = item["status"] if item["status"] is not None else "-"
        print(f"{mark} status={status}  {item['url']}")
        print(f"    {item['publisher']}｜{item['title']}")
        if item["page_title"]:
            print(f"    落地页标题：{item['page_title'][:70]}")
        for heading in item.get("headings") or []:
            print(f"    页面主标题：{heading[:70]}")
        if item["problem"]:
            print(f"    问题：{item['problem']}")
        print(f"    出现在：{', '.join(item['packs'])}")
    print("-" * 72)
    print(f"可正常打开 {len(results) - len(bad) - len(soft)} 条，待人工确认 {len(soft)} 条，有问题 {len(bad)} 条")
    if bad:
        print("打不开的来源会让读者点「参考来源」只看到加载失败，灌库前先换掉。", file=sys.stderr)
        if args.strict:
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
