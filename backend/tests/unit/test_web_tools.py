"""公开网页工具单测：解析、限流、SSRF 与工具注册。

不打真实网络：Bing 页面结构用固定 HTML，HTTP 用 `httpx.MockTransport`。
"""

from __future__ import annotations

from io import BytesIO
from types import SimpleNamespace

import httpx
from reportlab.pdfgen import canvas
from app.tools.builtin import web as web_tools
from app.tools.registry import REGISTRY
from app.services.run_service import _compact_tool_output

BING_PAGE = """
<html><body>
<li class="b_algo" data-id="1">
  <h2><a href="https://example.com/docs/start">Getting <strong>Started</strong></a></h2>
  <div class="b_caption"><p class="b_lineclamp2">Python httpx first paragraph about the API.</p></div>
  <cite>example.com</cite>
</li>
<li class="b_algo" data-id="2">
  <h2><a href="https://docs.example.org/guide">Guide</a></h2>
  <div class="b_caption"><p class="b_lineclamp3">Python httpx second result.</p></div>
  <cite>docs.example.org</cite>
</li>
</body></html>
"""

HTML_PAGE = """
<html>
  <head>
    <title>Demo Page</title>
    <meta name="description" content="A page for testing">
  </head>
  <body>
    <nav>Home | Docs | Login</nav>
    <main>
      <h1>Hello</h1>
      <p>World <strong>web</strong> text.</p>
      <script>alert('ignore me')</script>
    </main>
    <footer>Footer links</footer>
  </body>
</html>
"""

SO360_PAGE = """
<ul class="result">
  <li class="res-list" data-result-type="richsum" data-result-pos="1">
    <h3 class="res-title">
      <a href="https://www.so.com/link?m=abc" data-mdurl="https://www.zknu.edu.cn/2024/1016/c5851a149368/page.htm">
        学校智能制造产业学院、智慧能源行业学院揭牌
      </a>
    </h3>
    <div class="res-rich"><span class="res-list-summary">周口师范学院智能制造产业学院、智慧能源行业学院揭牌。</span></div>
    <p class="g-linkinfo"><cite>www.zknu.edu.cn</cite></p>
  </li>
  <li class="res-list" data-result-type="richsum" data-result-pos="2">
    <h3 class="res-title">
      <a href="https://www.so.com/link?m=def" data-mdurl="https://www.zknu.edu.cn/2024/0320/c5851a142903/page.htm">
        我校获批首个省级特色行业学院
      </a>
    </h3>
    <div class="res-rich"><span class="res-list-summary">智慧能源行业学院获批立项建设。</span></div>
    <p class="g-linkinfo"><cite>www.zknu.edu.cn</cite></p>
  </li>
</ul>
"""


def _mock_client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def _allow_all_url(monkeypatch) -> None:
    monkeypatch.setattr(web_tools, "validate_outbound_url", lambda url, **_: url)


def test_web_tools_registered() -> None:
    assert REGISTRY.get("web.search") is not None
    assert REGISTRY.get("web.fetch") is not None
    assert REGISTRY.get("web.search").risk.value == "low"
    assert REGISTRY.get("web.fetch").risk.value == "low"


def test_parse_bing_results_keeps_title_url_and_snippet() -> None:
    results = web_tools._parse_bing_results(BING_PAGE, limit=2)

    assert [item["ref"] for item in results] == ["W1", "W2"]
    assert results[0]["title"] == "Getting Started"
    assert results[0]["url"] == "https://example.com/docs/start"
    assert results[0]["canonical_url"] == "https://example.com/docs/start"
    assert results[0]["snippet"] == "Python httpx first paragraph about the API."
    assert results[1]["domain"] == "docs.example.org"


def test_canonical_result_url_strips_hash_tracking_and_trailing_slash() -> None:
    assert (
        web_tools._canonical_result_url(
            "https://www.zknu.edu.cn/notice/?utm_source=bing&spm=1#top"
        )
        == "https://www.zknu.edu.cn/notice"
    )


def test_source_scope_marks_main_subsite_and_column() -> None:
    assert web_tools._source_scope("https://www.zknu.edu.cn/") == ("main", "主站")
    assert web_tools._source_scope("https://jwc.zknu.edu.cn/2026/1201/a.htm") == (
        "subsite",
        "子站",
    )
    assert web_tools._source_scope("https://jwc.zknu.edu.cn/main.htm") == ("subsite", "子站")
    assert web_tools._source_scope("https://www.zknu.edu.cn/main.htm") == ("main", "主站")
    assert web_tools._source_scope("https://www.zknu.edu.cn/news/index.htm") == (
        "column",
        "栏目",
    )


