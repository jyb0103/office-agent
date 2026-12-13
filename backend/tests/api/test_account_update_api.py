"""账号资料与检查更新接口：改名要落库、退出不改状态、更新只看构建号。"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

PREFIX = "/api/v1"


def test_profile_defaults_are_local_workspace(api_client: TestClient) -> None:
    body = api_client.get(f"{PREFIX}/account/me").json()
    assert body["display_name"]
    assert body["initial"] == body["display_name"][:1]
    assert body["auth_mode"] == "local"
    assert body["signed_in"] is True
    assert body["version"].startswith("V")
    assert body["name_max_chars"] >= 1


def test_rename_persists_and_normalizes(api_client: TestClient) -> None:
    renamed = api_client.patch(
        f"{PREFIX}/account/profile",
        json={"display_name": "  敬  一博\n同学  "},
    )
    assert renamed.status_code == 200, renamed.text
    # 换行与连续空格压成单个空格，首尾去掉
    assert renamed.json()["display_name"] == "敬 一博 同学"

    again = api_client.get(f"{PREFIX}/account/me").json()
    assert again["display_name"] == "敬 一博 同学"
    assert again["initial"] == "敬"


def test_rename_rejects_blank_and_too_long(api_client: TestClient) -> None:
    blank = api_client.patch(f"{PREFIX}/account/profile", json={"display_name": "   "})
    assert blank.status_code == 400, blank.text
    assert "不能为空" in blank.text

    too_long = api_client.patch(f"{PREFIX}/account/profile", json={"display_name": "名" * 25})
    assert too_long.status_code == 400, too_long.text
    assert "最多" in too_long.text


def test_logout_is_safe_noop_in_local_mode(api_client: TestClient) -> None:
    body = api_client.post(f"{PREFIX}/account/logout").json()
    assert body["ok"] is True
    assert body["auth_mode"] == "local"
    # 没有登录页：不制造「已退出」的假状态，否则用户会被卡在界面里
    assert body["signed_in"] is True
    assert body["next"] == ""
    assert body["message"]


def _fake_dist(tmp_path: Path, build: str) -> Path:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text(
        f'<script type="module" crossorigin src="/assets/index-{build}.js"></script>',
        encoding="utf-8",
    )
    return dist


def test_update_check_reports_new_build(
    api_client: TestClient, tmp_path: Path, monkeypatch: object
) -> None:
    settings = api_client.app.state.container.settings
    dist = _fake_dist(tmp_path, "AAAA1111bbbb")
    monkeypatch.setattr(settings, "frontend_dist", str(dist))

    stale = api_client.get(f"{PREFIX}/update/check", params={"current_build": "ZZZZ9999"})
    assert stale.status_code == 200, stale.text
    payload = stale.json()
    assert payload["has_update"] is True
    assert payload["latest_build"] == "AAAA1111"
    assert payload["current_build"] == "ZZZZ9999"
    assert payload["reload_hint"]

    fresh = api_client.get(f"{PREFIX}/update/check", params={"current_build": "AAAA1111bbbb"})
    assert fresh.json()["has_update"] is False


def test_update_check_without_current_build_never_claims_update(
    api_client: TestClient, tmp_path: Path, monkeypatch: object
) -> None:
    settings = api_client.app.state.container.settings
    dist = _fake_dist(tmp_path, "CCCC2222")
    monkeypatch.setattr(settings, "frontend_dist", str(dist))

    # 开发态（vite）拿不到 index-*.js：宁可说「已是最新」，也不要每次改代码都提示更新
    payload = api_client.get(f"{PREFIX}/update/check").json()
    assert payload["has_update"] is False
    assert payload["latest_build"] == "CCCC2222"
