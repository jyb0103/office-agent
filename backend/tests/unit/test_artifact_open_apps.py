"""本机打开程序探测与白名单启动逻辑测试。"""

from __future__ import annotations

from pathlib import Path

from app.services import artifact_open_apps as mod


def test_app_kind_maps_common_extensions():
    assert mod.app_kind("周报.docx") == "doc"
    assert mod.app_kind("汇总.xlsx") == "sheet"
    assert mod.app_kind("汇报.pptx") == "ppt"
    assert mod.app_kind("paper.PDF") == "pdf"
    assert mod.app_kind("照片.png") == "image"
    assert mod.app_kind("演示.mp4") == "video"
    assert mod.app_kind("录音.m4a") == "audio"
    assert mod.app_kind("笔记.md") == "text"
    assert mod.app_kind("页面.html") == "html"
    assert mod.app_kind("归档.zip") == "other"


def test_discover_open_apps_filters_unavailable_and_orders(monkeypatch, tmp_path):
    good = tmp_path / "wps.exe"
    good.write_text("stub", encoding="utf-8")
    specs = {
        "office_word": mod._AppSpec("office_word", "Word", ("doc",), "办公套件", lambda: None),
        "wps_writer": mod._AppSpec("wps_writer", "WPS 文字", ("doc",), "办公套件", lambda: good),
        "vlc": mod._AppSpec("vlc", "VLC", ("video",), "播放器", lambda: good),
    }
    monkeypatch.setattr(mod, "_SPECS", specs)

    assert [app["id"] for app in mod.discover_open_apps("周报.docx")] == [
        "system",
        "wps_writer",
        "choose",
    ]
    assert [app["id"] for app in mod.discover_open_apps("归档.zip")] == ["system", "choose"]


def test_launch_system_uses_default_opener(tmp_path):
    path = tmp_path / "a.docx"
    path.write_text("x", encoding="utf-8")
    calls: list[Path] = []

    def opener(target: Path):
        calls.append(target)
        return True, None

    opened, error, app_id, app_name = mod.launch_with_app(path, None, opener)
    assert (opened, error, app_id, app_name) == (True, None, "system", "系统默认程序")
    assert calls == [path]


def test_launch_rejects_unknown_or_mismatched_app(monkeypatch, tmp_path):
    path = tmp_path / "a.txt"
    path.write_text("x", encoding="utf-8")
    spawned: list[list[str]] = []
    monkeypatch.setattr(mod, "_spawn", lambda command: spawned.append(command))

    assert mod.launch_with_app(path, "not-exists", lambda _: (True, None))[0] is False
    assert mod.launch_with_app(path, "office_word", lambda _: (True, None))[0] is False
    assert spawned == []


def test_launch_whitelisted_app_uses_executable_and_file_arguments(monkeypatch, tmp_path):
    exe = tmp_path / "WINWORD.EXE"
    exe.write_text("stub", encoding="utf-8")
    path = tmp_path / "a.docx"
    path.write_text("x", encoding="utf-8")
    spec = mod._AppSpec("office_word", "Microsoft Word", ("doc",), "办公套件", lambda: exe)
    monkeypatch.setitem(mod._SPECS, "office_word", spec)
    spawned: list[list[str]] = []
    monkeypatch.setattr(mod, "_spawn", lambda command: spawned.append(command))

    opened, error, app_id, app_name = mod.launch_with_app(path, "office_word", lambda _: (True, None))
    assert (opened, error, app_id, app_name) == (True, None, "office_word", "Microsoft Word")
    assert spawned == [[str(exe), str(path)]]


def test_launch_choose_uses_windows_openwith(monkeypatch, tmp_path):
    exe = tmp_path / "Windows" / "System32" / "OpenWith.exe"
    exe.parent.mkdir(parents=True)
    exe.write_text("stub", encoding="utf-8")
    path = tmp_path / "a.txt"
    path.write_text("x", encoding="utf-8")
    monkeypatch.setenv("WINDIR", str(tmp_path / "Windows"))
    monkeypatch.setattr(mod.platform, "system", lambda: "Windows")
    spawned: list[list[str]] = []
    monkeypatch.setattr(mod, "_spawn", lambda command: spawned.append(command))

    opened, error, app_id, app_name = mod.launch_with_app(path, "choose", lambda _: (True, None))
    assert (opened, error, app_id, app_name) == (True, None, "choose", "选择其他程序")
    assert spawned == [[str(exe), str(path)]]