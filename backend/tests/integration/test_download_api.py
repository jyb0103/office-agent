"""桌面端安装包的公开下载口。

展示页在登录之前就要能下载 Windows 客户端，所以这几个接口在免鉴权白名单里。
这里守住几件事：没包时说清楚而不是 500、有包时字节完全一致、绝不接受前端传路径、
「保存到下载文件夹」只写固定文件名并且重复保存不重复复制。
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import httpx
import pytest
from app.api.transport_security import PUBLIC_AUTH_PATHS
from app.api.v1 import desktop as desktop_api
from app.api.v1 import download as download_api


@pytest.fixture()
def fake_package(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """一个假的 exe：内容可预测，便于断言 sha256 与字节数。"""
    package = tmp_path / "Office Agent.exe"
    package.write_bytes(b"MZ" + b"\x00" * 4096)
    monkeypatch.setenv(desktop_api.PACKAGE_ENV, str(package))
    return package


@pytest.fixture()
def save_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """假的系统「下载」文件夹：不碰真实用户目录。"""
    folder = tmp_path / "Downloads"
    monkeypatch.setenv(desktop_api.DOWNLOAD_DIR_ENV, str(folder))
    return folder


@pytest.fixture()
def no_package(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """把「从哪找包」换成空目录：模拟还没构建安装包的机器。"""
    monkeypatch.setenv(desktop_api.PACKAGE_ENV, str(tmp_path / "不存在.exe"))
    monkeypatch.setattr(download_api, "local_package", lambda: None)


def test_下载口对未登录的人也是公开的() -> None:
    assert "/api/v1/download/desktop" in PUBLIC_AUTH_PATHS
    assert "/api/v1/download/desktop/info" in PUBLIC_AUTH_PATHS
    assert "/api/v1/download/desktop/save" in PUBLIC_AUTH_PATHS


def test_没有安装包时说明原因而不是报错(client: httpx.Client, no_package: None) -> None:
    body = client.get("/api/v1/download/desktop/info").json()

    assert body["available"] is False
    assert body["size"] == 0
    assert body["reason"]
    # 地址照给：等包构建好，前端不用改代码
    assert body["url"] == "/api/v1/download/desktop"


def test_没有安装包时下载给404(client: httpx.Client, no_package: None) -> None:
    response = client.get("/api/v1/download/desktop")

    assert response.status_code == 404
    # 404 走统一错误体：error.message 是给人看的那句话
    assert "安装包" in response.json()["error"]["message"]


def test_有安装包时info给出大小版本与校验和(
    client: httpx.Client, fake_package: Path
) -> None:
    body = client.get("/api/v1/download/desktop/info").json()

    assert body["available"] is True
    assert body["filename"] == "Office Agent.exe"
    assert body["size"] == fake_package.stat().st_size
    assert body["version"]
    assert body["sha256"] == hashlib.sha256(fake_package.read_bytes()).hexdigest()
    assert body["reason"] is None


def test_下载到的字节与磁盘上的完全一致(client: httpx.Client, fake_package: Path) -> None:
    response = client.get("/api/v1/download/desktop")

    assert response.status_code == 200, response.text
    assert response.content == fake_package.read_bytes()
    # 浏览器据此落盘成「Office Agent.exe」，而不是在标签页里打开
    assert "attachment" in response.headers["content-disposition"]
    assert response.headers["cache-control"] == "no-store"


def test_支持Range续传(client: httpx.Client, fake_package: Path) -> None:
    response = client.get("/api/v1/download/desktop", headers={"Range": "bytes=0-1"})

    assert response.status_code == 206
    assert response.content == b"MZ"


def test_不接受前端传路径(client: httpx.Client, tmp_path: Path) -> None:
    """`?path=` 之类一律无视：这个口只交付服务端自己认的那个文件，或者干脆 404。"""
    secret = tmp_path / "secret.txt"
    secret.write_text("不该被读到的内容", encoding="utf-8")

    response = client.get("/api/v1/download/desktop", params={"path": str(secret)})

    assert response.status_code in (200, 404)
    assert "不该被读到的内容".encode() not in response.content


def test_保存到下载文件夹会把安装包原样复制过去(
    client: httpx.Client, fake_package: Path, save_dir: Path
) -> None:
    response = client.post("/api/v1/download/desktop/save")

    assert response.status_code == 200, response.text
    body = response.json()
    target = save_dir / "Office Agent.exe"
    assert body["saved"] is True
    assert body["reused"] is False
    assert body["filename"] == "Office Agent.exe"
    assert body["size"] == fake_package.stat().st_size
    assert Path(body["path"]) == target
    assert Path(body["folder"]) == save_dir
    assert target.read_bytes() == fake_package.read_bytes()


def test_重复保存直接复用已有文件(
    client: httpx.Client, fake_package: Path, save_dir: Path
) -> None:
    first = client.post("/api/v1/download/desktop/save").json()
    second = client.post("/api/v1/download/desktop/save").json()

    assert first["reused"] is False
    assert second["reused"] is True
    assert Path(second["path"]) == save_dir / "Office Agent.exe"


def test_保存覆盖同名但不一致的旧文件(
    client: httpx.Client, fake_package: Path, save_dir: Path
) -> None:
    save_dir.mkdir(parents=True, exist_ok=True)
    stale = save_dir / "Office Agent.exe"
    stale.write_bytes(b"X" * fake_package.stat().st_size)

    body = client.post("/api/v1/download/desktop/save").json()

    assert body["reused"] is False
    assert stale.read_bytes() == fake_package.read_bytes()
    # 原子替换用的临时文件不留在下载文件夹里
    assert list(save_dir.glob("*.part")) == []


def test_没有安装包时保存给404(client: httpx.Client, no_package: None, save_dir: Path) -> None:
    response = client.post("/api/v1/download/desktop/save")

    assert response.status_code == 404
    assert "安装包" in response.json()["error"]["message"]
    assert not (save_dir / "Office Agent.exe").exists()


def test_保存接口不接受前端传目录(client: httpx.Client, fake_package: Path, save_dir: Path) -> None:
    """即使带上 dir / path 参数，也只写进服务端认的下载文件夹。"""
    response = client.post("/api/v1/download/desktop/save", params={"dir": str(save_dir / "别处")})

    assert response.status_code == 200
    assert Path(response.json()["path"]) == save_dir / "Office Agent.exe"
    assert not (save_dir / "别处").exists()