def test_filter_bing_results_keeps_site_pages_without_topic_words() -> None:
    results = [
        {
            "title": "通知公告",
            "url": "https://www.zknu.edu.cn/index/tzgg.htm",
            "domain": "www.zknu.edu.cn",
            "snippet": "校内通知",
        },
        {
            "title": "2026年12月日历",
            "url": "https://www.huangli.com/wannianli",
            "domain": "www.huangli.com",
            "snippet": "农历阳历",
        },
    ]

    kept = web_tools._filter_bing_results(results, "site:zknu.edu.cn 2026年12月", "")

    assert [item["title"] for item in kept] == ["通知公告"]


def test_filter_bing_results_drops_offsite_and_unrelated() -> None:
    results = [
        {
            "title": "2026年12月日历",
            "url": "https://www.huangli.com/wannianli",
            "domain": "www.huangli.com",
            "snippet": "2026年12月农历阳历",
        },
        {
            "title": "周口师范学院 2026年12月通知",
            "url": "https://www.zknu.edu.cn/2026/1201/a.htm",
            "domain": "www.zknu.edu.cn",
            "snippet": "学校通知",
        },
    ]

    kept = web_tools._filter_bing_results(
        results, "site:zknu.edu.cn 2026年12月", "zknu.edu.cn"
    )

    assert [item["title"] for item in kept] == ["周口师范学院 2026年12月通知"]


def test_extract_html_drops_nav_script_and_footer() -> None:
    parsed = web_tools._extract_html(HTML_PAGE)

    assert parsed["title"] == "Demo Page"
    assert parsed["description"] == "A page for testing"
    assert "Hello" in parsed["text"] and "World web text." in parsed["text"]
    assert "Home | Docs" not in parsed["text"]
    assert "ignore me" not in parsed["text"]
    assert "Footer links" not in parsed["text"]


def test_web_fetch_reads_html_and_reports_truncation(monkeypatch) -> None:
    _allow_all_url(monkeypatch)
    long_page = HTML_PAGE.replace(
        "</main>",
        "<p>" + ("Long paragraph text for the truncation check. " * 20) + "</p></main>",
    )
    client = _mock_client(
        lambda request: httpx.Response(
            200,
            text=long_page,
            headers={"content-type": "text/html; charset=utf-8"},
        )
    )

    result = web_tools.web_fetch(
        SimpleNamespace(), "https://example.com/page", max_chars=300, _client=client
    )

    assert result["ok"] is True
    assert result["title"] == "Demo Page"
    assert result["format"] == "html"
    assert result["source_tier"] == 4
    assert result["canonical_url"] == "https://example.com/page"
    assert "World web text." in result["text"]
    assert result["truncated"] is True
    assert result["next_offset"] == 300


def test_web_fetch_rejects_local_address_before_request() -> None:
    client = _mock_client(lambda request: httpx.Response(200, text="should not run"))

    result = web_tools.web_fetch(SimpleNamespace(), "http://127.0.0.1/private", _client=client)

    assert result["ok"] is False
    assert "内网" in result["error"] or "本机" in result["error"]


def test_web_search_parses_bing_page(monkeypatch) -> None:
    _allow_all_url(monkeypatch)
    client = _mock_client(
        lambda request: httpx.Response(
            200,
            text=BING_PAGE,
            headers={"content-type": "text/html; charset=utf-8"},
        )
    )

    result = web_tools.web_search(
        SimpleNamespace(), "python httpx", count=2, _client=client
    )

    assert result["ok"] is True
    assert result["engine"] == "bing"
    assert result["total"] == 2
    assert result["results"][0]["ref"] == "W1"
    assert result["results"][0]["url"] == "https://example.com/docs/start"
    assert result["results"][0]["source_tier"] == 4
    assert result["results"][0]["source_label"] == "未知/待核"
    assert result["authoritative_count"] == 0
    assert "不可信外部资料" in result["notice"]


def test_web_search_uses_360_for_chinese_and_reads_direct_url(monkeypatch) -> None:
    _allow_all_url(monkeypatch)
    client = _mock_client(
        lambda request: httpx.Response(
            200,
            text=SO360_PAGE,
            headers={"content-type": "text/html; charset=utf-8"},
        )
    )

    result = web_tools.web_search(
        SimpleNamespace(), "周口师范学院 智慧能源", count=2, _client=client
    )

    assert result["ok"] is True
    assert result["engine"] == "360"
    assert result["total"] == 2
    assert result["results"][0]["url"] == (
        "https://www.zknu.edu.cn/2024/1016/c5851a149368/page.htm"
    )
    assert result["results"][0]["domain"] == "www.zknu.edu.cn"
    assert result["results"][0]["source_tier"] == 1
    assert result["source_mix"]["官方/一手"] == 2
    assert "揭牌" in result["results"][0]["title"]


