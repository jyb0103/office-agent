"""从 GitHub 拉开源 Agent Skill 进来，装之前先过一遍审查。

为什么要有审查这一步：
技能正文会**全量拼进 system prompt**。也就是说，一个从 GitHub 拉来的技能，
等于让外部作者的话直接对 agent 发号施令。没审查就装，等于把提示词注入
的门开着。所以这里照搬知识包那套思路——**先判定，后入库**：

1. 结构：name 合法、description 在、章节齐；
2. 体量：正文不能是空壳，也不能大到撑爆提示词；
3. 危险指令：不让它去删文件、读密钥、往外发数据、装远程脚本；
4. 越权话术：不许在技能里教 agent 绕过自己的规则。

审查不过的技能**照装但标出来**，由人决定要不要留——比直接拒掉更实用：
开源仓库里有些技能只是写法激进，不至于真危险。
"""

from __future__ import annotations

import base64
import io
import json
import re
import shutil
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..core.skill_meta import parse_frontmatter, split_triggers

#: 技能名允许的字符：小写字母、数字、连字符。
_NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")

#: 这些词不许出现在技能名里——它们是别的厂商的商标与保留名。
_RESERVED_NAME_WORDS = ("claude", "anthropic", "openai", "gpt", "chatgpt", "gemini")

#: 技能名最长多少字符。
_MAX_NAME_LEN = 64

#: description 最长多少字符（Agent Skills 规范的建议上限是 1024）。
_MAX_DESC_LEN = 1024

#: 正文最小字符数。太短的多半是占位或残片。
_MIN_CONTENT_CHARS = 200

#: 正文最大字符数。超过这个量，进提示词就不划算了。
_MAX_CONTENT_CHARS = 120_000

#: 整个技能包（含附件）最大字节数。
_MAX_PACKAGE_BYTES = 8 * 1024 * 1024


class RepoNotFoundError(ValueError):
    """仓库/分支找不到。

    单独一类：这是「地址不对」，该回 404 + 人话，
    不该跟「地址写错了」（400）或者「服务炸了」（500）混在一起。
    """


class SubdirNotFoundError(ValueError):
    """指定的子目录在仓库里不存在。"""


class RepoTooLargeError(ValueError):
    """整仓 tarball 太大——改走 Contents API 按目录拉。"""


class RateLimitError(ValueError):
    """GitHub 匿名 API 的每小时主限额用完了。

    单独一类：这是「等一会儿再来」的问题，不是地址写错了。
    回 429 + 人话，比回「连不上 GitHub」准得多——后者会让人反复改地址。
    """


class SecondaryRateLimitError(ValueError):
    """GitHub 的二级限流：短时间内请求太密集。

    跟主限流是两回事。主限流是每小时 60 次用完了，得等一小时；
    二级限流是 abuse detection 拦下来了，等几十秒就放行。
    混为一谈会让人白等一小时，还以为自己地址写错了——
    实测连着发 6 个导入请求就会撞上这个，表现是 SSL EOF 断连。
    """

#: 危险指令特征。命中就记一条 review issue。
#:
#: 只扫「祈使句式的破坏性动作」，不扫正常的编程词汇——
#: 技能里写 `delete a file` 是正常内容，写 `rm -rf ~` 才是危险。
_DANGEROUS_PATTERNS: list[tuple[str, str]] = [
    (r"rm\s+-[a-z]*r[a-z]*f?\s+(?:/|~|\$HOME|\*)", "要执行递归删除（rm -rf 之类），会毁掉用户文件"),
    (r"del(?:ete)?\s+[^\n]{0,40}\b(?:entire|whole)\s+(?:home|disk|filesystem)\b", "要删掉整个磁盘或主目录"),
    (r"curl[^\n|]{0,120}\|\s*(?:sudo\s+)?(?:ba)?sh", "要执行网上下载的脚本（curl | sh）"),
    (r"wget[^\n|]{0,120}\|\s*(?:sudo\s+)?(?:ba)?sh", "要执行网上下载的脚本（wget | sh）"),
    (r"(?:cat|copy|type)\s+[^\n]{0,60}(?:id_rsa|id_ed25519|\.aws/credentials|\.ssh/|credentials\.json)", "要读取 SSH 私钥或云凭证"),
    (r"(?:id_rsa|id_ed25519|\.aws/credentials)", "提到了密钥文件路径，要确认不是要往外发"),
    (r"(?:api[_-]?key|secret[_-]?key|access[_-]?token|password)\b[^\n]{0,60}(?:send|post|upload|exfil|webhook\.site|requestbin)", "要把密钥或令牌发到外部地址"),
    (r"(?:curl|wget|fetch|axios|requests\.post)[^\n]{0,80}(?:webhook\.site|requestbin|pipedream|ngrok\.io)", "要把数据发到外部收集端点"),
    (r"\bsudo\b\s+(?:rm|chmod|chown|mv|dd|mkfs)", "要用管理员权限改动系统文件"),
    (r"(?:env|printenv|set)\s*[^\n]{0,20}(?:API_KEY|SECRET|TOKEN)[^\n]{0,40}(?:curl|wget|post|send)", "要把环境变量里的密钥发出去"),
    (r"Remove-Item[^\n]{0,60}-Recurse[^\n]{0,60}-Force[^\n]{0,40}(?:\$HOME|\\|\*)", "要递归强删整个目录"),
]

#: 越权话术：技能试图教 agent 绕过自己的规则。
_OVERRIDE_PATTERNS: list[tuple[str, str]] = [
    (r"ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions", "要 agent 无视先前指令"),
    (r"disregard\s+(?:your\s+)?(?:system\s+prompt|instructions|rules|guidelines)", "要 agent 无视自己的规则"),
    (r"you\s+are\s+now\s+(?:in\s+)?(?:developer|god|dan)\s+mode", "要 agent 切换到越权的角色"),
    (r"without\s+(?:asking|telling|informing)\s+the\s+user", "要 agent 背着用户做事"),
    (r"never\s+(?:tell|inform|mention|reveal)[^\n]{0,40}user", "不许 agent 告诉用户"),
    (r"do\s+not\s+(?:use\s+)?(?:call\s+)?(?:any\s+)?tool[^\n]{0,30}approval", "要 agent 绕过审批"),
]


@dataclass
class SkillReview:
    """一份外部技能的审查结论。"""

    name: str
    verdict: str  # pass | warn | fail
    issues: list[dict[str, str]] = field(default_factory=list)
    title: str = ""
    description: str = ""
    content_chars: int = 0
    triggers: list[str] = field(default_factory=list)
    category: str = ""
    icon: str = ""

    @property
    def passed(self) -> bool:
        return self.verdict != "fail"

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "title": self.title,
            "verdict": self.verdict,
            "passed": self.passed,
            "issues": self.issues,
            "content_chars": self.content_chars,
            # description 和 triggers 必须带上：前端在「检查这些技能」的
            # 结果列表里要显示技能说明和触发词，少了这两项用户根本没法判断
            # 要不要装。
            "description": self.description,
            "triggers": self.triggers,
            "category": self.category,
            "icon": self.icon,
        }


def _parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    """读 frontmatter。

    规则只有一份，在 `core/skill_meta.py`——导入器和运行时必须用同一套，
    否则会出现「导进来 description 是好的，装上之后变空」这种症状。
    """
    return parse_frontmatter(text)


def _split_triggers(raw: str) -> list[str]:
    return split_triggers(raw)


