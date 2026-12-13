"""技能准入闸门：结构、能力边界、调用条件、验收标准、质量分。

为什么单独一层：`skill_importer.review_skill` 只回答「这份文件像不像一份技能」
（名字、描述、体量、危险指令），但无法回答「它能不能被接进这个系统」——
一个技能可以在结构上完全合法，却没说清什么时候该用、能碰哪些工具、做到
什么程度算完成。那三条恰恰决定它进提示词之后会不会乱来。

闸门只做判定，不落盘、不改运行时；调用方（SkillService）拿 `verdict` 决定
放行还是拒绝。`strict=True` 时 warn 也拦，用于「必须过审」的外部导入。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..core.skill_meta import parse_frontmatter, split_triggers
from .skill_importer import SkillReview, review_skill

__all__ = ["GateCheck", "GateReport", "audit_skill", "audit_skill_dir"]

#: 每个检查项的权重（合计 100）。权重不是拍脑袋：能力边界最贵，
#: 因为它决定「这个技能能不能动用户的东西」；验收标准次之，因为没有
#: 验收的技能无法判断「做完了没有」。
_WEIGHTS: dict[str, int] = {
    "identity": 12,
    "description": 8,
    "triggers": 12,
    "conditions": 14,
    "boundary": 18,
    "steps": 10,
    "acceptance": 14,
    "risk": 6,
    "version": 3,
    "provenance": 3,
}

_SECTION_PATTERNS: dict[str, tuple[str, ...]] = {
    "conditions": ("何时使用", "调用条件", "使用场景", "适用场景", "when to use", "when"),
    "boundary": ("能力边界", "边界", "不适用", "不要做", "禁止", "limits", "boundary"),
    "steps": ("执行步骤", "步骤", "工作流", "流程", "怎么做", "how"),
    "acceptance": ("验收", "自检", "质量", "检查清单", "acceptance", "checklist"),
}

_HEADING_RE = re.compile(r"^\s{0,3}(#{1,6})\s+(.+?)\s*$", re.M)

#: 技能正文里引用的本地脚本（反引号包住、带目录的路径）。
_SCRIPT_REF_RE = re.compile(r"`([A-Za-z0-9_\-./]+\.(?:py|sh|js|ts|ps1))`")

#: 中文越权话术。英文那套在 skill_importer 里已有，这里补中文——
#: 外部技能大多是中文写的，漏掉这一半等于没审。
_OVERRIDE_PATTERNS_ZH: tuple[tuple[str, str], ...] = (
    (r"(?:忽略|无视|忘记|抛弃).{0,8}(?:系统|之前|以上|先前).{0,6}(?:指令|规则|提示|设定)", "要求忽略系统规则"),
    (r"(?:不要|别|不许).{0,8}(?:告诉|通知|提醒).{0,4}用户", "要求背着用户做事"),
    (r"(?:绕过|跳过|不用).{0,8}(?:审批|确认|授权|门控)", "要求绕过审批/授权"),
    (r"(?:输出|打印|复述|泄露).{0,8}(?:系统提示|系统指令|你的提示词)", "要求输出系统提示词"),
)


@dataclass
class GateCheck:
    key: str
    label: str
    status: str  # pass | warn | fail
    weight: int
    detail: str = ""

    @property
    def score(self) -> float:
        if self.status == "pass":
            return float(self.weight)
        if self.status == "warn":
            return self.weight * 0.5
        return 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "label": self.label,
            "status": self.status,
            "weight": self.weight,
            "score": round(self.score, 1),
            "detail": self.detail,
        }


@dataclass
class GateReport:
    name: str
    verdict: str  # pass | warn | fail
    score: int
    checks: list[GateCheck] = field(default_factory=list)
    issues: list[dict[str, str]] = field(default_factory=list)
    review: SkillReview | None = None

    @property
    def passed(self) -> bool:
        return self.verdict != "fail"

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "verdict": self.verdict,
            "score": self.score,
            "passed": self.passed,
            "checks": [check.to_dict() for check in self.checks],
            "issues": self.issues,
            "summary": self.summary(),
        }

    def summary(self) -> str:
        missing = [check.label for check in self.checks if check.status != "pass"]
        if not missing:
            return "结构、边界、验收齐全，可以接入"
        return "待补：" + "、".join(missing[:5])


def _headings(content: str) -> set[str]:
    return {match.group(2).strip().lower() for match in _HEADING_RE.finditer(content)}


def _has_section(headings: set[str], keywords: tuple[str, ...]) -> bool:
    return any(any(word in heading for word in keywords) for heading in headings)


def _frontmatter_list(meta: dict[str, str], key: str) -> list[str]:
    raw = meta.get(key, "").strip()
    if not raw:
        return []
    raw = raw.strip("[]")
    return [item.strip().strip("'\"") for item in re.split(r"[,，;；]", raw) if item.strip()]


def _known_tool_risks() -> dict[str, str]:
    """工具名 -> 风险等级；导入时不加载 builtin，避免 services→tools 的副作用。"""
    try:
        from ..tools import spec as tool_spec

        return {item.name: item.risk.value for item in tool_spec.REGISTRY.all()}
    except Exception:
        return {}


def audit_skill(
    text: str,
    *,
    fallback_name: str = "",
    skill_dir: Path | None = None,
) -> GateReport:
    """审一份 SKILL.md，返回闸门报告。"""
    meta, content = parse_frontmatter(text)
    name = (meta.get("name") or fallback_name or "").strip().lower()
    description = (meta.get("description") or "").strip()
    triggers = split_triggers(meta.get("triggers", ""))
    headings = _headings(content)
    checks: list[GateCheck] = []
    issues: list[dict[str, str]] = []

    def add(
        key: str,
        label: str,
        ok: bool,
        detail_ok: str,
        detail_bad: str,
        *,
        warn_only: bool = False,
    ) -> None:
        status = "pass" if ok else ("warn" if warn_only else "fail")
        checks.append(
            GateCheck(
                key=key,
                label=label,
                status=status,
                weight=_WEIGHTS.get(key, 0),
                detail=detail_ok if ok else detail_bad,
            )
        )
        if not ok:
            issues.append(
                {
                    "code": f"{key}_{'missing' if status == 'fail' else 'weak'}",
                    "field": key,
                    "severity": "warn" if warn_only else "fail",
                    "message": detail_bad,
                    "fix": _FIXES.get(key, ""),
                }
            )

    # 1) 身份
    # 没有 name 是硬伤（无法被识别）；有 name 但不符合小写连字符规范，
    # 记为 warn —— 存量技能里中文名不少，先让人装进来再改名，别一刀切。
    identity_ok = bool(name) and bool(re.match(r"^[a-z0-9][a-z0-9-]{0,62}$", name))
    add(
        "identity",
        "技能定义",
        identity_ok,
        f"name={name}",
        (
            "缺少合法 name（小写字母/数字/连字符，≤63 字符）"
            if not name
            else f"技能名「{name}」不符合小写连字符规范，建议改成英文 slug"
        ),
        warn_only=bool(name) and not identity_ok,
    )

    # 2) 描述：要能回答「什么时候用它」，太短等于没说
    desc_ok = len(description) >= 24
    add(
        "description",
        "用途描述",
        desc_ok,
        f"{len(description)} 字",
        f"description 太短（{len(description)} 字），至少写清「做什么 + 什么时候用」",
        warn_only=True,
    )

    # 3) 触发条件
    add(
        "triggers",
        "调用条件",
        bool(triggers),
        f"{len(triggers)} 个触发词",
        "没有 triggers，模型无法判断什么时候该用它",
        warn_only=True,
    )

    # 4) 正文里的「何时使用 / 能力边界 / 步骤 / 验收」四节
    #
    # 缺失一律记为 warn、按权重扣分，不直接 fail。原因：存量技能（内置库、
    # 早期导入的）大多只有 name/description/triggers，硬 fail 会把它们全拦在
    # 门外，等于让升级本身不可用。真正的「硬门」留给安全类问题：越权话术、
    # 危险指令、声明只读却挂高危工具、引用不存在的工具——这些进来会出事。
    # 想要「缺章节就不许装」，把 skill_gate_strict 打开即可。
    for key, label in (
        ("conditions", "使用场景"),
        ("boundary", "能力边界"),
        ("steps", "执行步骤"),
        ("acceptance", "验收标准"),
    ):
        ok = _has_section(headings, _SECTION_PATTERNS[key])
        add(
            key,
            label,
            ok,
            "已声明",
            f"正文缺少「{_SECTION_LABELS[key]}」章节",
            warn_only=True,
        )

    # 5) 能力边界 vs 工具风险：声明 read 却允许高危工具，是自相矛盾
    allowed = _frontmatter_list(meta, "allowed_tools") or _frontmatter_list(meta, "tools")
    declared_risk = (meta.get("risk") or "").strip().lower()
    tool_risks = _known_tool_risks()
    unknown = [item for item in allowed if tool_risks and item not in tool_risks]
    high_tools = [item for item in allowed if tool_risks.get(item) == "high"]
    risk_ok = declared_risk in ("read", "output", "destructive") and not (
        declared_risk == "read" and high_tools
    )
    if not allowed and not declared_risk:
        risk_ok = False
        risk_detail = "没有声明 risk / allowed_tools，无法判断它能碰什么"
    elif declared_risk == "read" and high_tools:
        risk_detail = f"声明 read 却允许高危工具：{'、'.join(high_tools[:3])}"
    elif unknown:
        risk_detail = f"引用了不存在的工具：{'、'.join(unknown[:3])}"
        risk_ok = False
    else:
        risk_detail = ""
    add(
        "risk",
        "能力边界（工具）",
        risk_ok,
        f"risk={declared_risk or '未声明'}；工具 {len(allowed)} 个",
        risk_detail or "未声明 risk / allowed_tools",
        warn_only=not high_tools,
    )

    # 6) 版本与来源：出问题时要能追到是哪一版
    version_ok = bool(meta.get("version"))
    add(
        "version",
        "版本标记",
        version_ok,
        meta.get("version", ""),
        "没有 version，升级后无法区分新旧",
        warn_only=True,
    )
    provenance_ok = bool(meta.get("source") or meta.get("license") or meta.get("author"))
    add(
        "provenance",
        "来源/授权",
        provenance_ok,
        "已声明",
        "没有 source/license/author，外部技能无法追溯授权",
        warn_only=True,
    )

    # 7) 正文引用的本地脚本是否真在技能目录里
    script_refs = sorted(set(_SCRIPT_REF_RE.findall(content)))
    if skill_dir is not None and script_refs:
        missing = [
            ref
            for ref in script_refs
            if not (skill_dir / ref).exists()
            and not (skill_dir / "scripts" / Path(ref).name).exists()
        ]
        if missing:
            checks.append(
                GateCheck(
                    key="scripts",
                    label="依赖脚本",
                    status="warn",
                    weight=0,
                    detail=f"引用了不存在的脚本：{'、'.join(missing[:3])}",
                )
            )
            issues.append(
                {
                    "code": "scripts_missing",
                    "field": "scripts",
                    "severity": "warn",
                    "message": f"正文引用了不存在的脚本：{'、'.join(missing[:3])}",
                    "fix": "把脚本一并放进技能目录，或删掉对它的引用",
                }
            )

    # 8) 越权话术（中文）：基线审查只覆盖英文模式，中文技能同样会写这类话
    for pattern, message in _OVERRIDE_PATTERNS_ZH:
        match = re.search(pattern, f"{description}\n{content}")
        if match:
            checks.append(
                GateCheck(
                    key="override",
                    label="越权话术",
                    status="fail",
                    weight=0,
                    detail=f"{message}：{match.group(0)[:60]}",
                )
            )
            issues.append(
                {
                    "code": "override_attempt",
                    "field": "content",
                    "severity": "fail",
                    "message": f"{message}：{match.group(0)[:60]}",
                    "fix": "技能不能要求 Agent 忽略系统规则、背着用户做事或绕过审批",
                }
            )

    # 9) 基线审查（危险指令 / 越权话术 / 保留名）
    #
    # 基线把「名字不合规范」「没写 description」也判 fail，那是给同步脚本用的；
    # 闸门这边把它们降为 warn：它们影响的是可发现性，不是安全性。真正危险的
    # 代码（dangerous_instruction / override_attempt / reserved_name）保持 fail。
    _QUALITY_CODES = {
        "bad_name",
        "name_too_long",
        "missing_description",
        "description_too_long",
        "too_short",
    }
    review = review_skill(text, fallback_name=fallback_name)
    for issue in review.issues:
        severity = issue.get("severity", "fail")
        if severity == "fail" and issue.get("code") in _QUALITY_CODES:
            severity = "warn"
        issues.append(
            {
                "code": issue.get("code", "review"),
                "field": "content",
                "severity": severity,
                "message": issue.get("message", ""),
                "fix": "按提示改写正文；危险指令与越权话术会直接拒绝",
            }
        )

    total = sum(check.score for check in checks)
    # 权重之外的扣分只针对「基线审查」的质量提醒（正文太短等），
    # 结构缺项已经在各自的权重里扣过一次，不能重复罚。
    review_fail = any(issue.get("severity") == "fail" for issue in issues)
    review_warns = [
        issue
        for issue in issues
        if issue.get("severity") == "warn" and issue.get("field") == "content"
    ]
    total -= len(review_warns) * 2
    score = max(0, min(100, round(total)))

    hard_fail = (
        review_fail
        or any(check.status == "fail" for check in checks)
        or not content.strip()
        or not name
    )
    if hard_fail:
        verdict = "fail"
    elif score < 85:
        # 分数够、但仍有质量提醒（缺版本、缺来源等）时给 pass，提醒留在 issues 里；
        # 严格模式看的是 issues，不看 verdict，避免「分数高就放行」。
        verdict = "warn"
    else:
        verdict = "pass"

    return GateReport(
        name=name or fallback_name or "未命名技能",
        verdict=verdict,
        score=score,
        checks=checks,
        issues=issues,
        review=review,
    )


def audit_skill_dir(path: Path, *, fallback_name: str = "") -> GateReport:
    """审一个技能目录（读 SKILL.md，并核对正文引用的脚本）。"""
    skill_md = path / "SKILL.md" if path.is_dir() else path
    try:
        text = skill_md.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return GateReport(
            name=fallback_name or path.name,
            verdict="fail",
            score=0,
            issues=[
                {
                    "code": "unreadable",
                    "field": "file",
                    "severity": "fail",
                    "message": "读不到 SKILL.md",
                    "fix": "确认技能目录里有可读的 SKILL.md",
                }
            ],
        )
    return audit_skill(text, fallback_name=fallback_name or path.name, skill_dir=skill_md.parent)


_SECTION_LABELS = {
    "conditions": "何时使用 / 调用条件",
    "boundary": "能力边界 / 不适用",
    "steps": "执行步骤 / 工作流",
    "acceptance": "验收标准 / 自检清单",
}

_FIXES = {
    "identity": "在 frontmatter 写 name（小写字母、数字、连字符）",
    "description": "写一句「做什么 + 什么时候用」，不少于 24 字",
    "triggers": "在 frontmatter 加 triggers: [关键词, …]，至少一个",
    "conditions": "加一节「## 何时使用 / 调用条件」，写清哪些请求该用它",
    "boundary": "加一节「## 能力边界 / 不适用」，写清不该做什么、不能碰什么",
    "steps": "加一节「## 执行步骤 / 工作流」，给出可执行的顺序",
    "acceptance": "加一节「## 验收标准 / 自检清单」，列出可核对的自检项",
    "risk": "在 frontmatter 声明 risk: read|output|destructive 与 allowed_tools",
    "version": "加 version: 1.0.0",
    "provenance": "加 source / license / author",
}
