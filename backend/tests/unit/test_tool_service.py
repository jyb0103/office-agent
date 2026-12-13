"""工具（插件）启停单测：停用后不再出现在给模型的清单里，也解析不到。

插件页的开关写的是 `tools.disabled`，这里验证四件事：
1. 出厂默认是「只读与产物类开着、会删会执行会连外部的三件关着」；
2. 停用立刻生效（openai_tools / resolve / get / approval_tools 都看不到它）；
3. 列表里仍然看得到它（界面要显示成灰色开关，而不是让它凭空消失）；
4. 重启后由 `apply_persisted()` 恢复。
"""

from __future__ import annotations

from typing import Any

import pytest
from app.core.errors import AppError, ErrorCode
from app.services.tool_service import ToolService
from app.tools.spec import ToolRegistry, api_tool_name


class FakeRepo:
    def __init__(self) -> None:
        self.items: dict[str, Any] = {}

    def get(self, key: str) -> Any:
        return self.items.get(key)

    def upsert(self, item: Any) -> Any:
        self.items[item.key] = item
        return item


def make_registry() -> ToolRegistry:
    registry = ToolRegistry()

    @registry.register("demo.read", "读一下", "low")
    def _read(ctx: Any, path: str = "") -> dict[str, Any]:
        return {"ok": True}

    @registry.register("demo.write", "写一下", "high")
    def _write(ctx: Any, path: str = "") -> dict[str, Any]:
        return {"ok": True}

    return registry


def make_service(registry: ToolRegistry, repo: FakeRepo | None = None) -> ToolService:
    return ToolService(repo=repo or FakeRepo(), registry=registry)  # type: ignore[arg-type]


def enable_all(service: ToolService, registry: ToolRegistry) -> None:
    """把工具全部打开——多数用例要先建立一个已知基线。"""
    for name in registry.names():
        service.set_enabled(name, True)


def test_fresh_install_opens_safe_tools_only() -> None:
    registry = make_registry()
    service = make_service(registry)
    service.apply_persisted()  # 启动时就是这么进场的

    tools = service.list_tools()
    # 列表里全都在，只读的开着、高风险的关着
    assert [item["name"] for item in tools] == ["demo.read", "demo.write"]
    assert {item["name"]: item["enabled"] for item in tools} == {
        "demo.read": True,
        "demo.write": False,
    }
    # 模型侧只能拿到只读的那件
    assert [item["function"]["name"] for item in registry.openai_tools()] == ["demo_read"]
    assert registry.disabled_names() == ["demo.write"]


def test_shipped_defaults_keep_dangerous_tools_off() -> None:
    """真注册表的出厂默认：能删、能执行代码、能连 MCP 的三件必须关。"""
    from app.tools.registry import REGISTRY

    before = set(REGISTRY.disabled_names())
    try:
        ToolService(repo=FakeRepo(), registry=REGISTRY).apply_persisted()  # type: ignore[arg-type]
        disabled = set(REGISTRY.disabled_names())

        assert {"file.delete", "code.run_python", "mcp.call"} <= disabled
        # 问天气、生成文档这类日常能力不能默认关
        assert {"web.search", "web.fetch", "file.read", "doc.generate_report"} & disabled == set()
        # 出图剪片是 high，但只往产物目录写新文件，默认该放行
        assert "media.render_video" not in disabled
    finally:
        # `REGISTRY` 是进程级单例，session 级的集成测试已经按全开起好了，
        # 这里改完必须还原，否则后续走 HTTP 的用例会少三件工具。
        REGISTRY.set_disabled(before)


