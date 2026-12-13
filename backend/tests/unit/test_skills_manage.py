"""技能管理（导入 / 删除 / 启停）单测：全部落在临时目录，不碰仓库里的真实技能。"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from app.core.errors import AppError, ErrorCode
from app.services.skill_service import SkillService


class FakeRepo:
    def __init__(self) -> None:
        self.items: dict[str, object] = {}

    def get(self, key: str) -> object | None:
        return self.items.get(key)

    def upsert(self, item: object) -> object:
        self.items[item.key] = item
        return item


def make_service(root: Path) -> SkillService:
    service = SkillService(repo=FakeRepo(), settings=SimpleNamespace())  # type: ignore[arg-type]
    service.runtime = SimpleNamespace(skills={}, prompt="基础提示词")
    service._base_prompt = "基础提示词"
    service.skills_dir = root
    # 技能库也指到临时目录：别让单测读到仓库里真实的 app/skills_catalog
    service.catalog_dir = root / "_catalog"
    return service


SKILL_MD = """---
name: 周报助手
description: 按周报骨架整理材料
triggers: [周报, 周总结]
---

# 周报助手
按摘要/进展/数据/风险/计划组织内容。
"""


def test_import_creates_folder_and_holds_prompt(tmp_path: Path) -> None:
    service = make_service(tmp_path)
    result = service.import_skill("SKILL.md", SKILL_MD.encode("utf-8"))

    assert result["name"] == "周报助手"
    folder = tmp_path / str(result["slug"])
    assert (folder / "SKILL.md").is_file()
    names = [item["name"] for item in service.list_skills()]
    assert names == ["周报助手"]
    # 导入只在目录里落文件，默认未启用：不进「可用技能」地图，只在「已停用」留一行名字
    assert "周报助手｜" not in service.runtime.prompt
    assert "- 周报助手（" in service.runtime.prompt
    service.set_enabled("周报助手", True)
    # 点开之后索引立刻进提示词（不用重启）；正文不整篇塞进去，等 skill.open 按需展开
    assert "周报助手｜" in service.runtime.prompt
    assert "按周报骨架整理材料" in service.runtime.prompt
    assert "按摘要/进展/数据/风险/计划" not in service.runtime.prompt


def test_import_duplicate_conflicts(tmp_path: Path) -> None:
    service = make_service(tmp_path)
    service.import_skill("SKILL.md", SKILL_MD.encode("utf-8"))
    with pytest.raises(AppError) as exc:
        service.import_skill("SKILL.md", SKILL_MD.encode("utf-8"))
    assert exc.value.code == ErrorCode.CONFLICT


def test_import_rejects_bad_payload(tmp_path: Path) -> None:
    service = make_service(tmp_path)
    with pytest.raises(AppError):
        service.import_skill("SKILL.md", b"")
    with pytest.raises(AppError):
        service.import_skill("SKILL.md", b"\xff\xfe\x00bad")
    with pytest.raises(AppError):
        service.import_skill("big.md", b"x" * (200 * 1024 + 1))


def test_slug_cannot_escape_root(tmp_path: Path) -> None:
    service = make_service(tmp_path)
    payload = "---\nname: ../../逃逸\n---\n正文"
    result = service.import_skill("SKILL.md", payload.encode("utf-8"))
    slug = str(result["slug"])
    assert "/" not in slug and "\\" not in slug and ".." not in slug
    assert (tmp_path / slug / "SKILL.md").is_file()
    assert not (tmp_path.parent / "逃逸").exists()


def test_delete_moves_to_trash_and_clears_prompt(tmp_path: Path) -> None:
    service = make_service(tmp_path)
    service.import_skill("SKILL.md", SKILL_MD.encode("utf-8"))
    name = service.list_skills()[0]["name"]

    result = service.delete_skill(str(name))
    assert result["deleted"] is True
    assert Path(result["recovered_at"]).exists()  # 挪进 .trash，可人工恢复
    assert service.list_skills() == []
    # 文件都删掉了，连「已停用技能」都不该再提它
    assert "周报助手" not in service.runtime.prompt


def test_trash_can_list_restore_and_purge(tmp_path: Path) -> None:
    service = make_service(tmp_path)
    service.import_skill("SKILL.md", SKILL_MD.encode("utf-8"))
    name = service.list_skills()[0]["name"]
    result = service.delete_skill(str(name))

    entries = service.list_skill_trash()
    assert len(entries) == 1
    assert entries[0]["title"] == "周报助手"
    assert entries[0]["source"] == ""
    entry_id = str(entries[0]["id"])

    restored = service.restore_skill_from_trash(entry_id)
    assert restored["restored"] is True
    assert [item["name"] for item in service.list_skills()] == ["周报助手"]
    assert service.list_skill_trash() == []

    service.delete_skill(str(name))
    entries = service.list_skill_trash()
    assert len(entries) == 1
    service.purge_skill_from_trash(str(entries[0]["id"]))
    assert service.list_skill_trash() == []


def test_restore_refuses_to_overwrite_existing_skill(tmp_path: Path) -> None:
    service = make_service(tmp_path)
    service.import_skill("SKILL.md", SKILL_MD.encode("utf-8"))
    name = service.list_skills()[0]["name"]
    service.delete_skill(str(name))
    # 同名技能重新导入后，回收站里的旧版本不能覆盖新版本
    service.import_skill("SKILL.md", SKILL_MD.encode("utf-8"))
    entry_id = str(service.list_skill_trash()[0]["id"])
    with pytest.raises(AppError) as exc:
        service.restore_skill_from_trash(entry_id)
    assert exc.value.code == ErrorCode.CONFLICT


def test_delete_refuses_path_outside_root(tmp_path: Path) -> None:
    service = make_service(tmp_path / "skills")
    (tmp_path / "skills").mkdir()
    outside = tmp_path / "outside" / "SKILL.md"
    outside.parent.mkdir()
    outside.write_text(SKILL_MD, encoding="utf-8")
    service.runtime.skills = {
        "外挂": SimpleNamespace(name="外挂", path=str(outside), content="x", enabled=True)
    }

    with pytest.raises(AppError) as exc:
        service.delete_skill("外挂")
    assert exc.value.code == ErrorCode.BAD_REQUEST
    assert outside.exists()


def test_set_enabled_persists_and_rebuilds_prompt(tmp_path: Path) -> None:
    service = make_service(tmp_path)
    service.import_skill("SKILL.md", SKILL_MD.encode("utf-8"))
    name = str(service.list_skills()[0]["name"])

    result = service.set_enabled(name, False)
    assert result["enabled"] is False
    # 停用后不再进「可用技能」那张地图（那里每条是「名字｜标题｜类别」格式），
    # 但要在「已停用技能」里留一行名字，否则模型不知道本机装着这么个东西。
    assert f"{name}｜" not in service.runtime.prompt
    assert f"- {name}（" in service.runtime.prompt
    assert [item["enabled"] for item in service.list_skills()] == [False]

    service.set_enabled(name, True)
    assert f"{name}｜" in service.runtime.prompt
    assert f"- {name}（" not in service.runtime.prompt


# ---------- 技能库（可添加的内置技能） ----------

CATALOG_MD = """---
name: 会议纪要
title: 会议纪要
description: 把速记压成决议与待办
triggers: [纪要, 会议记录]
category: 会议协作
icon: minutes
badge: 必备精选
---

