"""技能服务：启停 / 删除 / 导入，并重建运行时提示词（都即时生效，不用重启）。"""

from __future__ import annotations

import re
import shutil
import time
from pathlib import Path
from typing import Any

from ..agents.runtime import CATALOG_DIR, SKILLS_DIR, load_catalog, load_skills, read_skill
from ..core.config import Settings
from ..core.errors import AppError, ErrorCode
from ..core.utils import now_iso
from ..domain.entities import SettingItem
from ..domain.ports import SettingsRepository

_SETTINGS_KEY = "skills.disabled"
# 一次性迁移标记：把老的「默认全开」翻成「默认全关」，只翻一次。
_DEFAULT_OFF_KEY = "skills.default_off_migrated"
MAX_SKILL_BYTES = 200 * 1024
# 目录名既要能放中文（用户的技能常叫「周报」），又不能带路径分隔符/点号
_SKILL_SLUG_RE = re.compile(r"[^0-9A-Za-z_\-\u4e00-\u9fff]")


class SkillService:
    def __init__(self, repo: SettingsRepository, settings: Settings):
        self.repo = repo
        self.settings = settings
        self.runtime: Any = None
        self._base_prompt = ""
        # 技能根目录：默认仓库内的 app/skills，测试可替换成临时目录
        self.skills_dir: Path = SKILLS_DIR
        # 技能库（可以添加但还没装的内置技能）：测试同样可替换
        self.catalog_dir: Path = CATALOG_DIR

    # ---------- 装配 ----------
    def bind_runtime(self, runtime: Any) -> None:
        self.runtime = runtime
        self._base_prompt = runtime.prompt
        self.apply_persisted()
        # 技能路由工具读的是这份实时清单（含正文与启用状态）。
        # 用闭包而不是快照：导入/删除/停用之后，路由立即跟着变。
        from ..domain.skill_router import register_provider

        register_provider(self._skill_docs)

    def _skill_docs(self) -> list[dict[str, Any]]:
        if self.runtime is None:
            return []
        disabled = self._disabled()
        return [
            {
                **info.to_dict(),
                "content": info.content,
                "enabled": bool(info.enabled) and name not in disabled,
            }
            for name, info in self.runtime.skills.items()
        ]

    # ---------- 读取 ----------
    def _all_names(self) -> set[str]:
        return set(self.runtime.skills) if self.runtime is not None else set()

    def _disabled(self) -> set[str]:
        item = self.repo.get(_SETTINGS_KEY)
        if item is None or not isinstance(item.value, list):
            # 没有设置项 = 新装环境：技能默认一个都不启用，用户点开哪个才装配哪个。
            # 「全部启用」会落一条空列表，照样走下面，不会被误判成全关。
            return self._all_names()
        return {str(name) for name in item.value}

    def list_skills(self) -> list[dict[str, Any]]:
        if self.runtime is None:
            return []
        disabled = self._disabled()
        skills: list[dict[str, Any]] = []
        for name, info in sorted(self.runtime.skills.items()):
            enabled = bool(info.enabled) and name not in disabled
            skills.append(
                {
                    **info.to_dict(),
                    "enabled": enabled,
                    "content_chars": len(info.content),
                }
            )
        return skills

    def list_catalog(self) -> list[dict[str, Any]]:
        """技能库：可以一键添加的内置技能（还没进 app/skills 的不占提示词）。

        `enabled` 不能沿用 frontmatter 里的静态值。catalog 目录里每份 SKILL.md 都写着
        `enabled: true`（作者写的出厂默认），照着返回的话，接口会把 39 条全报成「已启用」，
        而实际只有 20 个开着——任何读这个字段的地方都会被骗。真实开关在 `skills.disabled`
        里，只有装进 app/skills 之后才有意义，未安装一律 false。
        """
        installed = {entry["name"] for entry in self.list_skills()}
        disabled = self._disabled()
        items: list[dict[str, Any]] = []
        for entry in load_catalog(self.catalog_dir):
            name = str(entry["name"])
            is_installed = name in installed
            items.append(
                {
                    **entry,
                    "installed": is_installed,
                    "enabled": bool(is_installed and name not in disabled),
                }
            )
        return items

    # ---------- 详情 ----------
    def skill_detail(self, skill_id: str) -> dict[str, Any]:
        """已安装技能的详情：元信息 + 正文。

        列表接口只带元信息（正文动辄上万字，47 条一起拉会把页面拖慢），
        点「查看详细」才按需取这一份。
        """
        info = self._require(skill_id)
        disabled = self._disabled()
        return {
            **info.to_dict(),
            "slug": Path(info.path).parent.name,
            "installed": True,
            "content_chars": len(info.content),
            "content": info.content,
            "enabled": bool(info.enabled) and skill_id not in disabled,
        }

    def catalog_detail(self, slug: str) -> dict[str, Any]:
        """技能库条目的详情：同样带正文，方便「先看明白再决定添不添加」。

        slug 来自 URL 路径参数，必须限制为技能库下的一层目录名，防止 `../`
        或编码后的路径分隔符读取技能库外的文件。
        """
        if (
            not slug
            or slug in (".", "..")
            or "/" in slug
            or "\\" in slug
            or ":" in slug
        ):
            raise AppError(ErrorCode.BAD_REQUEST, f"无效的技能标识：{slug}")
        root = self.catalog_dir.resolve()
        folder = (root / slug).resolve()
        path = folder / "SKILL.md"
        if folder.parent != root or not path.is_file():
            raise AppError(ErrorCode.NOT_FOUND, f"技能库里没有这个技能：{slug}")
        info = read_skill(path)
        installed = {entry["name"] for entry in self.list_skills()}
        return {
            **info.to_dict(),
            "slug": slug,
            "installed": info.name in installed,
            "content_chars": len(info.content),
            "content": info.content,
        }

    def install_from_catalog(self, skill_id: str) -> dict[str, Any]:
        """把技能库里的一份技能复制到 app/skills，装完即为启用状态。"""
        entry = next(
            (
                item
                for item in load_catalog(self.catalog_dir)
                if skill_id in (item["name"], item["slug"])
            ),
            None,
        )
        if entry is None:
            raise AppError(ErrorCode.NOT_FOUND, f"技能库里没有这个技能：{skill_id}")
        if any(item["name"] == entry["name"] for item in self.list_skills()):
            raise AppError(ErrorCode.CONFLICT, f"已经添加过「{entry['title']}」了")
        slug = str(entry["slug"])
        target = self.skills_dir / slug
        if target.exists():
            raise AppError(ErrorCode.CONFLICT, f"技能目录已存在：{slug}")
        # 内置技能库也要过闸门：目录里可能混进用户自己放的半成品，
        # 或上游同步时把正文截断了。fail 级问题不允许进入运行时提示词。
        from .skill_gate import audit_skill_dir

        gate = audit_skill_dir(self.catalog_dir / slug, fallback_name=entry["name"])
        if gate.verdict == "fail":
            raise AppError(
                ErrorCode.BAD_REQUEST,
                f"「{entry['title']}」未通过准入：{gate.summary()}",
            )
        shutil.copytree(self.catalog_dir / slug, target)
        self._reload()
        # 点「添加」就是「我要用它」：装完直接启用。
        # 导入技能包、从 GitHub 拉取仍走 _hold_new_skill 停在未启用——
        # 那两条是批量试探，不该顺手改写系统提示词。
        self._enable_after_install(entry["name"])
        item = next(
            (skill for skill in self.list_skills() if skill["name"] == entry["name"]),
            None,
        )
        return {"name": entry["name"], "slug": slug, "skill": item, "gate": gate.to_dict()}

    def audit_all(self) -> list[dict[str, Any]]:
        """逐个技能过闸门：给「检查这些技能」用的只读体检，不改任何状态。"""
        from .skill_gate import audit_skill_dir

        reports: list[dict[str, Any]] = []
        if self.runtime is None:
            return reports
        for name, info in sorted(self.runtime.skills.items()):
            folder = Path(info.path).resolve().parent
            report = audit_skill_dir(folder, fallback_name=name)
            reports.append({**report.to_dict(), "enabled": bool(info.enabled)})
        return reports

    def prompt_chars(self) -> int:
        return len(self.runtime.prompt) if self.runtime is not None else 0

    def _enable_after_install(self, name: str) -> None:
        """从技能库「添加」进来的技能，装完即为启用。

        用户点的是「添加」，不是「加进来先放着」——再让他去技能页多点一次开关
        才能用，等于把两个动作拆成两步却只做了一步。
        """
        disabled = self._disabled()
        if name in disabled:
            disabled.discard(name)
            self.repo.upsert(
                SettingItem(
                    key=_SETTINGS_KEY,
                    value=sorted(disabled),
                    updated_at=now_iso(),
                    scope="global",
                    is_secret=False,
                )
            )
        self.apply_persisted()

    def _hold_new_skill(self, name: str) -> None:
        """导入技能包 / 从 GitHub 拉取后先停在「未启用」，等用户自己点开。

        这两条路径是批量试探（一次可能进来好几份），不该顺手改写系统提示词。
        从技能库点「添加」是另一回事，走 _enable_after_install。
        """
        disabled = self._disabled()
        disabled.add(name)
        self.repo.upsert(
            SettingItem(
                key=_SETTINGS_KEY,
                value=sorted(disabled),
                updated_at=now_iso(),
                scope="global",
                is_secret=False,
            )
        )
        self.apply_persisted()

    # ---------- 启停 ----------
    def set_enabled(self, skill_id: str, enabled: bool) -> dict[str, Any]:
        if self.runtime is None:
            raise AppError(ErrorCode.INTERNAL, "运行时未装配")
        info = self.runtime.skills.get(skill_id)
        if info is None:
            raise AppError(ErrorCode.NOT_FOUND, f"技能不存在：{skill_id}")
        disabled = self._disabled()
        if enabled:
            disabled.discard(skill_id)
        else:
            disabled.add(skill_id)
        self.repo.upsert(
            SettingItem(
                key=_SETTINGS_KEY,
                value=sorted(disabled),
                updated_at=now_iso(),
                scope="global",
                is_secret=False,
            )
        )
        info.enabled = enabled
        self._rebuild_prompt()
        return {
            "name": skill_id,
            "enabled": enabled,
            "prompt_chars": self.prompt_chars(),
        }

    # ---------- 应用 ----------
    def apply_persisted(self) -> None:
        if self.runtime is None:
            return
        self._migrate_default_off()
        disabled = self._disabled()
        for name, info in self.runtime.skills.items():
            info.enabled = name not in disabled
        self._rebuild_prompt()

    def _migrate_default_off(self) -> None:
        """老库升级：把「从没动过的默认全开」一次性翻成「默认全关」。

        只翻一次并写标记，用户之后自己开的都记在 `skills.disabled` 里，重启不再翻。
        """
        if self.runtime is None or self.repo.get(_DEFAULT_OFF_KEY) is not None:
            return
        names = self._all_names()
        stamp = now_iso()
        self.repo.upsert(
            SettingItem(
                key=_SETTINGS_KEY,
                value=sorted(names),
                updated_at=stamp,
                scope="global",
                is_secret=False,
            )
        )
        self.repo.upsert(
            SettingItem(
                key=_DEFAULT_OFF_KEY,
                value={"at": stamp, "count": len(names)},
                updated_at=stamp,
                scope="global",
                is_secret=False,
            )
        )

    # ---------- 删除 / 导入 ----------
    def delete_skill(self, skill_id: str) -> dict[str, Any]:
        """删除技能目录（挪进 app/skills/.trash 而不是直接删，误删还能捞回来）。"""
        info = self._require(skill_id)
        folder = Path(info.path).resolve().parent
        root = self.skills_dir.resolve()
        if folder.parent != root:
            # 只允许删技能根目录下的直接子目录，防止 path 参数被拼歪
            raise AppError(ErrorCode.BAD_REQUEST, f"拒绝删除该路径：{folder}")
        target = root / ".trash" / f"{folder.name}-{time.strftime('%Y%m%d%H%M%S')}"
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(folder), str(target))
        self._reload()
        return {"name": skill_id, "deleted": True, "recovered_at": str(target)}

    # ---------- 技能回收站 ----------
    def _trash_dir(self) -> Path:
        return (self.skills_dir / ".trash").resolve()

    def _trash_entry(self, entry_id: str) -> Path:
        """只接受 .trash 下的一层目录名，拒绝 `../` 之类的路径拼接。"""
        if not entry_id or "/" in entry_id or "\\" in entry_id or entry_id in (".", ".."):
            raise AppError(ErrorCode.BAD_REQUEST, f"无效的回收站条目：{entry_id}")
        root = self._trash_dir()
        target = (root / entry_id).resolve()
        if target.parent != root or not target.is_dir():
            raise AppError(ErrorCode.NOT_FOUND, f"回收站里没有这个技能：{entry_id}")
        return target

    def list_skill_trash(self) -> list[dict[str, Any]]:
        """列出 `.trash` 下的技能目录：标题、来源、删除时间都从真实目录读。"""
        root = self._trash_dir()
        if not root.is_dir():
            return []
        entries: list[dict[str, Any]] = []
        for folder in sorted(root.iterdir(), key=lambda item: item.stat().st_mtime, reverse=True):
            if not folder.is_dir() or folder.name.startswith("."):
                continue
            skill_file = folder / "SKILL.md"
            if not skill_file.is_file():
                continue
            try:
                info = read_skill(skill_file)
            except Exception:
                # 回收站里的一份坏文件不该让整页报错：保留条目，用目录名兜底。
                info = None
            deleted_at = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(folder.stat().st_mtime))
            entries.append(
                {
                    "id": folder.name,
                    "name": info.name if info else folder.name,
                    "title": (info.title or info.name) if info else folder.name,
                    "description": info.description if info else "",
                    "category": info.category if info else "",
                    "source": info.source if info else "",
                    "license": info.license if info else "",
                    "stars": info.stars if info else 0,
                    "deleted_at": deleted_at,
                }
            )
        return entries

    def restore_skill_from_trash(self, entry_id: str) -> dict[str, Any]:
        """把回收站里的技能移回 skills 根目录；目标已存在就拒绝覆盖。"""
        target = self._trash_entry(entry_id)
        # 目录名是 `<原目录>-<时间戳>`，从右边切一次即可保留技能名里的连字符。
        original = entry_id.rsplit("-", 1)[0] if "-" in entry_id else entry_id
        original = original.strip() or "restored-skill"
        destination = (self.skills_dir / original).resolve()
        if destination.parent != self.skills_dir.resolve():
            raise AppError(ErrorCode.BAD_REQUEST, f"拒绝恢复到该路径：{destination}")
        if destination.exists():
            raise AppError(ErrorCode.CONFLICT, f"同名技能已存在：{original}")
        shutil.move(str(target), str(destination))
        self._reload()
        return {"id": entry_id, "name": original, "restored": True}

    def purge_skill_from_trash(self, entry_id: str) -> dict[str, Any]:
        """彻底删除回收站里的技能目录（不可恢复）。"""
        target = self._trash_entry(entry_id)
        shutil.rmtree(target)
        return {"id": entry_id, "purged": True}

    def import_skill(self, filename: str, data: bytes) -> dict[str, Any]:
        """导入一个 SKILL.md（带 name/description/triggers frontmatter）。"""
        if not data:
            raise AppError(ErrorCode.BAD_REQUEST, "文件是空的")
        if len(data) > MAX_SKILL_BYTES:
            raise AppError(ErrorCode.BAD_REQUEST, f"技能文件超过 {MAX_SKILL_BYTES // 1024}KB 上限")
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise AppError(ErrorCode.BAD_REQUEST, "技能文件必须是 UTF-8 文本") from exc
        if not text.strip():
            raise AppError(ErrorCode.BAD_REQUEST, "技能文件里没有内容")

        name = _frontmatter_name(text) or Path(filename or "skill").stem
        slug = _SKILL_SLUG_RE.sub("-", name).strip("-") or "skill"
        folder = self.skills_dir / slug
        if folder.exists():
            raise AppError(ErrorCode.CONFLICT, f"已经有同名技能：{name}")

        # 准入闸门：先审后落盘。fail 一律拒绝；warn 在严格模式下拒绝，
        # 宽松模式照收但把报告带回去，用户能看到缺的是「边界」还是「验收」。
        from .skill_gate import audit_skill

        gate = audit_skill(text, fallback_name=name)
        if gate.verdict == "fail":
            reasons = "；".join(
                issue["message"] for issue in gate.issues if issue.get("severity") == "fail"
            )[:300]
            raise AppError(ErrorCode.BAD_REQUEST, f"技能未通过准入：{reasons}")
        if bool(getattr(self.settings, "skill_gate_strict", False)) and any(
            issue.get("severity") == "warn" for issue in gate.issues
        ):
            reasons = "；".join(issue["message"] for issue in gate.issues)[:300]
            raise AppError(
                ErrorCode.BAD_REQUEST,
                f"严格模式下技能必须通过全部检查：{reasons}",
            )

        folder.mkdir(parents=True, exist_ok=True)
        (folder / "SKILL.md").write_text(text, encoding="utf-8")
        self._reload()
        self._hold_new_skill(name)
        item = next((entry for entry in self.list_skills() if entry["name"] in (name, slug)), None)
        return {"skill": item, "name": name, "slug": slug, "gate": gate.to_dict()}

    def import_from_github(
        self,
        repo: str,
        *,
        skill: str = "",
        target: str = "catalog",
        install: bool = True,
    ) -> dict[str, Any]:
        """从 GitHub 仓库拉开源技能，先审查再落盘。

        `target` 决定落在哪：
        - `catalog`：进技能库，用户点了才进提示词（默认，也更安全）；
        - `installed`：直接装上并启用。

        `install=False` 时只做「拉取 + 审查」，不落盘——用户先看审查结论再决定。
        """
        from .skill_importer import (
            RateLimitError,
            RepoNotFoundError,
            RepoTooLargeError,
            SecondaryRateLimitError,
            SubdirNotFoundError,
            collect_repo_deps,
            download_repo,
            download_skill_dir,
            find_skill_files,
            install_skill_package,
            parse_repo_ref,
            review_skill,
        )

        try:
            owner, name, ref, subdir = parse_repo_ref(repo)
        except ValueError as exc:
            raise AppError(ErrorCode.BAD_REQUEST, str(exc)) from exc

        temp: Path | None = None
        try:
            try:
                if subdir:
                    # 指定了子目录就直接走 Contents API：只拉那一个目录，
                    # 不受整仓体积限制（很多大仓库里就藏着想要的那一个技能）。
                    temp = download_skill_dir(owner, name, ref, subdir)
                else:
                    try:
                        temp = download_repo(owner, name, ref)
                    except RepoTooLargeError as exc:
                        raise AppError(
                            ErrorCode.BAD_REQUEST,
                            f"{exc}。可以指定子目录再导，例如 {owner}/{name}/skills/<技能名>。",
                        ) from exc
            except RepoNotFoundError as exc:
                # 仓库/分支找不到 = 地址不对，回 404 + 人话，别糊成 500。
                raise AppError(ErrorCode.NOT_FOUND, str(exc)) from exc
            except SubdirNotFoundError as exc:
                raise AppError(ErrorCode.NOT_FOUND, str(exc)) from exc
            except RateLimitError as exc:
                # 速率限制 = 等一会儿再来，不是地址写错。
                # 回 429 让前端能提示「稍后重试」，回 400 会让人反复改地址。
                raise AppError(ErrorCode.BAD_REQUEST, str(exc)) from exc
            except SecondaryRateLimitError as exc:
                # 二级限流：等一分钟就好，跟「每小时 60 次用完」不是一回事。
                # 提示要说清楚等多久，不然用户按「一小时」去等。
                raise AppError(ErrorCode.BAD_REQUEST, str(exc)) from exc
            except ValueError as exc:
                # 仓库太大 / 连不上 GitHub = 这次拉不下来，回 400 也比 500 准。
                raise AppError(ErrorCode.BAD_REQUEST, str(exc)) from exc
            root = temp
            try:
                files = find_skill_files(root)
            except SubdirNotFoundError as exc:
                raise AppError(ErrorCode.NOT_FOUND, str(exc)) from exc
            if not files:
                where = f"{owner}/{name}" + (f" 的 {subdir} 子目录" if subdir else "")
                raise AppError(
                    ErrorCode.NOT_FOUND,
                    f"仓库 {where} 里没找到 SKILL.md。确认地址对不对？",
                )
            if skill:
                wanted = skill.strip().lower()
                files = [
                    path
                    for path in files
                    if path.parent.name.lower() == wanted
                    or path.stem.lower() == wanted
                ]
                if not files:
                    available = sorted({p.parent.name for p in find_skill_files(root)})
                    raise AppError(
                        ErrorCode.NOT_FOUND,
                        f"仓库里没有名为「{skill}」的技能。里面有的："
                        + ("、".join(available[:20]) or "（无）"),
                    )

            target_root = self.catalog_dir if target == "catalog" else self.skills_dir
            results: list[dict[str, Any]] = []
            # 本次导入里已经装上的技能名 → 它在仓库里的路径。
            # 用来识别「仓库里同一份技能放了两遍」的情况。
            installed_slugs: dict[str, str] = {}
            # 许可证要查出来给用户看——用户在「检查这些技能」这一步就该知道
            # 这仓库是什么授权，而不是等装完了才看到。
            # 整仓导入时 LICENSE 已经在本地 tarball 里，优先读本地那份，
            # 不用再走 API（匿名 API 每小时只有 60 次，撞上限整次导入都会挂）。
            license_name = ""
            from .skill_importer import detect_repo_license

            license_name = detect_repo_license(owner, name, ref, local_root=root)
            for path in files:
                text = path.read_text(encoding="utf-8", errors="replace")
                review = review_skill(text, fallback_name=path.parent.name)
                from .skill_gate import audit_skill_dir

                gate = audit_skill_dir(path.parent, fallback_name=review.name or path.parent.name)
                slug = _SKILL_SLUG_RE.sub("-", review.name or path.parent.name).strip("-")
                entry: dict[str, Any] = {
                    **review.to_dict(),
                    "slug": slug,
                    "source": f"{owner}/{name}@{ref}",
                    "license": license_name,
                    "installed": False,
                    "gate": gate.to_dict(),
                }
                # 上游技能大多不写触发词。给用户看的这条列表里要能看到
                # 「装上以后会用什么话命中它」——所以兜底要在返回前补上，
                # 不能只在落盘时补（那样用户在检查阶段看到的是空的）。
                if not entry.get("triggers"):
                    from .skill_importer import _derive_triggers

                    entry["triggers"] = _derive_triggers(review)
                if install:
                    # 闸门 fail 的技能不落盘：以前 review 判了 fail 仍然装进去，
                    # 「审查」只是给人看的一段文字，没有真正挡住。
                    if gate.verdict == "fail":
                        entry["skipped"] = "未通过准入：" + gate.summary()
                        results.append(entry)
                        continue
                    if bool(getattr(self.settings, "skill_gate_strict", False)) and any(
                        issue.get("severity") == "warn" for issue in gate.issues
                    ):
                        entry["skipped"] = "严格模式下需先补齐：" + gate.summary()
                        results.append(entry)
                        continue
                    # 同一次导入里就可能撞名——上游仓库常把技能同时放一份在根目录、
                    # 一份在 `plugins/<名字>/skills/<名字>/`（为了打包成插件）。
                    # 两份内容一样，第二个装上去只会覆盖第一个，得说清楚留的是哪份。
                    # 这个判断要放在「磁盘上已存在」前面：第一个装完就落盘了，
                    # 顺序反了的话第二个永远只会显示「已经有同名技能」，
                    # 说不清是仓库里有两份还是你以前就装过。
                    if slug in installed_slugs:
                        entry["skipped"] = f"仓库里有一份同名的（{installed_slugs[slug]}），只装一份"
                        results.append(entry)
                        continue
                    conflict = target_root / slug
                    if conflict.exists():
                        entry["skipped"] = "已经有同名技能"
                        results.append(entry)
                        continue
                    installed_slugs[slug] = str(path.parent.relative_to(root))
                    # 技能正文可能引用同仓库其它目录里的脚本（比如
                    # `skills/shared/scripts/remove_bg.py`）。只导子目录时那些脚本
                    # 不会跟着来——正文指向一个不存在的文件，等于给 agent 一条死路。
                    # 这里把依赖一并拉下来，按仓库里的相对路径放好，正文不用改写。
                    deps = collect_repo_deps(text, subdir)
                    missing_deps: list[str] = []
                    got_deps: list[str] = []
                    if deps:
                        from .skill_importer import download_dep_files

                        got_deps, missing_deps = download_dep_files(
                            owner, name, ref, deps, target_root, skill_dir=subdir
                        )
                    install_skill_package(
                        path.parent,
                        slug,
                        target_root,
                        review=review,
                        source=f"{owner}/{name}@{ref}",
                        license_name=license_name,
                    )
                    entry["installed"] = True
                    if got_deps:
                        entry["dependencies"] = got_deps
                    if missing_deps:
                        # 拉不到不阻断导入，但要让人看见——否则技能装着，
                        # 用的时候才发现脚本不在，白排查一遍。
                        entry["missing_dependencies"] = missing_deps
                results.append(entry)

            if install and target == "installed":
                self._reload()
                # 新拉下来的技能同样先停在未启用，等用户在技能页自己点开
                for entry in results:
                    if entry.get("installed") and entry.get("name"):
                        self._hold_new_skill(str(entry["name"]))
            return {
                "repo": f"{owner}/{name}@{ref}",
                "target": target,
                "imported": [r for r in results if r.get("installed")],
                "results": results,
            }
        finally:
            if temp is not None:
                shutil.rmtree(temp, ignore_errors=True)

    def _require(self, skill_id: str) -> Any:
        if self.runtime is None:
            raise AppError(ErrorCode.INTERNAL, "运行时未装配")
        info = self.runtime.skills.get(skill_id)
        if info is None:
            raise AppError(ErrorCode.NOT_FOUND, f"技能不存在：{skill_id}")
        return info

    def _reload(self) -> None:
        """重新扫磁盘：导入/删除后调用，技能列表与提示词立刻跟着变。"""
        if self.runtime is None:
            return
        self.runtime.skills = load_skills(self.skills_dir)
        # 删掉的技能可能还躺在禁用名单里，顺手清掉，避免以后同名技能一导入就是关着的
        known = set(self.runtime.skills)
        disabled = {name for name in self._disabled() if name in known}
        self.repo.upsert(
            SettingItem(
                key=_SETTINGS_KEY,
                value=sorted(disabled),
                updated_at=now_iso(),
                scope="global",
                is_secret=False,
            )
        )
        self.apply_persisted()

    def _rebuild_prompt(self) -> None:
        if self.runtime is None:
            return
        parts = [self._base_prompt]
        enabled_skills = [info for info in self.runtime.skills.values() if info.enabled]
        if enabled_skills:
            # 只放索引，不把几十份技能全文塞进 system：技能正文动辄几万字，
            # 全量拼进来既贵又会把模型淹没。Agent 先 skill.route，再 skill.open
            # 按需展开，才是「技能库」该有的调用方式。
            parts.append("# 可用技能（按需展开，不要凭技能名猜内容）")
            for info in enabled_skills:
                triggers = "、".join(info.triggers[:6])
                line = (
                    f"- {info.name}｜{info.title or info.name}"
                    f"｜{info.category or '未分类'}"
                    f"｜{info.description[:180]}"
                )
                if triggers:
                    line += f"｜触发：{triggers}"
                parts.append(line)
        # 停用的技能单独列一行名字。不写正文，也不参与选路，只解决一个问题：
        # 用户说「整理本周周报」时，模型不知道本机其实装着 weekly-report，
        # 要么干巴巴按通用流程做，要么根本不说「你有个专门干这个的技能，去打开」。
        # 说明压进标题一行：这段每轮都随提示词重发，多写三行就是白花三行的钱。
        disabled_skills = [info for info in self.runtime.skills.values() if not info.enabled]
        if disabled_skills:
            parts.append(
                "# 已停用技能（读不到正文，也不参与 route；用户的活明显属于其中一份时，"
                "提醒他去扩展页打开，不要硬套或假装读过）\n"
                + "\n".join(
                    f"- {info.name}（{info.title or info.name}）" for info in disabled_skills
                )
            )
        self.runtime.prompt = "\n\n".join(part for part in parts if part)


def _frontmatter_name(text: str) -> str:
    """从 SKILL.md 的 frontmatter 里取 name（没有就返回空串，由调用方退回文件名）。"""
    if not text.startswith("---"):
        return ""
    parts = text.split("---", 2)
    if len(parts) < 3:
        return ""
    for line in parts[1].splitlines():
        key, _, value = line.partition(":")
        if key.strip().lower() == "name":
            return value.strip().strip('"').strip("'")
    return ""