def test_disabling_hides_tool_from_model_and_dispatch() -> None:
    registry = make_registry()
    service = make_service(registry)
    enable_all(service, registry)

    result = service.set_enabled("demo.write", False)

    assert result["enabled"] is False
    assert result["disabled"] == ["demo.write"]
    # 给模型的清单里没有了
    assert [item["function"]["name"] for item in registry.openai_tools()] == ["demo_read"]
    # 两种写法都解析不到：模型就算硬报这个名字，也不会被执行
    assert registry.get("demo.write") is None
    assert registry.resolve("demo.write") is None
    assert registry.resolve(api_tool_name("demo.write")) is None
    assert api_tool_name("demo.write") not in registry.api_name_map()
    # 高风险工具的审批清单里也不该再有它
    assert registry.approval_tools({"demo.write"}) == []
    # 但列表里仍然看得到，标成停用
    listed = {item["name"]: item["enabled"] for item in service.list_tools()}
    assert listed == {"demo.read": True, "demo.write": False}
    # 另一件工具不受影响
    assert registry.resolve("demo.read") is not None


def test_enable_again_restores_tool() -> None:
    registry = make_registry()
    service = make_service(registry)
    enable_all(service, registry)

    service.set_enabled("demo.read", False)
    service.set_enabled("demo.read", True)

    assert registry.disabled_names() == []
    assert len(registry.openai_tools()) == 2
    assert registry.resolve("demo.read") is not None


def test_disabled_state_survives_restart() -> None:
    repo = FakeRepo()
    registry = make_registry()
    service = make_service(registry, repo)
    service.apply_persisted()  # 首次启动先落迁移标记，避免重启时又被翻成全关
    enable_all(service, registry)
    service.set_enabled("demo.write", False)

    # 「重启」：新注册表 + 新服务，但读的是同一份设置
    fresh_registry = make_registry()
    fresh_service = make_service(fresh_registry, repo)
    fresh_service.apply_persisted()

    assert fresh_registry.disabled_names() == ["demo.write"]
    assert [item["function"]["name"] for item in fresh_registry.openai_tools()] == ["demo_read"]


def test_legacy_all_off_setting_is_rewritten_to_new_default() -> None:
    """老库升级：之前的「全部未启用」会被第二次迁移改写成「只关高风险那几件」。"""
    repo = FakeRepo()
    registry = make_registry()
    enable_all(make_service(registry, repo), registry)
    repo.items["tools.disabled"].value = ["demo.read", "demo.write"]  # 上一版的出厂默认

    fresh_registry = make_registry()
    fresh_service = make_service(fresh_registry, repo)
    fresh_service.apply_persisted()

    assert fresh_registry.disabled_names() == ["demo.write"]
    assert [item["function"]["name"] for item in fresh_registry.openai_tools()] == ["demo_read"]
    assert repo.items["tools.default_open_migrated"] is not None

    # 迁移只跑一次：用户之后自己关掉的，重启不会被重新打开
    fresh_service.set_enabled("demo.read", False)
    again = make_registry()
    make_service(again, repo).apply_persisted()
    assert again.disabled_names() == ["demo.read", "demo.write"]
    assert again.openai_tools() == []


def test_unknown_tool_is_not_found() -> None:
    service = make_service(make_registry())
    with pytest.raises(AppError) as exc:
        service.set_enabled("demo.nope", False)
    assert exc.value.code == ErrorCode.NOT_FOUND


def test_resolve_can_tell_disabled_from_unknown() -> None:
    """「被用户停用」和「名字写错」必须能分开。

    执行层一律拿不到停用的工具；诊断层要能认出它是谁，好在回给模型的话里写
    「去插件页打开」而不是「未注册」——后者会让模型换个下划线写法再试一遍。
    """
    registry = make_registry()
    make_service(registry).apply_persisted()

    assert registry.resolve("demo_write") is None
    resolved = registry.resolve("demo_write", include_disabled=True)
    assert resolved is not None and resolved.name == "demo.write"
    assert registry.resolve("demo.read", include_disabled=True) is not None
    assert registry.resolve("demo_nope", include_disabled=True) is None


def test_set_disabled_ignores_unknown_names() -> None:
    registry = make_registry()
    registry.set_disabled({"demo.write", "demo.ghost"})
    # 脏数据不进集合：以后同名工具注册出来不会一上来就是关着的
    assert registry.disabled_names() == ["demo.write"]