# 会议纪要
按决议/待办/遗留问题组织内容。
"""


def seed_catalog(service: SkillService) -> Path:
    folder = service.catalog_dir / "meeting-minutes"
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text(CATALOG_MD, encoding="utf-8")
    return folder


def test_catalog_lists_metadata_and_installed_flag(tmp_path: Path) -> None:
    service = make_service(tmp_path)
    seed_catalog(service)

    items = service.list_catalog()
    assert len(items) == 1
    item = items[0]
    assert item["name"] == "会议纪要"
    assert item["title"] == "会议纪要"
    assert item["category"] == "会议协作"
    assert item["icon"] == "minutes"
    assert item["badge"] == "必备精选"
    assert item["slug"] == "meeting-minutes"
    assert item["installed"] is False
    assert item["content_chars"] > 0
    # 只是「能添加」，没装之前不进提示词
    assert "会议纪要" not in service.runtime.prompt


def test_install_copies_skill_and_turns_it_on(tmp_path: Path) -> None:
    """点「添加」就是「我要用它」，装完直接启用并进提示词。"""
    service = make_service(tmp_path)
    seed_catalog(service)

    result = service.install_from_catalog("meeting-minutes")
    assert result["name"] == "会议纪要"
    assert result["slug"] == "meeting-minutes"
    assert (tmp_path / "meeting-minutes" / "SKILL.md").is_file()
    assert [item["name"] for item in service.list_skills()] == ["会议纪要"]
    # 装完即启用，不用再去技能页点一次开关
    assert service.list_skills()[0]["enabled"] is True
    assert "把速记压成决议与待办" in service.runtime.prompt
    # 装完技能库里标记为已添加，不能再点一次「添加」
    assert service.list_catalog()[0]["installed"] is True


def test_install_clears_a_leftover_disabled_flag(tmp_path: Path) -> None:
    """同名技能曾被停用过（比如删了又装），装回来要能被添加动作重新点亮。"""
    service = make_service(tmp_path)
    seed_catalog(service)
    service.install_from_catalog("meeting-minutes")
    service.set_enabled("会议纪要", False)
    assert service.list_skills()[0]["enabled"] is False

    service.delete_skill("会议纪要")
    service.install_from_catalog("meeting-minutes")
    assert service.list_skills()[0]["enabled"] is True


def test_catalog_reports_real_enabled_state_not_frontmatter(tmp_path: Path) -> None:
    """catalog 里的 enabled 必须是真开关，不能照抄 SKILL.md 里的 `enabled: true`。

    技能库里的每份 SKILL.md 都写着出厂的 `enabled: true`。以前这里直接把 frontmatter
    透出去，接口就把 39 条全报成已启用，而实际只有 20 个开着。未安装的一律 false，
    装了又被停用的也必须是 false。
    """
    service = make_service(tmp_path)
    seed_catalog(service)

    # 未安装：frontmatter 写着 true，接口也必须报 false
    before = service.list_catalog()[0]
    assert before["installed"] is False
    assert before["enabled"] is False

    service.install_from_catalog("meeting-minutes")
    assert service.list_catalog()[0]["enabled"] is True

    service.set_enabled("会议纪要", False)
    after = service.list_catalog()[0]
    assert after["installed"] is True
    assert after["enabled"] is False


def test_install_rejects_unknown_and_duplicate(tmp_path: Path) -> None:
    service = make_service(tmp_path)
    seed_catalog(service)

    with pytest.raises(AppError) as missing:
        service.install_from_catalog("不存在的技能")
    assert missing.value.code == ErrorCode.NOT_FOUND

    service.install_from_catalog("会议纪要")
    with pytest.raises(AppError) as duplicated:
        service.install_from_catalog("会议纪要")
    assert duplicated.value.code == ErrorCode.CONFLICT