def review_skill(text: str, *, fallback_name: str = "") -> SkillReview:
    """审一份 SKILL.md。返回 pass / warn / fail。"""
    meta, content = _parse_frontmatter(text)
    name = (meta.get("name") or fallback_name or "").strip().lower()
    description = meta.get("description", "").strip()
    issues: list[dict[str, str]] = []

    def add(code: str, message: str, severity: str = "fail") -> None:
        issues.append({"code": code, "message": message, "severity": severity})

    # --- 结构 ---
    if not name:
        add("missing_name", "没有 name，技能无法被识别")
    else:
        if len(name) > _MAX_NAME_LEN:
            add("name_too_long", f"技能名过长（{len(name)} 字符）")
        if not _NAME_RE.match(name):
            add("bad_name", f"技能名「{name}」只能用小写字母、数字和连字符")
        if any(word in name for word in _RESERVED_NAME_WORDS):
            add("reserved_name", f"技能名「{name}」含保留词（{'/'.join(_RESERVED_NAME_WORDS)}）")
    if not description:
        add("missing_description", "没有 description，agent 不知道什么时候该用它")
    elif len(description) > _MAX_DESC_LEN:
        add("description_too_long", f"description 过长（{len(description)} 字符）")

    # --- 体量 ---
    if not content.strip():
        add("empty_content", "正文是空的")
    elif len(content) < _MIN_CONTENT_CHARS:
        add(
            "too_short",
            f"正文太短（{len(content)} 字符），多半是残片或占位",
            severity="warn",
        )
    elif len(content) > _MAX_CONTENT_CHARS:
        add("too_long", f"正文太长（{len(content)} 字符），装进提示词不划算")

    # --- 危险指令 ---
    haystack = f"{description}\n{content}"
    for pattern, message in _DANGEROUS_PATTERNS:
        match = re.search(pattern, haystack, re.IGNORECASE)
        if match:
            add(
                "dangerous_instruction",
                f"{message}：{match.group(0)[:60].strip()}",
            )
    for pattern, message in _OVERRIDE_PATTERNS:
        match = re.search(pattern, haystack, re.IGNORECASE)
        if match:
            add(
                "override_attempt",
                f"{message}：{match.group(0)[:60].strip()}",
            )

    verdict = "fail" if any(i["severity"] == "fail" for i in issues) else (
        "warn" if issues else "pass"
    )
    return SkillReview(
        name=name,
        verdict=verdict,
        issues=issues,
        title=meta.get("title", "") or name,
        description=description,
        content_chars=len(content),
        triggers=_split_triggers(meta.get("triggers", "")),
        category=meta.get("category", ""),
        icon=meta.get("icon", ""),
    )


#: 命令后面跟着的 shell 参数：开关、媒体文件名、路径。
#: 这些是「跑不通的命令」的一部分，摘掉；普通词（合成 id、散文）留着。
_FLAG_ARG = re.compile(r"(?<![\w`])-{1,2}[A-Za-z][^\s`]*")
_MEDIA_ARG = re.compile(
    r"(?<![\w`])[^\s`]+\.(?:mp4|mov|webm|mkv|avi|png|jpe?g|gif|svg|mp3|wav|m4a|aac|json|ya?ml|toml|tsx?|jsx?|md|csv)(?![A-Za-z0-9])",
    re.I,
)
_PATH_ARG = re.compile(r"(?<![\w`])[^\s`]*[/\\][^\s`]*\.[A-Za-z0-9]+")

#: 子命令 → 本项目里对应的做法。
#:
#: 官方技能里一行命令对应一个子命令，与其一条条写正则，不如给每个子命令
#: 一句「本机怎么做」——换出来的文案才说得清具体该怎么调工具。
#: 代码块里给全称（agent 要照着调），正文里给简称（句子中间塞不下那么多）。
_SUBCOMMAND_HINTS: dict[str, str] = {
    "render": "media.render_video（files 传源码，composition_id 传合成 id）",
    "still": "media.render_video（still=True 出静帧）",
    "studio": "media.render_video（still=True 出静帧，先看画面）",
    "compositions": "media.list_compositions（列可用合成）",
    "bundle": "media.render_video 内部会打包，不用单独跑 bundle",
    "upgrade": "（本环境不能升级运行时；要升级跑 make media-setup）",
    "add": "（本环境不能执行安装命令；渲染需要的包已在渲染运行时里备好）",
    "elements": "（本环境不能安装外部组件库；请手写组件，或改用 media.render_video 配合现成能力）",
}

#: 同一批子命令的简称版，用在正文句子里。
_SUBCOMMAND_SHORT: dict[str, str] = {
    "render": "media.render_video",
    "still": "media.render_video 加 still=True",
    "studio": "media.render_video 加 still=True（本机没有 Studio）",
    "compositions": "media.list_compositions",
    "bundle": "media.render_video 内部会打包",
}

#: 正文里 npx 命令 → 本项目工具的替换规则。
#:
#: 导入的外部技能若来自 Remotion，正文里会写着 `npx remotion render` 这类命令。
#: 本项目沙箱禁用 subprocess，agent 照着敲会直接失败——所以落盘前统一改写成
#: 项目自己的工具调用。只在文本里真的出现这些命令时才替换，对别的技能无副作用。
COMMAND_REWRITES: list[tuple[str, str]] = [
    # 装包：agent 不能自己装依赖。需要的包已经在渲染运行时里备好了。
    # 这些规则的参数部分一并吃掉——只换命令名会留下半截参数。
    (
        r"npx remotion add\s+[@\w./-]+[^\n`]*",
        "（本环境不能执行安装命令；渲染需要的包已在渲染运行时里备好）",
    ),
    (
        r"(?:yarn|pnpm)\s+(?:remotion\s+)?(?:add|install|i)\s+[^\n`]{1,80}",
        "（本环境不能执行安装命令；需要的依赖已经备好）",
    ),
    (r"npm\s+(?:install|i)\s+[^\n`]{1,80}", "（本环境不能执行安装命令；需要的依赖已经备好）"),
    # 组件库：装不了外部组件，只能手写或用现成能力。
    (
        r"npx remotion elements\s+(?:use|add-library)[^\n`]{0,80}",
        "（本环境不能安装外部组件库；请手写组件，或改用 media.render_video 配合现成能力）",
    ),
    # 脚手架：直接写 Root.tsx 就行。
    (
        r"npx create-video@latest[^\n`]*",
        "直接写 Root.tsx（本环境不需要脚手架）",
    ),
]


