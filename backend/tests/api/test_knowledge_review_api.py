"""准入审查接口契约：POST /knowledge/review。

这条接口是**只判定不写盘**的：它跟灌入脚本共用 app/services/knowledge_review.py，
所以「接口说合格」和「脚本说合格」永远是同一个结论。页面上的准入标记靠它，
写坏了页面就会给读者一个假的「已过审」。
"""

from __future__ import annotations

import httpx

PREFIX = "/api/v1/knowledge"

# 样本正文。门禁要求「全篇不少于 600 字」，所以这里的段落必须写够长——
# 否则测的就不是「接口给不给结论」，而是「门禁拦不拦人」。
_BODY = (
    "先把页面、样式、段落和行距定成一套基线，再往里面填内容。"
    "这一步看起来慢，但决定了后面返工量的大小，值得先花十分钟："
    "页面一改，页眉页脚、装订线、图表编号都会跟着动，"
    "先把基准定死，后面写正文的人只需要管内容本身，不必每次都回头确认格式。"
    "具体的纸张、页边距和装订侧留白，以单位或学校模板为准，"
    "不要在写完几十页之后才想起来改页面，那时候每一页都要重新排。"
    "页面定好之后把标题、正文、引用、表格文字分别定义成样式，"
    "样式是格式的母版，改一次字号或行距全篇同类段落一起变，"
    "不需要逐段刷格式，也省得下一次交接时别人问「这段为什么不一样」。"
)


def _pack(
    pack_id: str,
    title: str,
    *,
    summary: str = "这是一条用于接口契约测试的摘要，长度足够长，用来通过摘要下限的检查。",
    sections: list[dict[str, object]] | None = None,
    sources: list[dict[str, object]] | None = None,
    resources: list[dict[str, object]] | None = None,
    tags: list[str] | None = None,
) -> dict[str, object]:
    return {
        "id": pack_id,
        "title": title,
        "category": "Word 排版",
        "summary": summary,
        "audience": "测试",
        "updatedAt": "2026-12-06",
        "readMinutes": 5,
        "tags": tags if tags is not None else ["页面设置", "样式", "行距"],
        "sections": sections
        if sections is not None
        else [
            {"id": "a", "heading": "一、先定页面", "body": [_BODY], "bullets": ["A4 纵向"]},
            {"id": "b", "heading": "二、再定样式", "body": [_BODY], "bullets": ["标题一个样式"]},
            {"id": "c", "heading": "三、最后填内容", "body": [_BODY], "bullets": ["不要手动加粗"]},
        ],
        "sources": sources
        if sources is not None
        else [
            {
                "title": "全国标准信息公共服务平台",
                "publisher": "国家市场监督管理总局",
                "url": "https://std.samr.gov.cn/",
                "origin": "cn",
            }
        ],
        "resources": resources
        if resources is not None
        else [{"name": "检查清单", "filename": "检查清单.md", "description": "逐项核对", "content": "# 检查清单"}],
    }


def test_review_returns_batch_verdict(api_client: httpx.Client) -> None:
    response = api_client.post(
        f"{PREFIX}/review",
        json={"packs": [_pack("KB-A", "接口契约测试用的知识包")]},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 1
    assert body["passed"] == 1
    assert body["failed"] == 0
    item = body["items"][0]
    assert item["pack_id"] == "KB-A"
    assert item["subject"] == "接口契约测试用的知识包"
    assert item["verdict"] == "pass"
    assert item["passed"] is True
    assert item["issues"] == []


def test_review_reports_issues_without_writing(api_client: httpx.Client) -> None:
    """不达标要给出具体意见，而不是只丢一个 false。"""
    broken = _pack(
        "KB-B",
        "缺少章节的知识包",
        sections=[{"id": "a", "heading": "唯一一章", "body": ["太短了。"]}],
        sources=[],
        resources=[],
        tags=[],
    )
    response = api_client.post(f"{PREFIX}/review", json={"packs": [broken]})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["failed"] == 1
    item = body["items"][0]
    assert item["verdict"] == "fail"
    assert item["passed"] is False
    codes = {issue["code"] for issue in item["issues"]}
    assert "too_few_sections" in codes
    assert "no_source" in codes
    assert "no_resource" in codes
    assert all(issue["message"] for issue in item["issues"])


def test_review_detects_duplicate_inside_batch(api_client: httpx.Client) -> None:
    """一批里自相抄也要拦住：最容易发生的不是单条不合格，而是这批内部重复。"""
    first = _pack("KB-C", "同一件事的两个写法")
    second = _pack("KB-D", "同一件事的另一个标题")
    response = api_client.post(f"{PREFIX}/review", json={"packs": [first, second]})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["failed"] == 1
    failed_ids = {item["pack_id"] for item in body["items"] if item["verdict"] == "fail"}
    assert failed_ids == {"KB-D"}


def test_review_accepts_empty_batch(api_client: httpx.Client) -> None:
    response = api_client.post(f"{PREFIX}/review", json={"packs": []})
    assert response.status_code == 200, response.text
    assert response.json() == {
        "total": 0,
        "passed": 0,
        "warned": 0,
        "failed": 0,
        "items": [],
    }
