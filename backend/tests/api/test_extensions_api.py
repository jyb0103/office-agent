"""扩展点接口：工具启停（插件开关）与技能详情（点「查看详细」）。

工具停用会改运行时能力清单，所以每条用例都在 finally 里把工具恢复成启用，
免得污染同一进程里的其他用例。
"""

from __future__ import annotations

from tests.api.matrix import MATRIX_PREFIX


def test_tools_list_reports_enabled_flag(api_client):
    response = api_client.get(f"{MATRIX_PREFIX}/tools", timeout=30)
    assert response.status_code == 200, response.text
    tools = response.json()["tools"]
    assert tools
    assert all("enabled" in item for item in tools)
    assert all(item["enabled"] for item in tools), "默认应全部启用"


def test_tool_toggle_roundtrip(api_client):
    name = "todo.list"
    try:
        off = api_client.patch(f"{MATRIX_PREFIX}/tools/{name}", json={"enabled": False}, timeout=30)
        assert off.status_code == 200, off.text
        assert off.json()["enabled"] is False
        assert name in off.json()["disabled"]

        listed = {
            item["name"]: item["enabled"]
            for item in api_client.get(f"{MATRIX_PREFIX}/tools", timeout=30).json()["tools"]
        }
        # 停用的工具仍在列表里（界面要显示成灰色开关），只是标成停用
        assert listed[name] is False
    finally:
        on = api_client.patch(f"{MATRIX_PREFIX}/tools/{name}", json={"enabled": True}, timeout=30)
    assert on.status_code == 200, on.text
    assert on.json()["disabled"] == []

    listed = {
        item["name"]: item["enabled"]
        for item in api_client.get(f"{MATRIX_PREFIX}/tools", timeout=30).json()["tools"]
    }
    assert listed[name] is True


def test_unknown_tool_toggle_is_404(api_client):
    response = api_client.patch(
        f"{MATRIX_PREFIX}/tools/nope.tool", json={"enabled": False}, timeout=30
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_installed_skill_detail_returns_body(api_client, seed):
    skill_id = seed.ids["skill_id"]
    response = api_client.get(f"{MATRIX_PREFIX}/skills/{skill_id}/detail", timeout=30)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["name"] == skill_id
    assert body["installed"] is True
    assert body["content"]
    assert body["content_chars"] == len(body["content"])


def test_catalog_skill_detail_returns_body(api_client):
    response = api_client.get(f"{MATRIX_PREFIX}/skills/catalog/pdf/detail", timeout=30)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["slug"] == "pdf"
    assert body["content"]
    assert body["content_chars"] == len(body["content"])


def test_unknown_skill_detail_is_404(api_client):
    assert api_client.get(f"{MATRIX_PREFIX}/skills/nope/detail", timeout=30).status_code == 404
    assert (
        api_client.get(f"{MATRIX_PREFIX}/skills/catalog/nope/detail", timeout=30).status_code == 404
    )