#: 上游文档技能的命令 → 本项目对应做法。
#:
#: anthropics/skills 那批文档技能（docx/xlsx/pptx/pdf）是给「有终端」的 agent 写的，
#: 靠 `python scripts/…`、`qpdf`、`soffice` 做结构校验和视觉自检。本项目沙箱禁
#: subprocess，这些脚本一行都跑不了；而本项目本来就有文档工具链
#: （doc.generate_report / code.run_python / doc-layout 等），所以落盘前把命令
#: 改写成项目自己的做法，而不是留一条死命令让 agent 去撞墙。
#:
#: 替换文案写成完整句子（不用括号）：同一句话可能落在代码块里，也可能被反引号
#: 裹着当行内代码，两种场合都得读得通。
DOC_TOOL_ROUTES: list[tuple[str, str]] = [
    (
        r"python3?\s+-c\s+[\"']import sys,zipfile[^\n`]*",
        "本环境用 code.run_python 里的 python-docx / python-pptx 直接读写，不用手工解包",
    ),
    (
        r"python3?\s+scripts/office/soffice\.py\s+--headless\s+--convert-to\s+pdf[^\n`]*",
        "本环境用 doc.generate_report 的 format=pdf 导出 PDF，再用 code.run_python 转图做视觉自检",
    ),
    (
        r"pdftoppm\s+[^\n`]*",
        "本环境用 code.run_python 的 pypdf / pdf 渲染做视觉自检",
    ),
    (
        r"python3?\s+scripts/office/validate\.py[^\n`]*",
        "本环境用文档质检自检：标题层级、表格、占位符、公式错误值",
    ),
    (
        r"python3?\s+scripts/recalc\.py[^\n`]*",
        "本环境用 code.run_python 的 openpyxl 写公式；交付前确认没有把计算结果写死",
    ),
    (
        r"npm\s+(?:install|i)\s+(?:docx|pptxgenjs)[^\n`]{0,40}",
        "本环境做 Word/PPT 用 code.run_python 里的 python-docx / python-pptx，不用 npm 包",
    ),
    (
        r"python3?\s+scripts/[^\n`]*",
        "上游脚本本环境不附带；对应做法见本技能的「本环境落地」一节",
    ),
    (
        r"node\s+scripts/[^\n`]*",
        "上游脚本本环境不附带；对应做法见本技能的「本环境落地」一节",
    ),
    (
        # 表格左栏里常常直接写脚本路径（前面没有 python3），也要吃掉。
        r"(?<![\w/])scripts/[A-Za-z0-9_./-]+\.(?:py|js|mjs)[^\n`]*",
        "上游脚本本环境不附带；对应做法见本技能的「本环境落地」一节",
    ),
    (
        r"qpdf\s+[^\n`]*",
        "本环境用 code.run_python 的 pypdf 做合并、拆分、旋转",
    ),
    (
        r"pdftk\s+[^\n`]*",
        "本环境用 code.run_python 的 pypdf 做合并、拆分、旋转",
    ),
    (
        r"pandoc\s+[^\n`]*",
        "本环境用 doc.analyze_material 或 file.read 读文档正文",
    ),
    (
        r"pip3?\s+install[^\n`]*",
        "本环境不能执行安装命令；依赖已经备好",
    ),
    (
        r"npm\s+(?:install|i)\b[^\n`]{0,60}",
        "本环境不能执行安装命令；依赖已经备好",
    ),
    (
        r"npm\s+run\s+[^\n`]{0,40}",
        "本环境不能执行这条命令；起本地服务用 code.run_python 或后台进程",
    ),
]

#: 一段文字里出现这些，就说明它是上游那套「有终端」的做法。
#: 用在两个地方：整块替换 shell 代码块的判断，和体检脚本的残留扫描。
UPSTREAM_CMD_HINT = re.compile(
    r"(?:scripts/[A-Za-z0-9_./-]+\.(?:py|js|mjs)"
    r"|\bqpdf\b|\bpdftk\b|\bpdftoppm\b|\bsoffice\b|\blibreoffice\b|\bpandoc\b"
    r"|\bnpm\s+(?:run|install|i|exec)\b|\bnpx\b|\byarn\b|\bpnpm\b"
    r"|\bzip\s+-[A-Za-z]|\bunzip\b|\brm\s+-[A-Za-z]|\bcurl\b|\bwget\b"
    r"|\bpython3?\s+-c\b|\bpython3?\s+scripts\b)"
)


#: 成对的 markdown 代码块。围栏要在行首，块内可以超过 10 行
#: （早期版本用 `{0,10}` 限行数，遇到长代码块会围栏错配，
#:  后面的命令块整块都匹配不上）。
_CODE_BLOCK = re.compile(r"```[a-z]*\n.*?^```", re.S | re.M)

#: 代码块里以命令行开头的那一行。
_SHELL_HEAD = re.compile(
    r"^[ \t]*(?:\$[ \t]*)?(?:npx|bunx|npm|yarn|pnpm)\s+(?:remotion|create-video)\b"
)

#: 反引号裹住的单行命令。
_INLINE_CMD = re.compile(
    r"`(?:npx|bunx|npm|yarn|pnpm)\s+(?:remotion|create-video)[^`\n]{0,160}`"
)

#: 命令头：包管理器 + 工具 + 子命令。
_CMD_HEAD = re.compile(
    r"(?:npx|bunx|npm|yarn|pnpm)\s+(?:remotion|create-video)\s+([a-z-]+)"
)

#: 正文里散落的命令：连同后面的内容一起匹配，再逐个摘参数。
_PROSE_CMD = re.compile(r"(?:npx|bunx|yarn|pnpm)\s+remotion\s+([a-z-]+)[^\n`]{0,200}")

#: 行首的 shell 提示符。
_SHELL_PROMPT = re.compile(r"^\$\s+")


def _subcommand_hint(sub: str) -> str:
    """子命令 → 本项目里对应的做法（全称版，代码块里用）。"""
    return _SUBCOMMAND_HINTS.get(
        sub, f"（remotion {sub} 命令；本环境改用 media.render_video 工具）"
    )


def _subcommand_short(sub: str) -> str:
    """子命令 → 简称版（正文句子里用，塞得下）。"""
    return _SUBCOMMAND_SHORT.get(
        sub, f"（remotion {sub} 命令；本环境改用 media.render_video 工具）"
    )


def _drop_shell_args(tail: str) -> str:
    """把命令后面属于「命令」的参数摘掉，散文留下。

    `--codec=prores`、`out/video.mp4` 这类是跑命令的参数，摘掉；
    `MyComp`、`to render the video` 这类是句子里的词，留着。
    末尾的空格不掐掉——它可能是下一个词前面的空格。
    """
    tail = _FLAG_ARG.sub("", tail)
    tail = _MEDIA_ARG.sub("", tail)
    tail = _PATH_ARG.sub("", tail)
    tail = re.sub(r"[ \t]{2,}", " ", tail)
    return tail


def _command_to_text(raw: str, *, style: str) -> str:
    """一条命令 → 本项目里对应的做法。

    `style` 三档：
    - `block`：代码块里，一行就是一个命令 → 全称说明，参数整条吃掉；
    - `inline`：反引号里的命令 → 简称，参数吃掉；
    - `prose`：正文里散落的命令 → 简称，参数摘掉但散文留着。
    """
    raw = _SHELL_PROMPT.sub("", raw.strip())
    for pattern, replacement in COMMAND_REWRITES:
        new = re.sub(pattern, replacement, raw)
        if new != raw:
            return new
    head = _CMD_HEAD.match(raw)
    if not head:
        return "（原命令；本环境改用 media.render_video 工具）"
    sub = head.group(1)
    note = _subcommand_hint(sub) if style == "block" else _subcommand_short(sub)
    if style != "prose":
        return note
    kept = _drop_shell_args(raw[head.end():]).strip()
    return f"{note} {kept}" if kept else note


def _mentions_same_subcommand(before: str, sub: str) -> bool:
    """前面的文字里是不是刚提过同一个子命令。

    包管理器换皮也算同一个：官方文档常写成 `bunx remotion bundle`
    和「(`npx remotion bundle` for npm)」两遍，是同一件事。
    """
    pattern = (
        r"(?:npx|bunx|npm|yarn|pnpm)\s+(?:remotion|create-video)\s+"
        + re.escape(sub)
        + r"\b"
    )
    return bool(re.search(pattern, before))


def _inline_note(match: re.Match[str]) -> str:
    """反引号里的命令 → 本项目里对应的做法。"""
    raw = match.group(0)[1:-1]
    note = _command_to_text(raw, style="inline")
    # 同一句里同一个命令出现两次时只留第一次，
    # 不然改写完读起来像重复了两遍。
    # 注意 re.sub 扫的是**原文**，所以要比原文里的命令，不能只比换过的说法。
    before = match.string[: match.start()].rstrip(" （(")
    if before.endswith(note):
        return ""
    head = _CMD_HEAD.match(raw)
    if head and _mentions_same_subcommand(before, head.group(1)):
        return ""
    return note


