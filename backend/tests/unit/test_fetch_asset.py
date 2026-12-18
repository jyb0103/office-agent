"""`media.fetch_asset` 的门禁与落盘行为。

这些用例守的是三件事，缺一件就会变成线上事故：

- **不下载内网**：这是个替用户发 HTTP 请求的工具，SSRF 防护必须先于一切；
- **不下载网页**：模型很容易把搜索结果页的 URL 直接丢进来，HTML 必须被拒；
- **不留下半成品**：超限或中断时，产物目录里不能剩一个 0 字节的假素材。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from app.tools.builtin import asset as asset_tool


class _FakeResponse:
    def __init__(self, *, status_code: int = 200, url: str, headers: dict[str, str], body: bytes):
        self.status_code = status_code
        self.url = _FakeUrl(url)
        self.headers = headers
        self._body = body

    def iter_bytes(self):
        yield self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc: Any) -> bool:
        return False


class _FakeUrl:
    def __init__(self, url: str):
        self._url = url
        from urllib.parse import urlparse

        parsed = urlparse(url)
        self.host = parsed.hostname or ""
        self.path = parsed.path

    def __str__(self) -> str:
        return self._url


class _FakeClient:
    """只实现工具用到的那几个方法：stream / __enter__ / __exit__。"""

    def __init__(self, responses: dict[str, _FakeResponse]):
        self._responses = responses

    def __enter__(self):
        return self

    def __exit__(self, *exc: Any) -> bool:
        return False

    def stream(self, method: str, url: str):
        response = self._responses.get(url)
        if response is None:
            raise AssertionError(f"不该请求这个链接：{url}")
        return response


class _FakeArtifacts:
    def __init__(self) -> None:
        self.added: list[Any] = []

    def add(self, artifact: Any) -> None:
        self.added.append(artifact)


class _FakeStorage:
    def __init__(self, root: Path):
        self.root = root

    def new_artifact_path(self, filename: str) -> Path:
        return self.root / filename


class _FakeCtx:
    def __init__(self, root: Path):
        self.thread_id = "th_test"
        self.run_id = "r_test"
        self.artifacts = _FakeArtifacts()
        self.storage = _FakeStorage(root)
        self.artifact_ids: list[str] = []
        self.asset_fetch_failures = 0

    def register_artifact(self, artifact: Any) -> Any:
        self.artifact_ids.append(artifact.id)
        return artifact


def test_rejects_non_http_scheme(tmp_path: Path) -> None:
    ctx = _FakeCtx(tmp_path)
    result = asset_tool.fetch_asset(ctx, urls=["file:///etc/passwd"])
    assert result["ok"] is False
    assert result["failed"][0]["error"].startswith("只支持 http")


def test_rejects_private_host(tmp_path: Path) -> None:
    ctx = _FakeCtx(tmp_path)
    result = asset_tool.fetch_asset(ctx, urls=["http://127.0.0.1:8080/a.png"])
    assert result["ok"] is False
    assert "内网" in result["failed"][0]["error"]


def test_rejects_html_page(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    url = "https://example.com/article"
    monkeypatch.setattr(
        asset_tool.httpx,
        "Client",
        lambda **kwargs: _FakeClient(
            {
                url: _FakeResponse(
                    url=url,
                    headers={"content-type": "text/html; charset=utf-8"},
                    body=b"<html></html>",
                )
            }
        ),
    )
    ctx = _FakeCtx(tmp_path)
    result = asset_tool.fetch_asset(ctx, urls=[url])
    assert result["ok"] is False
    assert "不是图片" in result["failed"][0]["error"]
    assert not list(tmp_path.iterdir())


def test_downloads_image_and_registers_artifact(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    url = "https://example.com/pics/胡辣汤.jpg"
    monkeypatch.setattr(
        asset_tool.httpx,
        "Client",
        lambda **kwargs: _FakeClient(
            {
                url: _FakeResponse(
                    url=url,
                    headers={"content-type": "image/jpeg"},
                    body=b"\xff\xd8\xff\xe0fake-jpeg",
                )
            }
        ),
    )
    ctx = _FakeCtx(tmp_path)
    result = asset_tool.fetch_asset(ctx, urls=[url])
    assert result["ok"] is True
    item = result["assets"][0]
    assert item["kind"] == "image"
    assert item["source_url"] == url
    assert item["name"].endswith(".jpg")
    assert item["bytes"] > 0
    # 素材必须真的登记成产物，否则 media.create_video 的 assets 解析不到它
    assert ctx.artifacts.added and ctx.artifact_ids == [item["artifact_id"]]
    assert (tmp_path / item["name"]).is_file()


def test_oversize_file_leaves_nothing_behind(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    url = "https://example.com/huge.png"
    monkeypatch.setattr(asset_tool, "MAX_IMAGE_BYTES", 8)
    monkeypatch.setattr(
        asset_tool.httpx,
        "Client",
        lambda **kwargs: _FakeClient(
            {url: _FakeResponse(url=url, headers={"content-type": "image/png"}, body=b"x" * 64)}
        ),
    )
    ctx = _FakeCtx(tmp_path)
    result = asset_tool.fetch_asset(ctx, urls=[url])
    assert result["ok"] is False
    assert "超过上限" in result["failed"][0]["error"]
    assert not list(tmp_path.iterdir())


def test_url_cap() -> None:
    ctx = _FakeCtx(Path("."))
    result = asset_tool.fetch_asset(ctx, urls=[f"https://example.com/{i}.png" for i in range(9)])
    assert result["ok"] is False
    assert "最多" in result["error"]


def test_pick_ext_prefers_url_then_mime() -> None:
    assert asset_tool._pick_ext("https://a.com/x.JPG", "text/html") == ".jpg"
    assert asset_tool._pick_ext("https://a.com/download", "image/webp") == ".webp"
    assert asset_tool._pick_ext("https://a.com/page", "text/html") == ""


def test_rejects_placeholder_host(tmp_path: Path) -> None:
    """随机图服务能下载成功，但内容跟主题没关系，一律不收。"""
    ctx = _FakeCtx(tmp_path)
    result = asset_tool.fetch_asset(ctx, urls=["https://picsum.photos/900"])
    assert result["ok"] is False
    assert "随机图" in result["failed"][0]["error"]
    assert not list(tmp_path.iterdir())


def test_rejects_placeholder_filename(tmp_path: Path) -> None:
    """维基的 Example.jpg 是示例图，不是主题素材。"""
    ctx = _FakeCtx(tmp_path)
    result = asset_tool.fetch_asset(
        ctx, urls=["https://upload.wikimedia.org/wikipedia/commons/a/a9/Example.jpg"]
    )
    assert result["ok"] is False
    assert "示例图" in result["failed"][0]["error"]


def test_stops_after_repeated_total_failures(tmp_path: Path) -> None:
    """连续三次一个都没取到就喊停：再试也是白烧 token。"""
    ctx = _FakeCtx(tmp_path)
    ctx.asset_fetch_failures = asset_tool.MAX_FAILED_CALLS
    result = asset_tool.fetch_asset(ctx, urls=["https://example.com/a.jpg"])
    assert result["ok"] is False
    assert "别再试了" in result["error"]
    assert result["failed"] == []


def test_falls_back_to_weserv_proxy_when_direct_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """直链被目标站点拒绝时，自动走唯一实测能通的 weserv 代理再取一次。"""
    url = "https://am.zdmimg.com/202501/pic.jpg?x-oss-process=1"
    proxy = asset_tool._proxy_url(url)
    assert proxy.startswith("https://images.weserv.nl/?url=")
    monkeypatch.setattr(
        asset_tool.httpx,
        "Client",
        lambda **kwargs: _FakeClient(
            {
                url: _FakeResponse(status_code=403, url=url, headers={}, body=b""),
                proxy: _FakeResponse(
                    url=proxy,
                    headers={"content-type": "image/jpeg"},
                    body=b"\xff\xd8\xff\xe0fake-jpeg",
                ),
            }
        ),
    )
    ctx = _FakeCtx(tmp_path)
    result = asset_tool.fetch_asset(ctx, urls=[url])
    assert result["ok"] is True
    item = result["assets"][0]
    assert item["fetched_via"] == "weserv"
    # 来源仍记原链接，文件名也保留原链接里的文件名
    assert item["source_url"] == url
    assert item["name"] == "pic.jpg"
    stored = ctx.artifacts.added[0]
    assert stored.extra["fetched_via"] == "weserv"
    assert stored.extra["source_url"] == url
    assert stored.extra["proxy_url"] == proxy


def test_failure_counter_increments_then_resets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """整次调用零成功要计数；取到素材就清零。"""
    ctx = _FakeCtx(tmp_path)
    result = asset_tool.fetch_asset(ctx, urls=["file:///etc/passwd"])
    assert result["ok"] is False
    assert ctx.asset_fetch_failures == 1
    assert "第 1 次" in result["hint"]

    url = "https://example.com/pics/胡辣汤.jpg"
    monkeypatch.setattr(
        asset_tool.httpx,
        "Client",
        lambda **kwargs: _FakeClient(
            {
                url: _FakeResponse(
                    url=url,
                    headers={"content-type": "image/jpeg"},
                    body=b"\xff\xd8\xff\xe0fake-jpeg",
                )
            }
        ),
    )
    ok = asset_tool.fetch_asset(ctx, urls=[url])
    assert ok["ok"] is True
    assert ctx.asset_fetch_failures == 0
