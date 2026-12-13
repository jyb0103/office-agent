"""演示模式里的「深度思考」原文。

这不是主对话里给用户看的「思路」进度，也不是最后的交付说明。它是展开
「深度思考」后读到的连续推理：按这一轮**真实的材料、任务和工具返回**
组织判断，而不是每次先复述用户原话、再盘点文件、再念一遍路由。

Mock 没有真实模型，不能产出 `reasoning_content`。这里能做的是把确定性
信息（素材名/结构指标/技能候选/知识库命中）编成一条可读的分析链；同时
刻意让不同任务走不同入口：摘要在意主线，周报在意事实密度，改版在意
正文边界，对比在意口径。只要素材或工具结果不同，推理就不该长得一样。

真正决定「要不要展开深度思考」的是 `depth_gate.assess_depth`；本模块只
负责在已经决定展开之后，把过程写得像人在判断，而不是像固定剧本。
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型标注，避免运行期循环导入
    from .engine_protocol import RunContext


def _join(paragraphs: list[str]) -> str:
    """按自然段拼起来，并收掉中文标点后的多余空格。"""
    text = "\n\n".join(paragraphs)
    return re.sub(r"([，。；：！？、])[ \t]+", r"\1", text)


def _clip(text: str, limit: int = 120) -> str:
    body = " ".join((text or "").split())
    if len(body) <= limit:
        return body
    return body[:limit].rstrip("，、,;； ") + "…"


def _names(ctx: "RunContext", limit: int = 3) -> str:
    names = [upload.filename for upload in ctx.uploads[:limit]]
    if not names:
        return ""
    extra = len(ctx.uploads) - len(names)
    return "、".join(names) + (f" 等 {len(ctx.uploads)} 份" if extra > 0 else "")


def _metrics(facts: dict[str, Any]) -> str:
    totals = facts.get("totals") or {}
    parts: list[str] = []
    files = int(totals.get("files") or 0)
    chars = int(totals.get("chars") or 0)
    paragraphs = int(totals.get("paragraphs") or 0)
    headings = int(totals.get("headings") or 0)
    images = int(totals.get("images") or 0)
    tables = int(totals.get("tables") or 0)
    if files:
        parts.append(f"{files} 份素材")
    if chars:
        parts.append(f"{chars:,} 字")
    if paragraphs:
        parts.append(f"{paragraphs} 段")
    if headings:
        parts.append(f"{headings} 处标题")
    if images:
        parts.append(f"{images} 张图片")
    if tables:
        parts.append(f"{tables} 张表格")
    return "、".join(parts)


class MockDeepThought:
    """按这一轮事实拼推理链；同一类任务也不套同一段开场。"""

    def __init__(self, ctx: "RunContext") -> None:
        self.ctx = ctx
        self.request = _clip(ctx.message)
        self.upload_count = len(ctx.uploads)
        self.names = _names(ctx)
        self.explicit_weekly = any(word in (ctx.message or "") for word in ("周报", "日报", "月报"))
        frame = getattr(ctx, "task_frame", None)
        self.knowledge_need = str(getattr(frame, "knowledge_need", "none") or "none")
        self.deliverable = str(getattr(frame, "deliverable_kind", "") or "")
        self.kind = self._classify_kind()
        # 同一个输入保持稳定；不同输入在几个等价说法之间换一换，避免整页像模板。
        self.seed = sum(ord(char) for char in (ctx.message or ""))
        self.route_hits: list[dict[str, Any]] = []
        self.opened_skill: dict[str, Any] = {}
        self.knowledge_level = ""
        self.knowledge_hits = 0
        self.knowledge_sample = ""

    # ---------- 任务类型 ----------
    def _classify_kind(self) -> str:
        text = self.ctx.message or ""
        if any(word in text for word in ("周报", "日报", "月报")):
            return "weekly"
        if any(word in text for word in ("翻译", "术语", "英文", "中英")):
            return "translation"
        if any(word in text for word in ("排版", "格式", "版式", "论文", "知网")):
            return "format"
        if any(word in text for word in ("对比", "比较", "差异", "两份", "多份")):
            return "compare"
        if any(word in text for word in ("摘要", "总结", "归纳", "梳理", "提炼")):
            return "summary"
        if self.upload_count:
            return "material"
        return "general"

    def _pick(self, options: list[str]) -> str:
        return options[self.seed % len(options)] if options else ""

    # ---------- 工具结果回填 ----------
    def see_route(self, result: dict[str, Any]) -> None:
        raw = result.get("candidates")
        self.route_hits = [item for item in raw if isinstance(item, dict)] if isinstance(raw, list) else []

    def see_skill(self, result: dict[str, Any]) -> None:
        if result.get("ok"):
            self.opened_skill = {
                "name": str(result.get("name") or ""),
                "title": str(result.get("title") or ""),
                "chars": len(str(result.get("content") or "")),
            }

    def see_knowledge(self, result: dict[str, Any]) -> None:
        self.knowledge_level = str(result.get("level") or "none")
        hits = result.get("hits")
        self.knowledge_hits = len(hits) if isinstance(hits, list) else 0
        if isinstance(hits, list) and hits:
            first = hits[0] if isinstance(hits[0], dict) else {}
            self.knowledge_sample = str(first.get("title") or first.get("source") or "")

    def _route_line(self) -> str:
        if not self.route_hits:
            return self._pick(
                [
                    "技能路由没有给出直接对口的候选，这一轮不能假装有现成模板；思路要自己搭，验收项也得自己列。",
                    "技能库里没有和这次需求严丝合缝的做法，我看了一圈就停下，不硬拿一份不相关的模板来凑。",
                    "`skill.route` 没有命中可直接复用的技能，说明这次要靠素材本身的结构来定路线，而不是套空壳。",
                ]
            )
        names = []
        for hit in self.route_hits[:2]:
            title = str(hit.get("title") or hit.get("name") or "")
            score = hit.get("score")
            names.append(f"《{title}》" + (f"（{score}）" if isinstance(score, (int, float)) else ""))
        prefix = self._pick(
            [
                "技能路由先命中了",
                "先在技能库里找到的是",
                "`skill.route` 把这几份放在前面：",
            ]
        )
        line = prefix + " " + "、".join(names) + "。"
        if self.opened_skill:
            line += (
                f"我展开《{self.opened_skill.get('title') or self.opened_skill.get('name')}》"
                f"（{self.opened_skill.get('chars', 0)} 字）看它的步骤和验收项，"
                "能用上的直接拿来约束这一轮，缺的部分再按材料补。"
            )
        else:
            line += self._pick(
                [
                    "候选只用来定方向，正文还没展开；等章节对不上再回头看它。",
                    "我先记下候选，不急着照抄；这轮材料的结构比模板标题更重要。",
                ]
            )
        return line

    def _knowledge_line(self) -> str:
        if self.knowledge_hits > 0:
            sample = f"（首条是「{self.knowledge_sample}」）" if self.knowledge_sample else ""
            return (
                f"`knowledge.search` 找到 {self.knowledge_hits} 条可用片段，level={self.knowledge_level}{sample}。"
                "它给的是口径和写法，不是这份材料的结论；引用坐标只留在核对层，不写进交付正文。"
            )
        return (
            f"知识库这轮没有给出可用片段（level={self.knowledge_level or 'none'}）。"
            "那就不拿常识硬填，缺的地方按原文留白，交付时说明清楚。"
        )

    # ---------- 阶段一：接到任务，先判断这一轮真正的难点 ----------
    def opening(self) -> str:
        if self.kind == "summary":
            first = self._pick(
                [
                    "这份材料要压成摘要，关键不是把句子一段段删短，而是先把原文的论证主线找出来。主线不清楚，删得再干净也只是一份目录。",
                    "摘要的难点在取舍：哪些是结论，哪些只是铺垫。我要先按标题和段落关系还原作者的思路，再决定哪些细节可以退到背景。",
                    "这次不是改写原文，而是把长文压成一份能独立读的短稿。先找到“作者想证明什么”，再谈压缩比例。",
                ]
            )
        elif self.kind == "weekly":
            first = self._pick(
                [
                    "这次要的是周报，难点不在套四个小标题，而在事实密度：完成了什么、卡在哪里、下周准备怎么做，必须能从素材里找到对应的事实。",
                    "周报不是把材料按时间顺序复述一遍。先得确认素材里有没有进展、风险、计划这三类硬信息，没有就不能硬编。",
                    "写周报之前先看素材有没有“本周/下周”的时间轴；没有时间轴，再漂亮的版式也只是空壳。",
                ]
            )
        elif self.kind == "format":
            first = self._pick(
                [
                    "这次动的是版式，正文边界要先划清：字体、字号、行距、页边距可以统一，但原文的论证和事实不能顺手改写。",
                    "改格式最容易犯的错，是把“排版”做成了“重写”。我先锁定不能动的正文，再处理标题层级、编号和图表位置。",
                    "版式任务看起来机械，其实风险在覆盖：原文件要不要备份、章节顺序会不会乱、图表会不会脱离正文。",
                ]
            )
        elif self.kind == "translation":
            first = self._pick(
                [
                    "翻译先钉术语和口径，再谈句子顺不顺。同一个词前后翻成两个说法，读起来再流畅也会让人不敢用。",
                    "这次要做的是翻译，不是同义改写。先确认原文的领域、术语表和目标语言风格，再决定直译还是意译。",
                    "翻译的难点常在专有名词和数字：术语不一致、单位被漏掉，比语法错误更难被读者发现。",
                ]
            )
        elif self.kind == "compare":
            first = self._pick(
                [
                    "材料放在一起时，先别急着找不同；要先确认它们说的是不是同一个口径。口径不一致，逐条对比只会把差异越拉越大。",
                    "对比不是把两份文件各摘一段。我要先看各自的统计范围、时间区间和定义，再决定哪些差异是真实的。",
                    "这次的核心是判断差异，不是并列复述。先把共同维度定下来，再让每份材料在同一行里说话。",
                ]
            )
        elif self.kind == "material":
            first = self._pick(
                [
                    "手上有材料，先别急着问“做成什么格式”。要先看它本身是散文、报告还是带图表的记录，交付形态得跟着内容走。",
                    "这轮不是空手写。素材的标题层级、段落密度和图表位置，会直接决定是按小节压缩还是按主线重组。",
                    "先读结构再动笔：一份材料如果本身章节很碎，硬压成连续散文会丢掉它的组织关系。",
                ]
            )
        else:
            first = self._pick(
                [
                    "这次没有可直接引用的素材，先把交付边界划出来：能搭骨架，但不能把空白章节填成事实。",
                    "没有原文时最危险的不是写得少，而是写得太顺。先把“哪些内容必须等材料”标出来，再决定这一轮做到哪一步。",
                    "这轮更像一次方案判断：先把目标、格式和不能碰的边界说清楚，避免为了交差硬凑一份空稿。",
                ]
            )

        assets = (
            f"手上是 {self.names}，共 {self.upload_count} 份。"
            "文件名和格式先确认能不能直接解析；读不出来的，不能靠猜补正文。"
            if self.upload_count
            else "会话里没有挂素材，这一轮不能拿常识补成事实；需要成文时只搭结构，缺的内容明确留空。"
        )

        if self.knowledge_need not in ("none", "", "optional"):
            knowledge = "任务框架标了需要知识库核对，说明有些口径不能只凭经验，该查的要查。"
        else:
            knowledge = "知识库这轮不是硬约束；如果后面遇到规范或出处拿不准，再查，不为了显得严谨硬引一段。"

        tail = self._pick(
            [
                "先看素材的真实结构，再决定用哪种写法；工具结果回来之前不预设结论。",
                "路线先粗定，等文件清单和结构数据回来再收窄；现在最该防的是拿一个漂亮模板套错内容。",
                "下一步不是直接写，而是先确认这份材料能不能支撑用户要的交付形态；撑不住就换路线。",
            ]
        )
        reflections = {
            "summary": "还有一层要提前想：摘要给谁看。给评审看要保留方法和限定，给领导看要先给结论；两种写法都不能替原文补数据。压到多少字也得有依据：一个独立论点留一句，宁可少写一条，也不把两个论点并成一句看似漂亮的话。",
            "weekly": "也要防「只报喜不报忧」：素材里没有风险，不代表没有风险，只是没写；成稿时不能替谁补一条，也不能把空白说成一切顺利。",
            "format": "改完还得逐处回看：目录页码、图表编号、脚注位置这些地方最容易在批量套格式时被挤乱，不能只看第一页顺眼就交。",
            "translation": "最后要留一份术语对照：同一概念在全文出现几次、分别怎么译，交付时能复查；这比通读一遍更能发现不一致。",
            "compare": "对比表里每一行都要能追到原文位置；有一边缺失时写「未提供」，不能拿另一边的数字替它填。",
            "material": "还要判断素材是否够支撑目标：只有背景没有数据，就只能写背景；硬把结论补上，读者一眼能看出来。",
            "general": "没有素材时，最该说清的是「这一轮能做什么、不能做什么」；只搭骨架不丢人，假装写完才丢人。",
        }
        return _join([first, f"{assets} {knowledge}", tail, reflections.get(self.kind, reflections["general"])])

    # ---------- 阶段二：文件清单回来，判断主次和读取风险 ----------
    def after_list(self) -> str:
        if self.upload_count == 0:
            return _join(
                [
                    self._pick(
                        [
                            "清单是空的。到这一步就不能再假设“用户可能忘了传”，只能承认这轮没有可解析的原文。",
                            "文件清单没有给出可用素材。继续往下做，只能搭骨架，不能把空白章节写成结论。",
                        ]
                    ),
                    "我准备把动作收窄：先确认模板和章节结构，成文时把缺的地方明确留空，交付说明里也要讲清楚这是骨架，不是完成稿。",
                ]
            )

        if self.upload_count == 1:
            compare = self._pick(
                [
                    "只有一份主素材，没有第二份可以交叉验证。好处是口径统一，风险是原文里的错误我会一起继承；体检时要看标题、图表和正文有没有互相矛盾。",
                    "单一素材读起来最省事，但也最容易把作者的疏漏照单全收。后面至少核对一次标题与正文、图表与结论是否对得上。",
                ]
            )
        else:
            compare = self._pick(
                [
                    f"一共 {self.upload_count} 份素材。先分主次和版本，同名文件尤其要小心：直接合并可能把旧版数据带进新稿。",
                    f"{self.upload_count} 份材料不能一视同仁。先确认哪份是主稿、哪些只是补充；否则合并出来的稿子会自相矛盾。",
                ]
            )

        return _join(
            [
                f"清单回来了：{self.names}。有文件不等于能读：格式、空正文、加密或扫描件都要先排掉；解析失败就如实说，不硬套模板。",
                self._route_line(),
                compare + " 接下来读正文并做结构体检；结构数据比“读起来像不像”更能决定该走哪条路。",
            ]
        )

    # ---------- 阶段三：体检结果回来，比较模板与写法 ----------
    def after_analysis(self, facts: dict[str, Any], template: str) -> str:
        if not facts:
            return _join(
                [
                    self._pick(
                        [
                            "结构体检没有拿到有效数据。可能是没有素材，也可能是解析失败；两种情况都不能当成“内容很简单”。",
                            "体检返回是空的。没有结构数据就不能判断该按小节压还是按主线重组，只能先走保守路线。",
                        ]
                    ),
                    self._knowledge_line() if self.knowledge_hits or self.knowledge_need not in ("none", "", "optional") else "知识库这轮没有硬规范要套；没有结构数据时，查来的写法也救不了内容缺失。",
                    "我把路线改成骨架稿：不补写、不推测，把缺失原因留到交付说明里。等材料齐了再按真实内容重做。",
                ]
            )

        metrics = _metrics(facts)
        weekly = bool((facts.get("signals") or {}).get("weekly"))
        if self.kind == "weekly" or template == "weekly":
            choice = (
                "素材里出现了进展、计划这类信号，周报骨架能用；但仍要防止把没有负责人或没有数据的章节写成完整段落，空的地方必须留空。"
                if weekly
                else "素材里没有本周完成、下周计划、负责人、风险这些时间轴信号。硬套周报只会在空章节里编进度，这个代价比“格式不像周报”更大。"
            )
        elif self.kind == "format":
            choice = (
                "版式可以统一，但正文的章节顺序和图表位置不能借排版之名重排；先按原文结构落版，再处理字体、行距和编号。"
            )
        elif self.kind == "translation":
            choice = (
                "翻译要保留原文的限定和数字，术语表先统一；遇到没有对应译法的专有名词，宁可加注，不硬造一个听起来顺的译名。"
            )
        elif self.kind == "compare":
            choice = (
                "对比要先对齐时间区间和统计口径，再列差异；两份材料的共同维度不够时，不能为了凑对照表把不相关的指标拉进来。"
            )
        else:
            choice = (
                "用户要的是摘要，素材里也没有周报那套时间轴信号，硬套只会多出几个空标题。所以改走摘要，按原文真实的章节关系压缩。"
                if template == "summary"
                else "按素材实际组织方式走，不为了套模板把章节顺序打乱。"
            )

        return _join(
            [
                f"结构数据拿到了：{metrics}。数字不是结论，但能看出原文的密度：标题多、段落碎，说明它是按章节组织的，不能当连续散文删句。",
                self._knowledge_line() if self.knowledge_hits or self.knowledge_need not in ("none", "", "optional") else "知识库这轮没有必须核对的硬条目；写法按素材结构来，不额外借一段规范充数。",
                f"{choice} 我现在比较的是两种写法：一种按原文小节逐段压缩，优点是忠实，缺点是容易变成目录；另一种先抽主线，再用小节做支撑，优点是能独立读，风险是概括过头。我倾向前者保底、后者做骨架，不让摘要比原文更绝对。",
                "这里唯一要警惕的是替作者下判断：原文没有明确结论的段落，宁可写“未展开”，也不能补一个看起来合理的结论。",
            ]
        )

    # ---------- 阶段四：动笔前，把边界和交付形态再收一遍 ----------
    def before_write(self, facts: dict[str, Any], title: str, template: str) -> str:
        label = "周报" if template == "weekly" else "摘要"
        evidence = (
            "结构里的数字、图表和结论只在对应小节出现，不搬到别的章节；图表没有图注就不在摘要里替它解释。"
            if facts
            else "没有可用的结构数据，正文只搭骨架，空章节留空，不补任何事实。"
        )
        skill_line = (
            f"`skill.open` 展开的《{self.opened_skill.get('title') or self.opened_skill.get('name')}》给了具体步骤和验收项；"
            "交付前按它逐条过，不靠感觉说“差不多好了”。"
            if self.opened_skill
            else self._pick(
                [
                    "这轮没有展开技能正文，写法只能按通用规则收；越是这样越要守住“不编”的底线。",
                    "没有现成技能可依，模板结构就自己搭；先把章节立住，再往里填素材，别反过来。",
                ]
            )
        )
        return _join(
            [
                f"动笔前再看一遍边界：这一轮是“{label}”，不是改原文，也不是重写一篇新文章。标题会带素材名《{title}》，正文按原文主线组织，{evidence}",
                skill_line,
                "我有一点犹豫：摘要最容易写成目录，读起来每节都有，但主线不见了。所以每个小节只保留一个判断和一条支撑事实，重复的背景说明合并；如果因此丢掉限定条件，就宁可多留一句。",
            ]
        )

    # ---------- 阶段五：文件落盘后，回看有没有越界 ----------
    def after_delivery(self, filename: str, facts: dict[str, Any], degraded: bool) -> str:
        facts_line = (
            "这次的结构数据、素材名和章节顺序都已经带进成稿，缺的章节留空，没有为了“完整”补内容。"
            if facts
            else "这次没有可解析素材，交的是骨架稿；空章节没有被填成结论，这一点必须在回复里讲清楚。"
        )
        mode_line = (
            "另外要记住，这一轮跑的是演示模式，推理链和正文都由本地脚本生成；它能验证流程和版式，但不能冒充真实模型对内容的理解。"
            if degraded
            else ""
        )
        return _join(
            [
                f"文件已经落盘：{filename}。现在回看的不是排版整不整齐，而是有没有越界：标题是否带对素材名、章节是否按原文主线、缺的章节是否真空着、有没有把结论写到别的段落。",
                f"{facts_line} 交付说明里要把这次读了什么、核对了什么、哪两处最可能要用户复核讲清楚，但不再把工具调用逐条念一遍。{mode_line}",
            ]
        )