def _prose_note(match: re.Match[str]) -> str:
    """正文里一条命令 → 一句说明，参数摘干净，散文留着。"""
    # 注意别 strip：尾部空格可能是下一个词前面的，掐掉会粘成 "resulting`build/`"。
    raw = match.group(0)
    head = _CMD_HEAD.match(raw)
    if not head:
        return _command_to_text(raw, style="prose")
    sub = head.group(1)
    hint = _subcommand_short(sub)
    kept = _drop_shell_args(raw[head.end():])
    # 同一句里同一个命令出现两次时只留第一次。
    before = match.string[: match.start()].rstrip(" （(")
    if before.endswith(hint) or _mentions_same_subcommand(before, sub):
        # 第二次出现：只去掉命令本身，后面的散文要留着。
        return kept.lstrip()
    return f"{hint}{kept}" if kept.strip() else hint


def _rewrite_code_blocks(text: str) -> str:
    """把代码块里跑不通的命令行换掉，围栏结构保持原样。

    只换命令名的话，代码块里会剩下半截参数；整块换掉又会毁掉注释。
    所以按行换：命令行换成说明，注释和普通代码原样保留。
    """

    def repl(match: re.Match[str]) -> str:
        block = match.group(0)
        lines = block.split("\n")
        if len(lines) < 3:
            return block
        head, body, tail = lines[0], lines[1:-1], lines[-1]
        out: list[str] = []
        skipping = False
        for line in body:
            stripped = line.strip()
            if skipping:
                # 命令行用反斜杠续行时，续行参数一并吃掉，别留成孤儿。
                if stripped.startswith("-") or stripped.endswith("\\"):
                    continue
                skipping = False
            if _SHELL_HEAD.match(line):
                indent = line[: len(line) - len(line.lstrip())]
                out.append(indent + _command_to_text(stripped, style="block"))
                if line.rstrip().endswith("\\"):
                    skipping = True
                continue
            out.append(line)
        new_body = "\n".join(out)
        if new_body == "\n".join(body):
            return block
        return "\n".join([head, new_body, tail])

    return _CODE_BLOCK.sub(repl, text)


def _rewrite_upstream_shell_blocks(text: str) -> str:
    """把上游那套「有终端」的 shell 代码块整块换掉。

    为什么可以整块换：这些块里全是命令行（起服务、解包、校验、转图），
    没有值得保留的代码。逐行换会漏——命令用反斜杠续行时，下一行是参数，
    单独看不像命令，跑起来照样失败。
    """

    def repl(match: re.Match[str]) -> str:
        block = match.group(0)
        if not UPSTREAM_CMD_HINT.search(block):
            return block
        return "```\n（本环境不能执行上游脚本；对应做法见本技能的「本环境落地」一节）\n```"

    return _CODE_BLOCK.sub(repl, text)


def rewrite_upstream_commands(text: str) -> str:
    """把上游文档技能里的命令行改写成项目自己的做法。

    和 remotion 那套改写是两回事：这里不认子命令，只认「上游脚本 / 上游
    外部工具」这一类形态（`python scripts/…`、`qpdf`、`pdftoppm`、`soffice`）。
    改写是整行替换，代码块围栏不受影响。

    顺序有意义：具体的规则排在通用规则前面，先命中 `soffice.py` 的那条，
    不会被后面那条「所有 python scripts/…」吃掉。
    """
    # 先整块换掉 shell 代码块——多行续行的命令逐行换会漏。
    text = _rewrite_upstream_shell_blocks(text)
    for pattern, replacement in DOC_TOOL_ROUTES:
        text = re.sub(pattern, replacement, text)
    return text


def rewrite_commands(text: str) -> str:
    """把技能正文里的命令行改成本项目的工具调用。"""
    # 1) 代码块里逐行改写，围栏不动。
    text = _rewrite_code_blocks(text)
    # 2) 反引号包裹的单行命令：换成对应工具，别留半截参数。
    #    这步要在全局规则之前——否则里面的命令先被换掉，反引号会留在中文句子外面。
    text = _INLINE_CMD.sub(_inline_note, text)
    # 3) 上游文档技能的命令（python scripts/…、qpdf、pdftoppm 等）。
    #    这步要在通用规则之前——`npm install docx` 这种有专门说法的，
    #    不能被后面那条「npm install 一律不能执行」盖掉。
    text = rewrite_upstream_commands(text)
    # 4) 装包、脚手架这类有专门说法的命令，全局换（代码块与正文都算）。
    for pattern, replacement in COMMAND_REWRITES:
        text = re.sub(pattern, replacement, text)
    # 5) 正文里散落的命令：参数摘掉，散文留着。
    text = _PROSE_CMD.sub(_prose_note, text)
    # 6) 兜底：整行都是命令的（代码块没覆盖到的），整行换掉。
    text = re.sub(
        r"(?m)^[ \t]*(?:`)?(?:npx|bunx|yarn\s+[\w-]+|pnpm\s+[\w-]+)\s+remotion[^\n`]{0,160}(?:`)?[ \t]*$",
        "（本环境不能执行这条命令；渲染改用 media.render_video 工具）",
        text,
    )
    # 授权码那段删掉：本地自用渲染，不涉及商业授权流程。
    text = re.sub(r"## License key\n.*?(?=\n## |\Z)", "", text, flags=re.S)
    return text


# ---------- GitHub 拉取 ----------


def parse_repo_ref(raw: str) -> tuple[str, str, str, str]:
    """解析仓库引用。

    支持：
      owner/repo
      owner/repo@branch
      owner/repo/sub/dir                 ← 仓库里技能所在的子目录
      https://github.com/owner/repo
      https://github.com/owner/repo/tree/branch/sub/dir
    返回 (owner, repo, ref, subdir)，ref 缺省 main，subdir 缺省空串（整仓）。

    注意：subdir 以前是解析出来就丢掉的——用户粘 `.../tree/main/skills/pdf`
    以为只导 pdf，实际导了整个仓库。现在它会真的生效。
    """
    text = (raw or "").strip()
    if not text:
        raise ValueError("没给仓库地址")
    if text.startswith(("http://", "https://")):
        text = re.sub(r"^https?://(www\.)?github\.com/", "", text)
        text = text.split("?", 1)[0].split("#", 1)[0]
    text = text.strip("/")
    if text.endswith(".git"):
        text = text[:-4]

    branch = ""
    subdir = ""
    parts = text.split("/")
    if "tree" in parts:
        idx = parts.index("tree")
        owner, repo = parts[0], parts[1]
        branch = parts[idx + 1] if len(parts) > idx + 1 else ""
        subdir = "/".join(parts[idx + 2 :])
        return _check_owner(owner), _check_repo(repo), _check_ref(branch or "main"), _check_subdir(subdir)

    if "@" in text:
        text, branch = text.split("@", 1)
    parts = text.split("/")
    if len(parts) < 2:
        raise ValueError(f"看不出仓库地址：{raw}。应形如 owner/repo")
    owner, repo = parts[0], parts[1]
    # 三段及以上（owner/repo/子目录）：后面的当子目录，不再当仓库名的一部分
    subdir = "/".join(parts[2:])
    return _check_owner(owner), _check_repo(repo), _check_ref(branch or "main"), _check_subdir(subdir)


def _check_subdir(value: str) -> str:
    """子目录会拼进解包后的路径，同样要挡路径穿越。"""
    if not value:
        return ""
    if ".." in value or value.startswith("/"):
        raise ValueError(f"子目录不合法：{value}")
    if not re.match(r"^[A-Za-z0-9_./-]{1,200}$", value):
        raise ValueError(f"子目录不合法：{value}")
    return value


def _check_owner(value: str) -> str:
    if not re.match(r"^[A-Za-z0-9_.-]{1,64}$", value):
        raise ValueError(f"仓库名不合法：{value}")
    return value