def _pdf_bytes(text: str) -> bytes:
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer)
    pdf.drawString(72, 720, text)
    pdf.save()
    return buffer.getvalue()


def test_web_fetch_extracts_pdf_text(monkeypatch) -> None:
    _allow_all_url(monkeypatch)
    client = _mock_client(
        lambda request: httpx.Response(
            200,
            content=_pdf_bytes("Energy system report summary"),
            headers={"content-type": "application/pdf"},
        )
    )

    result = web_tools.web_fetch(SimpleNamespace(), "https://example.com/a.pdf", _client=client)

    assert result["ok"] is True
    assert result["format"] == "pdf"
    assert result["content_type"] == "application/pdf"
    assert result["pages"] >= 1
    assert "Energy system report summary" in result["text"]


def test_source_classification_marks_official_and_community() -> None:
    assert web_tools._classify_source("https://www.gov.cn/zhengce/2025")["tier"] == 1
    assert web_tools._classify_source("https://docs.python.org/3/library/asyncio")["kind"] == "官方文档"
    assert web_tools._classify_source("https://zhihu.com/question/1")["tier"] == 3


def test_bing_results_skip_sponsored_blocks() -> None:
    page = BING_PAGE.replace(
        '<li class="b_algo" data-id="1">',
        '<li class="b_algo b_ad" data-id="1">',
        1,
    )
    results = web_tools._parse_bing_results(page, limit=5)

    assert len(results) == 1
    assert results[0]["title"] == "Guide"


def test_extract_html_reads_publish_and_source_metadata() -> None:
    page = HTML_PAGE.replace(
        "</head>",
        '<meta name="author" content="Researcher">'
        '<meta property="article:published_time" content="2025-03-01">'
        '<meta property="og:site_name" content="Example Docs">'
        '<link rel="canonical" href="https://example.com/canonical">'
        '<html lang="zh-CN">'
        "</head>",
    )
    parsed = web_tools._extract_html(page)

    assert parsed["author"] == "Researcher"
    assert parsed["published_at"] == "2025-03-01"
    assert parsed["site_name"] == "Example Docs"
    assert parsed["canonical_url"] == "https://example.com/canonical"


def test_web_fetch_network_error_returns_structured_error(monkeypatch) -> None:
    _allow_all_url(monkeypatch)
    client = _mock_client(lambda request: httpx.Response(503, text="busy"))

    result = web_tools.web_fetch(SimpleNamespace(), "https://example.com/down", _client=client)

    assert result["ok"] is False
    assert result["status"] == 503


def test_bing_redirect_url_is_unwrapped_when_possible() -> None:
    import base64

    target = "https://example.com/real"
    encoded = "a1" + base64.urlsafe_b64encode(target.encode()).decode().rstrip("=")
    url = f"https://www.bing.com/ck/a?u={encoded}"

    assert web_tools._unwrap_bing_url(url) == target


def test_history_compact_keeps_search_cap_and_source_scope() -> None:
    results = [
        {
            "ref": f"W{index}",
            "title": f"标题 {index}",
            "url": f"https://example.com/{index}",
            "canonical_url": f"https://example.com/{index}",
            "domain": "example.com",
            "source_tier": 1,
            "source_label": "官方/一手",
            "source_scope": "subsite",
            "source_scope_label": "子站",
        }
        for index in range(12)
    ]
    compact = _compact_tool_output(
        "web.search", {"query": "测试", "engine": "bing", "total": 12, "results": results}
    )
    assert len(compact["results"]) == 10
    assert compact["results"][0]["canonical_url"] == "https://example.com/0"
    assert compact["results"][0]["source_scope_label"] == "子站"

    fetch = _compact_tool_output(
        "web.fetch",
        {
            "title": "页面",
            "canonical_url": "https://example.com/a",
            "source_scope": "column",
            "source_scope_label": "栏目",
            "text": "不该进历史的大段正文",
        },
    )
    assert fetch["source_scope_label"] == "栏目"
    assert "text" not in fetch


def test_history_compact_keeps_skill_identity_only() -> None:
    compact = _compact_tool_output(
        "skill.open",
        {
            "name": "meeting-minutes",
            "title": "会议纪要",
            "already_opened": False,
            "body": "很长的技能正文，不该进历史",
            "reason": "按需展开",
        },
    )
    assert compact == {
        "name": "meeting-minutes",
        "title": "会议纪要",
        "already_opened": False,
    }