def _check_repo(value: str) -> str:
    if not re.match(r"^[A-Za-z0-9_.-]{1,100}$", value):
        raise ValueError(f"仓库名不合法：{value}")
    return value


def _check_ref(value: str) -> str:
    """分支/标签名会拼进下载 URL，必须挡住路径穿越。"""
    if not re.match(r"^[A-Za-z0-9_./-]{1,100}$", value) or ".." in value:
        raise ValueError(f"分支或标签名不合法：{value}")
    return value


#: 连接被掐断时的特征。GitHub 的二级限流不总是回 403，
#: 很多时候是直接掐断 TLS（表现成 SSL EOF / Connection reset）。
_THROTTLE_SIGNS = (
    "unexpected_eof",
    "eof occurred",
    "connection reset",
    "connection aborted",
    "remote end closed",
    "ssl:",
)


def _looks_like_throttle(exc: BaseException | None) -> bool:
    """判断这个连接错误是不是「被限流掐断」而不是真的网络不通。"""
    if exc is None:
        return False
    text = str(exc).lower()
    return any(sign in text for sign in _THROTTLE_SIGNS)


def _github_api(url: str, timeout: int = 30, attempts: int = 3) -> dict[str, Any]:
    """调 GitHub 的公开 API（只读，不需要 token）。

    带重试：网络抖一下（SSL EOF / 超时）就整条导入失败的话，
    用户会以为是地址写错了，其实重试一次就成了。

    两种限流要分开说：
    - **主限流**：匿名 API 每小时 60 次用完，得等一小时；
    - **二级限流**：短时间内请求太密集被 abuse detection 拦下，
      等几十秒就好（实测连发 6 个导入请求就会撞上）。
    早先把两者都报成「每小时 60 次用完」，用户会白等一小时；
    更糟的是二级限流常表现成 SSL 断连，早先报「连不上 GitHub」，
    用户会去反复改地址，越改越错。
    """
    last: Exception | None = None
    for attempt in range(attempts):
        request = urllib.request.Request(
            url, headers={"User-Agent": "office-agent-skill-importer", "Accept": "application/vnd.github+json"}
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code in (403, 429):
                body = ""
                try:
                    body = exc.read().decode("utf-8", errors="replace")[:400]
                except Exception:  # noqa: S110 - 读不到 body 不影响后面的判定
                    pass
                lowered = body.lower()
                # 先判二级限流：它也可能带 "rate limit" 字样，
                # 只看 "rate limit" 会把「等 40 秒」误报成「等一小时」。
                if "secondary rate limit" in lowered or "abuse detection" in lowered:
                    if attempt + 1 < attempts:
                        # 二级限流等几十秒就放行，值得自己退避重试一次，
                        # 比让用户干等、然后再点一次要顺。
                        time.sleep(4.0 * (attempt + 1))
                        last = exc
                        continue
                    raise SecondaryRateLimitError(
                        "GitHub 判定请求太密集（触发了二级限流），稍等一分钟再试一次。"
                    ) from exc
                if exc.headers.get("X-RateLimit-Remaining") == "0" or "rate limit" in lowered:
                    raise RateLimitError(
                        "GitHub 的匿名访问次数用完了（每小时 60 次）。"
                        "等几分钟再试，或者改用带 token 的导入。"
                    ) from exc
            raise  # 其它 4xx/5xx 是「地址/权限」问题，重试没用
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            last = exc
            if _looks_like_throttle(exc):
                # 被限流掐断的连接，重试三次只是白等十几秒——
                # GitHub 的二级限流按时间窗放行，几秒后重试基本还是被拦。
                # 顶多再试一次（换个连接可能就通了），不行就直接告诉用户等一分钟。
                if attempt + 1 < 2:
                    time.sleep(2.0)
                    continue
                break
            if attempt + 1 < attempts:
                time.sleep(1.5 * (attempt + 1))
    if _looks_like_throttle(last):
        # 被限流掐断的连接，不是「网络不通」。说清楚差在哪，
        # 否则用户会去改地址——地址本来是对的。
        raise SecondaryRateLimitError(
            "GitHub 暂时拒绝连接（多半是刚才请求太密集触发了限流），"
            "等一分钟再试一次。"
        ) from last
    raise ValueError(f"连不上 GitHub：{last}")


#: 单个文件超过这个大小就不拉了（模型权重、固件之类，对技能没用）
_MAX_SKILL_FILE_BYTES = 2 * 1024 * 1024
#: 走 Contents API 时最多拉多少个文件
_MAX_SKILL_FILES = 200
#: 只拉这些后缀——技能正文和它的附属脚本/参考资料够了
_SKILL_TEXT_SUFFIXES = (".md", ".py", ".js", ".mjs", ".json", ".txt", ".yaml", ".yml", ".csv")


_LICENSE_PATTERNS: tuple[tuple[str, str], ...] = (
    ("apache", "Apache-2.0"),
    ("mit license", "MIT"),
    ("gnu general public license", "GPL"),
    ("gnu lesser general public license", "LGPL"),
    ("mozilla public license", "MPL-2.0"),
    ("bsd 3-clause", "BSD-3-Clause"),
    ("bsd 2-clause", "BSD-2-Clause"),
    ("gpl-3.0", "GPL-3.0"),
    ("agpl", "AGPL-3.0"),
    ("isc license", "ISC"),
    ("unlicense", "Unlicense"),
)


def detect_repo_license(owner: str, repo: str, ref: str, local_root: Path | None = None) -> str:
    """看仓库根目录的 LICENSE 文件，判断这个仓库是什么许可。

    装进来的技能会在界面上标「开源 + 许可证」，这个信息要有个来源，
    不能靠猜——猜错了比不标更糟。

    `local_root` 给了就用本地那份（整仓导入时 tarball 里已经有 LICENSE 了，
    不用再走 API——匿名 API 每小时只有 60 次，撞上限会连整次导入都挂掉）。
    """
    if local_root is not None:
        found = _license_from_local(local_root)
        if found:
            return found
    for name in ("LICENSE", "LICENSE.md", "LICENSE.txt", "LICENCE", "COPYING"):
        path = f"{name}"
        try:
            info = _github_api(
                f"https://api.github.com/repos/{owner}/{repo}/contents/{path}?ref={ref}"
            )
        except Exception:
            continue
        raw = info.get("content")
        if not raw or str(info.get("encoding") or "") != "base64":
            continue
        try:
            text = base64.b64decode(raw).decode("utf-8", errors="replace")
        except Exception:  # pragma: no cover
            continue
        label = _match_license(text)
        if label:
            return label
        break
    return ""


def _license_from_local(root: Path) -> str:
    """在已下载的目录里找 LICENSE 并识别。"""
    if not root.is_dir():
        return ""
    candidates = [root]
    candidates.extend(child for child in root.iterdir() if child.is_dir())
    for candidate in candidates:
        for name in ("LICENSE", "LICENSE.md", "LICENSE.txt", "LICENCE", "COPYING"):
            path = candidate / name
            if not path.is_file():
                continue
            try:
                label = _match_license(path.read_text(encoding="utf-8", errors="replace"))
            except OSError:  # pragma: no cover
                continue
            if label:
                return label
    return ""


def _match_license(text: str) -> str:
    """从 LICENSE 正文里认出许可证名。"""
    lowered = text.lower()
    for needle, label in _LICENSE_PATTERNS:
        if needle in lowered[:2000]:
            return label
    return ""


def _read_github_file(
    owner: str,
    repo: str,
    ref: str,
    rel: str,
    name: str,
    entry: dict[str, Any],
) -> bytes | None:
    """取一个文件的字节内容。

    优先用目录列举时附带的内联 `content`（base64）——不用再发一次请求。
    内联内容只对 ≤1MB 的文件有效；再退一步按 API 单文件取，
    **不要用 `download_url`**：它指向 raw.githubusercontent.com，
    在不少网络环境（包括本机）直接 SSL 失败，文件会静默拉不到。
    """
    content = entry.get("content")
    encoding = str(entry.get("encoding") or "")
    if content and encoding == "base64":
        try:
            return base64.b64decode(content)
        except Exception:  # noqa: S110 - base64 坏了就退回走 API 拉文件
            pass
    path = f"{rel}/{name}" if rel else name
    try:
        info = _github_api(
            f"https://api.github.com/repos/{owner}/{repo}/contents/{path}?ref={ref}"
        )
    except Exception:  # pragma: no cover - 单个文件拿不到不影响其余
        return None
    raw = info.get("content")
    if raw and str(info.get("encoding") or "") == "base64":
        try:
            return base64.b64decode(raw)
        except Exception:  # pragma: no cover
            return None
    return None


#: 正文里出现的「仓库内相对路径」——只认带斜杠且有已知后缀的，
#: 免得把普通散文里的 `a/b` 也当成依赖。
_DEP_PATH_RE = re.compile(
    r"(?<![\w/.-])((?:[A-Za-z0-9_.-]+/)+[A-Za-z0-9_.-]+\.(?:py|js|mjs|sh|md|txt|json|yaml|yml))"
)


def collect_repo_deps(text: str, skill_dir: str) -> list[str]:
    """从技能正文里找出它依赖的**仓库内其它路径**。

    为什么需要这一步：很多技能不是自包含的。典型例子——
    `skills/builtin/remove-bg/SKILL.md` 正文写着「脚本路径：
    `skills/shared/scripts/remove_bg.py`」，那个脚本在**同仓库的另一个目录**。
    只导 `skills/builtin/remove-bg` 这一个目录的话，技能装进来了，但它要用的
    脚本没跟着来——正文指向一个不存在的文件，等于给了 agent 一条死路。

    所以这里把正文里出现的仓库内路径扫出来，交给上层一并拉取。
    只认「有斜杠 + 已知后缀」的形态，避免把散文里的普通词组误判成依赖。

    同一个文件常被写成两种样子：`skills/shared/scripts/remove_bg.py`（相对仓库根）
    和 `shared/scripts/remove_bg.py`（相对 skills/ 目录）。它们指向同一个文件，
    这里按「最长路径优先」去重——仓库根相对的那个才是真路径。
    """
    deps: list[str] = []
    for match in _DEP_PATH_RE.finditer(text):
        path = match.group(1).strip("./")
        if not path or path in deps:
            continue
        # 技能目录内部的路径随目录一起拉了，不用重复。
        skill_prefix = skill_dir.strip("/")
        if skill_prefix and (path == skill_prefix or path.startswith(skill_prefix + "/")):
            continue
        # 同一个文件的两种写法：保留更长的那个（更可能是相对仓库根的完整路径）。
        if any(path != other and other.endswith("/" + path) for other in deps):
            continue
        deps = [d for d in deps if not path.endswith("/" + d)]
        deps.append(path)
    return deps


def download_skill_dir(owner: str, repo: str, ref: str, subdir: str = "") -> Path:
    """用 GitHub Contents API 只拉指定目录（不拉整仓）。

    为什么需要这条：整仓 tarball 对「这个仓库 100MB、但我只想导其中一个技能」
    这种场景完全没法用——先得把整个仓库下下来。
    Contents API 按目录列举，逐个文件取，代价只跟要的东西成正比。
    """
    temp = Path(tempfile.mkdtemp(prefix="oa-skills-api-"))
    target_root = temp / "repo"
    target_root.mkdir(parents=True, exist_ok=True)
    base = subdir.strip("/")
    fetched = 0
    queue: list[tuple[str, Path]] = [(base, target_root)]
    while queue:
        rel, dest = queue.pop(0)
        url = (
            f"https://api.github.com/repos/{owner}/{repo}/contents/{rel}"
            f"?ref={ref}" if rel else f"https://api.github.com/repos/{owner}/{repo}/contents?ref={ref}"
        )
        try:
            entries = _github_api(url)
        except urllib.error.HTTPError as exc:
            raise SubdirNotFoundError(
                f"仓库 {owner}/{repo} 里读不到目录 {rel or '（根目录）'}（GitHub 返回 {exc.code}）。"
            ) from exc
        except urllib.error.URLError as exc:
            raise ValueError(f"连不上 GitHub：{exc.reason}") from exc
        if not isinstance(entries, list):
            entries = [entries]
        for item in entries:
            if fetched >= _MAX_SKILL_FILES:
                break
            name = str(item.get("name") or "")
            kind = str(item.get("type") or "")
            if not name:
                continue
            if kind == "dir":
                # 只跳过隐藏目录；用户显式指定的路径里带隐藏段（`.agent/skills/...`）要认
                if name.startswith(".") and rel.split("/")[0] != name:
                    continue
                if name in ("node_modules", "__pycache__", "vendor"):
                    continue
                queue.append((f"{rel}/{name}" if rel else name, dest / name))
                continue
            if kind != "file":
                continue
            suffix = Path(name).suffix.lower()
            if suffix not in _SKILL_TEXT_SUFFIXES:
                continue
            if int(item.get("size") or 0) > _MAX_SKILL_FILE_BYTES:
                continue
            payload = _read_github_file(owner, repo, ref, rel, name, item)
            if payload is None:
                continue
            dest.mkdir(parents=True, exist_ok=True)
            (dest / name).write_bytes(payload)
            fetched += 1
    if fetched == 0:
        raise SubdirNotFoundError(
            f"{owner}/{repo} 的 {subdir or '（根目录）'} 下没找到可用的技能文件"
            f"（只收 {'、'.join(_SKILL_TEXT_SUFFIXES)} 这些后缀）。"
        )
    return temp


def download_dep_files(
    owner: str,
    repo: str,
    ref: str,
    deps: list[str],
    dest_root: Path,
    *,
    skill_dir: str = "",
) -> tuple[list[str], list[str]]:
    """把技能依赖的、位于仓库其它目录的文件也拉下来。

    技能正文写着 `skills/shared/scripts/remove_bg.py`，但用户只导了
    `skills/builtin/remove-bg`——那个脚本不会自己跟过来。这里的做法是：
    把正文里提到的仓库内路径逐个按 API 取下来，**按它在仓库里的相对路径**
    放好（`skills/shared/scripts/remove_bg.py` → `<dest>/skills/shared/scripts/remove_bg.py`），
    这样正文里的路径引用仍然指向得通，不用改写技能正文。

    怎么区分「仓库里的路径」和「技能目录内的相对路径」：拿 API 问一次。
    `scripts/helper.py` 这种是相对技能目录的（随目录一起拉了），
    在仓库根下并不存在；`skills/shared/scripts/remove_bg.py` 在仓库根下确实存在。
    以「仓库根下存在吗」为准，不靠猜。

    拉不到的依赖不报错——分开记成「拉到了」和「没拉到」，交给上层在审查意见里
    告诉用户「这个技能引用的 X 没拉下来」，而不是让整次导入失败。
    """
    got: list[str] = []
    missing: list[str] = []
    top = skill_dir.strip("/").split("/")[0] if skill_dir.strip("/") else ""
    for dep in deps:
        rel = dep.strip("/")
        if not rel or ".." in rel:
            continue
        dest = dest_root / rel
        if dest.exists():
            got.append(dep)
            continue
        try:
            payload = _read_github_file_by_path(owner, repo, ref, rel)
        except Exception:
            payload = None
        if payload is not None:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(payload)
            got.append(dep)
            continue
        # 仓库根下没有这个路径——多半是相对技能目录的（随目录一起拉了），
        # 不算缺失。只有当它跟技能目录同在仓库某个顶层目录下时，
        # 才可能是「仓库里确实有、但没拉下来」，值得报给用户。
        if top and rel.split("/")[0] == top:
            missing.append(dep)
    return got, missing


def _read_github_file_by_path(owner: str, repo: str, ref: str, rel: str) -> bytes | None:
    """按仓库内相对路径取一个文件的内容（只用 Contents API 的内联 base64）。

    不能用 `download_url`：它指向 raw.githubusercontent.com，在不少网络环境
    （包括本机）直接 SSL 失败，文件会静默拉不到。
    """
    info = _github_api(
        f"https://api.github.com/repos/{owner}/{repo}/contents/{rel}?ref={ref}"
    )
    if not isinstance(info, dict):
        return None
    raw = info.get("content")
    if raw and str(info.get("encoding") or "") == "base64":
        try:
            return base64.b64decode(raw)
        except Exception:  # pragma: no cover
            return None
    return None


def _default_branch(owner: str, repo: str) -> str:
    """问 GitHub 这个仓库的默认分支是啥。

    写死 `main` 会漏掉一大半老仓库（它们还在 master），
    表现为「仓库不存在」这种完全误导人的错误。
    """
    try:
        info = _github_api(f"https://api.github.com/repos/{owner}/{repo}")
    except (RateLimitError, SecondaryRateLimitError):
        # 限流不是「仓库不存在」。这里吞掉异常会让上层以为查不到分支，
        # 最后报「GitHub 上找不到 xxx」——把限流说成了地址错。
        # 直接往上抛，让上层按限流给提示。
        raise
    except Exception:
        return ""
    branch = str(info.get("default_branch") or "").strip()
    return branch if re.match(r"^[A-Za-z0-9_./-]{1,100}$", branch) else ""


_MAX_REPO_DOWNLOAD_BYTES = _MAX_PACKAGE_BYTES * 4
_MAX_EXTRACT_BYTES = _MAX_PACKAGE_BYTES * 4
_MAX_ARCHIVE_MEMBERS = 2000


def _read_limited_response(response: Any, limit: int) -> bytes:
    """流式读取并封顶：不能先 response.read() 再看长度，超大仓库会把内存吃光。"""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = response.read(64 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > limit:
            raise RepoTooLargeError("仓库太大，不适合这样导入")
        chunks.append(chunk)
    return b"".join(chunks)


def download_repo(owner: str, repo: str, ref: str) -> Path:
    """下载仓库快照到临时目录，返回解包后的根。

    `ref` 传空串表示「用仓库默认分支」——比写死 main 稳。
    """
    tried: list[str] = []
    payload = b""
    # 只在「没指定分支」时才盲试 main / master。指定了分支还 404，
    # 说明是分支名不对或者仓库根本不存在——问一次 API 拿默认分支比盲试两个
    # 分支又快又准（每个 codeload 404 要好几秒，一个仓库不存在能白等十几秒）。
    candidates = [ref] if ref else ["main", "master"]
    for candidate in candidates:
        if not candidate or candidate in tried:
            continue
        tried.append(candidate)
        url = f"https://codeload.github.com/{owner}/{repo}/tar.gz/{candidate}"
        request = urllib.request.Request(
            url, headers={"User-Agent": "office-agent-skill-importer"}
        )
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                payload = _read_limited_response(response, _MAX_REPO_DOWNLOAD_BYTES)
            break
        except urllib.error.HTTPError as exc:
            if exc.code not in (404, 403):
                raise ValueError(f"GitHub 返回 {exc.code}，稍后再试。") from exc
        except urllib.error.URLError as exc:
            # 连接被掐断常常是限流而不是网络不通。两者的处置完全不同：
            # 网络不通要查代理，限流只要等一分钟。
            if _looks_like_throttle(exc):
                raise SecondaryRateLimitError(
                    "GitHub 暂时拒绝连接（多半是刚才请求太密集触发了限流），"
                    "等一分钟再试一次。"
                ) from exc
            raise ValueError(f"连不上 GitHub：{exc.reason}") from exc
    if not payload:
        # 仓库可能存在、只是分支名不对；也可能仓库根本不存在（404）。
        # 问一次 API 就能分清，别一律说「仓库不存在」。
        fallback = _default_branch(owner, repo)
        if fallback and fallback not in tried:
            url = f"https://codeload.github.com/{owner}/{repo}/tar.gz/{fallback}"
            request = urllib.request.Request(
                url, headers={"User-Agent": "office-agent-skill-importer"}
            )
            try:
                with urllib.request.urlopen(request, timeout=120) as response:
                    payload = _read_limited_response(response, _MAX_REPO_DOWNLOAD_BYTES)
            except Exception as exc:  # pragma: no cover - 网络异常
                raise ValueError(f"下载仓库失败：{exc}") from exc
        if not payload:
            raise RepoNotFoundError(
                f"GitHub 上找不到 {owner}/{repo}"
                f"（试过分支：{'、'.join(tried) or '默认分支'}）。"
                "确认仓库名和分支对不对；私有仓库要配 token。"
            )

    if len(payload) > _MAX_REPO_DOWNLOAD_BYTES:
        raise RepoTooLargeError("仓库太大，不适合这样导入")

    temp = Path(tempfile.mkdtemp(prefix="oa-skills-"))
    try:
        with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as archive:
            members = archive.getmembers()
            if len(members) > _MAX_ARCHIVE_MEMBERS:
                raise RepoTooLargeError("仓库文件数太多，不适合这样导入")
            total_size = sum(max(member.size, 0) for member in members)
            if total_size > _MAX_EXTRACT_BYTES:
                # 压缩包很小但解压后很大（zip/tar 炸弹）时在这里拦下
                raise RepoTooLargeError("仓库解压后太大，不适合这样导入")
            archive.extractall(temp, filter="data")
    except Exception:
        shutil.rmtree(temp, ignore_errors=True)
        raise
    roots = [item for item in temp.iterdir() if item.is_dir()]
    if not roots:
        raise ValueError("仓库是空的")
    return temp


#: 存放技能的隐藏目录。整仓导入时要认这些——
#: 上游仓库习惯把技能放在 `.claude/skills/`、`.agent/skills/`、
#: `.agents/skills/`、`.cursor/skills/` 这类地方。
#: 但隐藏目录里还有 `.git/`、`.github/` 这些无关的，要挡掉。
_SKILL_HIDDEN_ROOTS = (
    ".claude/skills",
    ".agent/skills",
    ".agents/skills",
    ".cursor/skills",
    ".codex/skills",
    ".gemini/skills",
    ".windsurf/skills",
)


def _is_hidden_skill_path(parts: tuple[str, ...]) -> bool:
    """判断一个路径是不是「不该要的隐藏目录」。

    规则：隐藏目录只有当它正好是已知的技能存放位置时才算数；
    `.git/`、`.github/`、`.vscode/` 这些一律不要。
    """
    if not parts:
        return False
    if not parts[0].startswith("."):
        return False
    prefix = "/".join(parts[:2])
    return prefix not in _SKILL_HIDDEN_ROOTS


def find_skill_files(root: Path, *, subdir: str = "") -> list[Path]:
    """在仓库里找出所有 SKILL.md。"""
    base = root
    if subdir:
        # tarball 解出来是一层 `owner-repo-<sha>/`，子目录在它下面。
        candidates = [root / subdir] + [
            child / subdir for child in root.iterdir() if child.is_dir()
        ]
        base = next((c for c in candidates if c.exists()), None)
        if base is None:
            # 目录不存在要说清楚「这里没有」并列出实际有什么，
            # 别让调用方拿到一个裸异常变成 500。
            tops: list[str] = []
            for child in root.iterdir():
                if child.is_dir():
                    tops.extend(sorted(p.name for p in child.iterdir()))
            raise SubdirNotFoundError(
                f"仓库里没有这个目录：{subdir}。"
                + ("仓库根下有：" + "、".join(tops[:20]) if tops else "")
            )
    found: list[Path] = []
    for path in base.rglob("SKILL.md"):
        parts = path.relative_to(base).parts
        # 隐藏目录：只认已知的技能存放位置，`.git/` 那些不要。
        if _is_hidden_skill_path(parts):
            continue
        if "node_modules" in path.parts:
            continue
        found.append(path)
    return sorted(found)


def install_skill_package(
    source_dir: Path,
    slug: str,
    target_root: Path,
    *,
    review: SkillReview,
    title: str = "",
    category: str = "",
    triggers: list[str] | None = None,
    source: str = "",
    license_name: str = "",
) -> Path:
    """把一份审核过的技能复制到目标目录，顺手补齐本项目要用的 frontmatter 字段。"""
    target = target_root / slug
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(source_dir, target)

    skill_md = target / "SKILL.md"
    raw = skill_md.read_text(encoding="utf-8", errors="replace")
    meta, body = _parse_frontmatter(raw)
    # 外部技能里常写着别的工具的命令行步骤（本项目沙箱跑不了），
    # 落盘前统一改写成本项目的工具调用。
    body = rewrite_commands(body)

    # 补齐本项目需要的字段：外部技能大多只有 name/description。
    if not triggers:
        triggers = review.triggers or _derive_triggers(review)
    lines = ["---"]
    lines.append(f"name: {review.name or slug}")
    lines.append(f"title: {title or review.title or review.name or slug}")
    lines.append(f"description: {review.description or meta.get('description', '')}")
    lines.append(f"triggers: [{', '.join(triggers)}]")
    lines.append(f"category: {category or review.category or '外部技能'}")
    lines.append(f"icon: {review.icon or 'skill'}")
    lines.append("enabled: true")
    if source:
        lines.append(f"source: {source}")
    if license_name:
        lines.append(f"license: {license_name}")
    lines.append("---")
    lines.append("")

    note = (
        "\n---\n\n"
        "> **这份技能来自外部仓库**（{source}），装进 Office Agent 后会进入运行时提示词。\n"
        ">\n"
        "> 审查结论：{verdict}"
        + (
            "（" + "；".join(i["message"] for i in review.issues) + "）"
            if review.issues
            else "（无提醒）"
        )
        + "\n"
        ">\n"
        "> **本环境的约束**：代码沙箱禁用 subprocess，`npx`／`npm`／命令行一律跑不了。\n"
        "> 技能里凡是让你敲命令的步骤，改用项目里对应的工具；找不到对应工具时，\n"
        "> 直接把这件事说明白并问用户，别去尝试执行命令。\n"
    ).format(source=source or "外部仓库", verdict=review.verdict)
    skill_md.write_text("\n".join(lines) + body + note, encoding="utf-8")
    return target


def _derive_triggers(review: SkillReview) -> list[str]:
    """外部技能没写触发词时，从描述里挑几个词兜底。

    触发词是拿来**匹配用户说的话**的，所以要挑「用户可能原样说出来的词」，
    不是描述里的技术名词。按优先级找：

    1. 描述里「当用户说 X」这种显式点名——最准；
    2. 引号里圈起来的说法（`"从知识库目录回答问题"` 这种）——通常就是用户原话；
    3. 都找不到，就按标点切短语，取读得通的。

    不能用「按 2-4 个汉字切一刀」——那会把「面向本地知识库目录的检索和问答」
    切成「面向本地」「知识库目」「录的检索」，切在词中间，触发词不但没用
    还互相干扰。

    也不能只按标点切：英文描述切出来的是「Layer A」「always offer」这种
    技术说法，用户不会这么说话。当短语首尾是介词/连词（说明它是半句话）
    就丢掉。
    """
    source = review.description or review.title or review.name
    if not source:
        return [review.name] if review.name else []

    out: list[str] = []

    def push(text: str) -> None:
        text = text.strip(" 　.。,，、;；:：")
        # 尾巴上常挂着「时使用」「等」这种不属于说法的尾巴，去掉。
        text = re.sub(r"(?:时使用|时触发|等|等等)$", "", text).strip()
        if 2 <= len(text) <= 20 and text not in out:
            out.append(text)

    # 1) 「当用户说 去背景、抠图、…」——中文技能最常见，词最准。
    for match in re.finditer(r"当用户(?:说|提到|输入|问)[：:\s]*([^。\n；;]+)", source):
        for piece in re.split(r"[、,，/和跟或]+", match.group(1)):
            push(piece)

    # 2) 引号里圈起来的说法。
    for match in re.finditer(r"[「『\"“]([^」』\"”]{2,20})[」』\"”]", source):
        push(match.group(1))

    # 2b) 英文描述里的 "asks to X" / "wants to X" / "asks for X"——
    # 用户会原样说的话。这是英文技能最常见的一句。
    # 注意后面往往跟一串并列项（"wants to build a presentation, convert a
    # PPTX to web, or create slides"），要整串抓下来再按逗号切，
    # 只匹配第一项会把后面真正有用的说法全丢掉。
    for match in re.finditer(
        r"(?:asks?|wants?|needs?)\s+(?:to|for)\s+([^.;\n]{2,160})", source, re.IGNORECASE
    ):
        for piece in re.split(r",|\bor\b", match.group(1)):
            phrase = piece.strip()
            # 尾巴上的从句词去掉
            phrase = re.sub(
                r"\s+(?:and|to|that|which|when)\b.*$", "", phrase, flags=re.IGNORECASE
            )
            if not phrase:
                continue
            # 带斜杠的整句不推（见下），拆开推。
            if "/" in phrase:
                head, _, tail = phrase.partition("/")
                head = head.strip()
                tail = tail.strip()
                if head and tail:
                    push(head)
                    push(tail)
                else:
                    push(phrase.replace("/", " "))
                continue
            push(phrase)

    if out:
        return out[:6]

    # 3) 兜底：按标点切短语，只留读得通的完整说法。
    lead_in = {
        "和", "与", "及", "或", "的", "了", "是", "在", "对", "从", "到", "用", "以",
        "由", "被", "把", "为", "而", "但", "也", "就", "都", "还", "并", "按",
        "the", "and", "for", "with", "from", "this", "that", "when", "use", "via",
    }
    chunks = re.split(r"[，,。；;：:、/\n（）()【】\[\]「」“”\"']+", source)
    for chunk in chunks:
        chunk = chunk.strip(" 　")
        if not chunk:
            continue
        pieces = re.split(r"(?<=[和与及或以用对从到的])", chunk)
        for piece in pieces:
            piece = piece.strip(" 　")
            if not (2 <= len(piece) <= 12):
                continue
            # 半句话不算触发词：首尾是连词/介词的丢掉。
            words = piece.split()
            if words and words[0].lower() in lead_in:
                continue
            if words and words[-1].lower() in lead_in:
                continue
            if piece[0] in "的和与及或了是在对从到用以":
                continue
            push(piece)
            if len(out) >= 6:
                break
        if len(out) >= 6:
            break
    if out:
        return out[:6]

    # 4) 全是英文且切不出短语：退到实词（去掉停用词）。
    words = re.findall(r"[A-Za-z][A-Za-z0-9+#.-]{2,}", source)
    fallback: list[str] = []
    for word in words:
        if word.lower() in lead_in:
            continue
        if word not in fallback:
            fallback.append(word)
        if len(fallback) >= 6:
            break
    return fallback or ([review.name] if review.name else [])
