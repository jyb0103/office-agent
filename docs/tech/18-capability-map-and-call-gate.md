# 能力地图、专题知识包与调用前门禁

> 2026-12-07 下午改造技术文档。事实来源：`backend/app/services/capability_catalog.py`、`backend/app/domain/pack_library.py`、`backend/app/domain/capability_gate.py`、`backend/app/tools/builtin/{knowledge,skill}.py`、`backend/app/agents/real_engine.py`、`frontend/src/features/knowledge/packs/`。文档与代码冲突时以代码为准。

## 1. 这次改了什么

这轮改造解决三个问题：

1. **Agent 不再按「任务类型」查固定路由表**。系统提示里常驻一张能力地图，把「自己推理 / 知识库 / 技能 / 插件工具」四条线摊开，由模型按这一轮的素材和缺口自己判断走哪条，必要时换线。
2. **知识库页面上的专题包真正接进 Agent**。新增 `knowledge.pack` 工具，读取与页面同一批 JSON；27 个存量包全部翻新并补结构化边界，新增 15 个高频办公包，当前共 **42 个包、20 个分类**。
3. **第三、第四大脑加调用前门禁**。`skill.open`、`knowledge.pack` 和部分插件工具在执行前先判「这轮用它对不对」；对不上就拦下并给候选，模型确有理由时可用 `reason` 说明后放行。门禁不替模型选线，只拦明显拍脑袋的调用。

## 2. 整体链路

```text
用户一轮
  → 理解层（reading / TaskFrame：任务族、交付物、翻译、学术等）
  → system prompt = 人设 + 能力地图 + 稳定规则 + 本轮尾部提示
  → 模型决定：直接做 / 查知识库 / 开技能 / 调插件
  → tool_call
      → 能力门禁（技能相关性、知识包相关性、插件输入前提）
      → 写权限门控（原有 policy.decide_write）
      → 工具 handler
      → observation 回给模型
  → 模型交付/继续调用
```

四条线不是四套路由，而是同一张地图上的四种资源：

| 线 | 角色 | 入口 | 边界 |
| --- | --- | --- | --- |
| 1 | 自己推理 | 模型自身 | 通用知识、结构、比较、算术；单位口径、法规、本机文件不能凭印象写 |
| 2 | 知识库（第二大脑） | `knowledge.pack` / `knowledge.search` / `knowledge.outline` / `knowledge.open` / `knowledge.find` / `knowledge.verify` | 专题包给模板与骨架；语料给原文证据；查不到就说没有依据 |
| 3 | 技能（第三大脑） | `skill.route` / `skill.open` | 给做法与检查表，不替模型读素材、不保证结果正确 |
| 4 | 插件/工具（第四大脑） | `doc.*` / `file.*` / `code.*` / `media.*` / `todo.*` / `mcp.*` | 真正动手；按本轮授权和输入前提使用 |

## 3. 能力地图

### 3.1 生成位置

`backend/app/services/capability_catalog.py`：

- `build_capability_map(tools, mcp_configured=False)` 从真实注册表生成文本；
- `_knowledge_lines()` 按 `category` 分组专题包；
- `_skill_lines()` 读 `available_skills()`，只列启用技能；
- `_tool_lines()` 按工具名前缀分组，MCP 未配置时不显示 `mcp.*`；
- `_CATEGORY_SCOPE` 是分类级「能 / 做不到」的手工边界，新分类未登记时退回该分类第一个包的 `scope`；
- `MAX_MAP_CHARS = 6200`，超长时截断并提示用入口查细节。

`backend/app/agents/real_engine.py` 的 `_stable_system()` 把地图拼在人设之后、稳定规则之前。地图只随包/技能/工具注册表变化，同一批能力下每轮一致，可吃前缀缓存；不做模块级缓存，避免并发 run 之间串工具清单。

### 3.2 地图里有什么

- 四条线的定位与入口；
- 已装专题：20 个分类、42 个包，每类一行「包 id + 短标题；能；做不到」；
- 已装技能：15 份启用技能，标题 + name + 分类 + 一句话；
- 可用插件：8 组（doc / file / knowledge / skill / todo / media / code / mcp），每组写「能 / 做不到」；
- 选线规则：素材优先、先对信号、缺了才补、换线果断、判断留给自己。

地图不是「用户说某个词就必须走某条」的映射表。用户的话变形、包里没有对应字段、技能与素材冲突时，模型应当换线或组合，而不是拿一个包硬套到底。

### 3.3 实测长度

- 仅专题包、无技能/工具时：地图 **3588 字符**；
- 服务完整 system prompt：**59079 字符**（上一轮 57644；新增包、地图规则和“像朋友一样接话”约占 1435 字符）；
- 当前服务：`mode=real`、`provider=deepseek`、`model=deepseek-flash`、`tools=33`、15 个技能。

## 4. `knowledge.pack`：让 Agent 读到页面上的包

### 4.1 工具签名

`backend/app/tools/builtin/knowledge.py`：

```json
{
  "pack_id": "string，可选；给 id 展开章节",
  "query": "string，可选；按标题/标签/分类/摘要找候选",
  "section": "string，可选；只看某一章（id 或标题片段）",
  "resource": "string，可选；取某份资料正文（名称或文件名片段）",
  "max_chars": "integer，默认 6000，范围 800～12000",
  "reason": "string，可选；和这一轮字面对不上但确有理由时说明"
}
```

四种用法：

- 都不给：列本机全部包；
- `query`：返回候选包，带 `scope` 的 `solves / notFor / signals / requires / handoff`；
- `pack_id`：展开章节，同时展示逐包边界；
- `pack_id + section/resource`：只看某章或某份模板正文，表格按行渲染。

### 4.2 读取层

`backend/app/domain/pack_library.py`：

- 目录优先级：`OA_KNOWLEDGE_PACKS_DIR` → `RESOURCE_ROOT/backend/app/knowledge_packs`（打包副本）→ `RESOURCE_ROOT/frontend/src/features/knowledge/packs`（源码树）；
- 找不到返回空，能力地图退化为「本机没有专题包」，不假装有；
- `load_packs()` 用文件路径 + mtime + size 做缓存键，新增/改包后自动失效，不需要重启后端；
- `match_packs()` 从原来的「整句子串匹配」改为中文二字窗 + 英文词匹配，用户说「帮我做一份会议纪要」也能召回 `KB-MEET-01`；
- `get_pack()` 按 id 精确打开。

### 4.3 与 RAG 语料的分工

- 专题包：模板、参数表、骨架、边界；走 `knowledge.pack`；页面可见；
- RAG 语料：`data/knowledge/corpus.jsonl` 的原文片段；走 `knowledge.search/outline/open/find`；需要 `ingest_knowledge.py` 灌入；
- 42 个专题包**不在** RAG 语料里，不能靠 `knowledge.search` 命中；要读包必须走 `knowledge.pack`。这是两条不同的知识线，能力地图里已分别写明。

## 5. `scope` 2.0：让模型判断得更准

### 5.1 从两个字段扩到五个

旧结构：

```json
{ "solves": "…", "notFor": "…" }
```

新结构：

```json
{
  "solves": "能解决什么；具体动作 + 产出",
  "notFor": "做不到什么；具体边界",
  "signals": ["用户说……", "素材里有……", "要产出……"],
  "requires": ["用之前先拿到的素材/信息", "缺了先问或标待补"],
  "handoff": "不适用时换哪条线；写具体包 id / 技能 / 工具"
}
```

| 字段 | 回答的问题 | 用途 |
| --- | --- | --- |
| `solves` | 这个包能解决什么 | 能力地图分类行、`knowledge.pack` 打开时的边界 |
| `notFor` | 什么情况下不能靠它 | 防止拿不相干的包硬套 |
| `signals` | 什么信号出现才该看它 | 模型选包、门禁判相关性 |
| `requires` | 用之前要先拿到什么 | 缺料先问，避免空字段硬填 |
| `handoff` | 不适用时换哪条线 | 换线建议，减少「一个包用到底」 |

### 5.2 数据落地

- 27 个存量包全部补 `signals / requires / handoff`，原有 `solves / notFor` 保留并细化；
- 15 个新包从生成时即带五字段；
- 前端 `KnowledgePack` 类型增加可选 `signals?: string[]; requires?: string[]; handoff?: string`；
- `knowledge.pack` 的候选摘要和展开正文都会输出这些字段；
- 能力地图的分类行仍只放「能 / 做不到」，但地图规则明确要求「先看 `signals`，一条都不沾就别打开；`requires` 缺了先问或标待补」。

### 5.3 写法约束

`signals` 不写主题词堆砌（如「办公、文档」），写可观察的信号：用户原话、素材特征、要产出的东西。`requires` 不写「相关信息」「必要材料」，写具体输入。`handoff` 不写「视情况而定」，写具体包 id 或线。完整示例与坏例子见 `docs/knowledge-pack-sop.md`。

## 6. 42 个专题包

### 6.1 数量

| 指标 | 数值 |
| --- | --- |
| 包 | 42 |
| 分类 | 20 |
| 章节 | 130 |
| 可下载资料 | 45 |
| 来源条目 | 89 |

分类分布：

| 分类 | 包数 | 分类 | 包数 |
| --- | --- | --- | --- |
| 公文与汇报 | 4 | 论文 | 4 |
| Word 排版 | 3 | PPT 演示 | 3 |
| 简历制作 | 3 | 邮件与会议 | 3 |
| Excel 表格 | 2 | 校对与规范 | 2 |
| 档案与归档 | 2 | 项目管理 | 2 |
| 工作总结 | 2 | 翻译与本地化 | 2 |
| 调研与数据 | 2 | 培训与演讲 | 2 |
| PDF 与扫描 | 1 | 数据与个人信息 | 1 |
| 合同审阅 | 1 | 报销与发票 | 1 |
| 数据与图表 | 1 | Python 与数据处理 | 1 |

### 6.2 新增的 15 个包（28—42）

| id | 标题 | 分类 |
| --- | --- | --- |
| KB-MAIL-01 | 商务邮件：主题、称呼、正文与跟进 | 邮件与会议 |
| KB-MAIL-02 | 英文邮件：从主题到签名的跨文化写法 | 邮件与会议 |
| KB-MEET-01 | 会议组织与主持：议程、角色、控场与会后闭环 | 邮件与会议 |
| KB-PROJ-01 | 项目计划：WBS、里程碑与进度跟踪 | 项目管理 |
| KB-PROJ-02 | 项目复盘：从事实到可复用经验 | 项目管理 |
| KB-SUM-01 | 工作总结：用五段式把流水账变成贡献 | 工作总结 |
| KB-SUM-02 | 周报与月报：让领导三分钟看懂进展 | 工作总结 |
| KB-TRANS-01 | 中英翻译：术语表、语气与格式保留 | 翻译与本地化 |
| KB-TRANS-02 | 本地化交付：双语对照与版式还原 | 翻译与本地化 |
| KB-RESE-01 | 问卷与访谈调研：从问题设计到证据整理 | 调研与数据 |
| KB-RESE-02 | 竞品与行业调研：从问题到可核结论 | 调研与数据 |
| KB-TRAIN-01 | 培训材料与课件：从目标到学员带走什么 | 培训与演讲 |
| KB-SPEECH-01 | 演讲稿与致辞：开场、主体、收尾 | 培训与演讲 |
| KB-BRIEF-01 | 信息简报：一页纸把情况说清 | 公文与汇报 |
| KB-HANDOVER-01 | 工作交接：清单、版本与接手人验证 | 档案与归档 |

### 6.3 内容原则

- 每份资料正文都有「用法」段：字段对不上就补一列、用不上的删掉、素材不迁就模板、没有的标「待补」不编造；
- 模板不写成「唯一正确答案」；参数表给「取值 + 在哪儿改 + 说明」，骨架给章节，不给固定段落；
- 来源优先政府/学校/标准/软件官方帮助页，第一条国内可访问、默认 `https://`；新增 20 条来源逐条实测 HTTP 200；
- 内容门禁由 `backend/app/services/knowledge_review.py` 执行，`backend/tests/test_knowledge_pack_gate.py` 在 CI 里逐包审查；当前 42 个包全部通过（0 fail）。

## 7. 调用前门禁

### 7.1 文件与依赖方向

`backend/app/domain/capability_gate.py`（放在 domain 层，避免 `agents → services → agents` 循环导入）：

- 输入：工具名、参数、用户原话、上传素材、本轮已调用工具、`ToolContext`、`TaskFrame`；
- 输出：`CapabilityDecision(allow, reason, hint, candidates)`；
- 只做判定，不执行、不落盘；引擎拿 `allow` 决定放行还是回模型。

### 7.2 覆盖的调用

| 工具 | 判定 | 放行条件 | 拦下时 |
| --- | --- | --- | --- |
| `skill.open` | 技能是否启用、和这轮是否相关 | 用户点名技能名/标题；或本轮 `skill.route` 候选；或已打开过；或 `reason` ≥8 字；或技能标题/描述/触发词与用户话有词面交集；或路由器没有信号 | 回候选技能 top3 + 「确有理由在 reason 里说明」 |
| `knowledge.pack` | 包是否和这轮相关 | 只列清单/只给 query（发现动作）；或本轮已打开/已在 query 候选；或用户点名 id/标题；或 `reason` ≥8 字；或包标题/分类/标签/摘要与用户话有词面交集；或匹配器没有信号 | 回候选包 top3 + 「先看能/做不到，确有理由再打开」 |
| `media.edit_image` / `media.edit_video` / `media.auto_edit_video` / `media.render_video` | 有没有媒体输入 | 本轮上传了图片/视频；或 `media.render_video` 之前已跑过 `code.run_python`（Remotion 工程） | 「这轮没有图片/视频素材，先 `file.list` 确认；没有就直说需要素材」 |
| `doc.format_thesis` / `doc.cnki_style_profile` | 是不是论文任务 | `TaskFrame.deliverable_kind == "thesis"`；或用户话/上传文件名含论文、学位、毕业、查重、知网、开题、答辩、摘要、参考文献等信号 | 「普通文档走 `doc.generate_report`；确实排论文再说明」 |

门禁是「负面判定」：只有在路由器/匹配器已经给出别的候选，且请求的对象与用户话没有任何词面交集时才拦；消息太短、没有信号时放行，让模型自己判断。这样不会变成另一张固定路由表。

### 7.3 `reason` 覆盖

`skill.open` 和 `knowledge.pack` 新增 `reason: str = ""` 参数。模型确有理由（例如用户要求「按周报模板写合同进展」）时，写 8 字以上理由即可放行；理由会进工具输出和日志，便于复盘。没有理由、又对不上，就被拦下，模型应换候选或按通用流程做。

### 7.4 引擎插入点

`backend/app/agents/real_engine.py` 的 `_run_single_tool()`：

1. 解析工具、清洗参数；
2. 未注册工具直接回错；
3. **能力门禁**：不通过就发 `TOOL_FINISHED`（`ok=false`、`skipped=true`、`reason=capability_mismatch`、`gate` 详情），回模型一条带候选的 tool message，不执行 handler；
4. 原有写权限门控；
5. `TOOL_STARTED` → handler → `TOOL_FINISHED`。

新增状态：

- `ToolContext.skill_routes`：本轮 `skill.route` 候选；
- `ToolContext.opened_skills`：本轮已打开技能；
- `ToolContext.pack_candidates`：本轮 `knowledge.pack(query)` 候选；
- `ToolContext.opened_packs`：本轮已打开包；
- `RealEngine._capability_blocks`：本轮能力门禁拦截次数（只记日志，不参与写工具关闭）。

### 7.5 门禁的边界

- 只覆盖「选错对象」的动作：技能、知识包、媒体编辑/渲染、论文工具；普通读写、检索、脚本执行仍由参数校验和写权限门控管。
- **还有一句没问完时，不许先落盘**：`capability_gate` 对 `doc.generate_report` / `file.delete` / `doc.format_thesis` / 媒体编辑渲染增加 `clarification_pending` 检查。理解层已经判断「缺关键信息、该问一句」，就不能一边问一边先做一版；只读动作不受影响。
- 子智能体（doc_agent / research_agent / sheet_agent）内部直接调 handler，绕过引擎这道门；这是已知边界。技能 handler 自身会拒绝停用技能，但相关性门禁不覆盖子智能体内部调用。
- 门禁不判断内容质量，只判断「这轮该不该打开/该不该动」。内容质量由知识包审查、技能导入闸门和模型交付前自检负责。
- 门禁是内部动作，不是对话审问：拦下时只把候选和理由回给模型，由模型用人话解释；不把「这是不是真问题」一条条丢给用户。系统提示和能力地图都加了「像朋友一样接话」：用户发来的不一定是一个问题，先接住；他随口说累、烦，先关心一句；核心意图不清（做什么、对什么做、交付什么）先追问具体指什么，不要猜；只是细节缺失可以先做并标「待补」。

### 7.7 追问不是模糊问答

用户要的不是「一问一答走流程」，而是**为了把最终结果做到位，只问那一件不确认就会做偏的事**。这轮把「问什么」也做成了一层可检查的判断：

- `TurnReading` 新增 `ask_focus`（这一问定哪个变量：受众 / 口径 / 范围 / 素材 / 格式 / 授权）、`ask_why`（为什么它会改变结果）、`ask_default`（用户答不上来时建议的默认，不是替他拍板）、`ask_options`（2–3 个能直接选的方向）。
- `READING_RULES` 明确：`question` 不能是「你想怎么做 / 具体说说 / 有什么要求」，要带上已经看懂的部分（哪份材料、哪一段、给谁看），一次只问一件；**不要只抛开放问题，给 2–3 个具体方向让他选**；**同一个问题最多连续问两轮，但整个任务不限制总轮数**——不同问题可以继续问，直到达成目标所需的信息齐了；第二轮给默认方案 + 两个备选。
- `clarify_question()` 在 `real_engine` 发问前做最后一道打磨：模型给的具体问句直接用；给的是空问法时，先看 `ask_options`，有就收窄成「这几个方向里，你更想按哪个来？」，没有就按 `missing → ask_focus → 文件名 → goal` 补成一句能直接答的话。它只补问句，不产出文件。
- `clarify_options()` 补方向：模型给了 `ask_options` 就用；没给就按 `ask_focus` 取预设（受众/口径/范围/素材/格式/授权）；再退到「先出文件 / 先看文字版 / 先出提纲」。`real_engine` 把选项拼在追问后面，最多 3 个，不列成编号问卷。
- `apply_choice()` 是确定性的「别再把球踢回去」：有上文时，用户说「都行 / 随便 / 你定 / 听你的 / 按你建议」就抬到 authorized、清掉待问，按默认方案做；没上文、说了先别、或只是「随便说说」都不抬。顺序在 `_settle` 里是 `apply_hold → apply_choice → apply_commit`。
- `capability_gate` 的 `clarification_pending` 是硬护栏：还有一句没问完，写文件 / 删文件 / 排版论文 / 媒体编辑都先拦住，避免「一边问一边先做一版」。拦下时的 hint 会带上 `ask_options` 里的 2–3 个方向，并提醒「不要反复问同一句；他答不上来就给默认方案 + 两个备选」。
- 测试：`test_reading.py` 覆盖空问法识别、按 `missing` / `ask_focus` / 文件名补问、`ask_options` 解析与 `clarify_options` 回退、`apply_choice` 的授权/不授权边界；`test_capability_gate.py` 覆盖待问状态下写动作被拦、只读动作放行。

### 7.6 第三、第四大脑的调用分镜

分镜不是固定剧本，而是「先看什么信号、再走哪条线、什么时候换线」的示例。

**分镜 A：合同审阅**

1. 用户上传合同，模型先 `file.list` / `file.read` 看素材，不先开模板。
2. 判断信号：签约前、付款/验收/违约条款 → `knowledge.pack(query="合同 审阅")`。
3. 候选命中 `KB-CONTRACT-01`，先看 `scope.signals` 是否真的对得上；对得上再 `pack_id` 打开。
4. 按合同原文逐条核，不拿包里的「常见条款」当合同事实；缺的条款标「合同未约定」。
5. 要出审阅意见 → `doc.generate_report`；写权限门控看用户是否真的让生成。
6. 若用户问的是劳动合同 → 换 `KB-RESUME-03`；要正式法律意见 → 说明不代做，建议法务/律师。

**分镜 B：周报/月报**

1. 用户给零散记录/项目进展，模型先读素材，判断「周期性汇报」。
2. `skill.route("周报")` 命中 `weekly-report` 才 `skill.open`；没命中就不硬开。
3. 知识包线看 `KB-SUM-02` 的 `signals`「周报/月报、结论先行、偏差」；对得上再打开模板。
4. 按用户真实数据填「结果/偏差/下周承诺」，不用示例数字。
5. 需要 Word 成稿 → `doc.generate_report`；只聊天回答就不落盘。

**分镜 C：汇报 PPT**

1. 用户要「给领导汇报」，先判断受众、时长、结论；必要时先 `outline-first`。
2. 结构走 `KB-PRESENT-01` 或 `KB-PPT-01`；视觉走 `KB-PPT-02` / `ppt-layout` 技能。
3. 只有确实要生成文件时才调 `doc.generate_report`（pptx）；写权限门控按本轮授权。
4. 如果用户只是问「怎么讲」，不生成文件，改用 `KB-SPEECH-01`。

**分镜 D：图片/视频编辑**

1. 用户说「把这张图调亮」，先看本轮有没有图片/视频上传。
2. 没有素材 → 能力门禁拦 `media.edit_image`，提示先 `file.list` 或让用户上传；不凭空生成占位图。
3. 有素材 → `media.inspect` 看尺寸/格式 → `media.edit_image` / `media.edit_video`。
4. 要渲染 Remotion 成片 → 先 `code.run_python` 建工程，再 `media.render_video`；门禁允许这条链。

**分镜 E：论文排版**

1. 用户说「帮我把这份报告排一下」→ 没有论文信号，`doc.format_thesis` 被门禁拦下，建议 `doc.generate_report`。
2. 用户说「毕业论文按学校模板排版」→ `TaskFrame` 或关键词命中，允许论文工具；先 `KB-THESIS-01` 看学校模板与版式，再 `doc.format_thesis`。
3. 学校模板与知网画像冲突时，学校模板优先；缺模板就说明缺什么，不假装有。

## 8. 自动体检与调用门禁测试

### 8.1 知识包自动体检

`backend/app/services/knowledge_review.py` 的默认体检线：

- 结构：标题、摘要（≥30 字）、≥3 章、每章正文 ≥80 字、全篇 ≥600 字、≥1 来源、≥1 资料；
- 来源：合法 URL、默认 https、至少一条国内可访问、第一条不能是国外站；
- 内容：不能有 TODO/待补充/待完善/占位符/xxx/模板变量；
- 查重：与已有包正文 Jaccard >55% 提示重复；
- 标签少于 3 个只提醒。

这些数字是工程护栏，只挡「明显没写完、来源打不开、内容高度重复」，不判断内容是否专业、是否好用。主题确实需要不同篇幅或来源结构时，先判断内容是否成立，再决定改包或调整体检线；不要把体检线当内容评审的终审，也不要为了过线硬凑字数。

`backend/tests/test_knowledge_pack_gate.py` 把体检线变成 CI 的自动执行：批量审 + 逐文件审 + id/文件名一致性 + 字段完整性。

### 8.2 能力门禁测试

新增 `backend/tests/unit/test_capability_gate.py`，覆盖：

- 不相干技能被拦并给候选；
- `reason` / `route` 可覆盖；
- 停用技能被拦；
- 知识包相关性、`reason` 覆盖、已打开包放行；
- 无媒体素材时媒体编辑被拦、有 `.png` 上传放行；
- 非论文任务调论文工具被拦、论文信号放行；
- 还有一句没问完时 `doc.generate_report` 被拦、`file.read` 放行。

### 8.3 验证结果

| 检查 | 结果 |
| --- | --- |
| 后端单测 `pytest backend/tests/unit -q` | **1065 passed, 5 skipped**（上轮 1060 + 新增 5） |
| 知识包门禁 `pytest backend/tests/test_knowledge_pack_gate.py -q` | **45 passed**（42 包参数化 + 3 条结构测试） |
| 前端 `npm run typecheck` | 通过 |
| 前端 `npm run build` | 通过，产物 `dist/assets/index-Cmoe2W3a.js`（gzip 460.13 kB） |
| 前端知识包测试 `npx vitest run src/features/knowledge/knowledgePacks.test.ts` | **20 passed** |
| `ruff check` 改动文件 | 通过 |
| 服务健康 `/api/health` | `mode=real`、`provider=deepseek`、`model=deepseek-flash`、`degraded=false`、`tools=33`、15 技能 |
| system prompt | 59508 字符；`HAS_MAP/HAS_PACK/HAS_SKILL/HAS_PACK_TOOL/HAS_RULE/HAS_HUMAN/HAS_MAP_HUMAN/HAS_ASK/HAS_CARE/HAS_NO_GUESS` 全 true |
| `knowledge.pack(query="邮件")` | 返回 `KB-MAIL-01`、`KB-MAIL-02`、`KB-MEET-01` |
| `knowledge.pack(pack_id="KB-MAIL-01")` | 可展开，含 `signals` 提示与模板正文 |

### 8.4 对话测试状态（2026-12-07 18:40）

- DeepSeek 余额接口实测：`is_available=false`、`total_balance=-0.00`，当前无法跑真实模型对话。`/api/health` 的 `mode=real` 只表示 Key 和接口地址齐备，不代表账户有余额。
- 用隔离的 mock 服务跑了 10 条对话（会议纪要、周报、PPT、合同、论文排版、普通报告、无图编辑、英文邮件、会议纪要转 Word、模糊请求）。结果全部走 `file.list → file.read`，涉及成文的都生成「工作周报」DOCX；没有任何一条调用 `knowledge.pack` 或 `skill.open`。
- 结论：`MockEngine` 是固定周报脚本，不读能力地图、不经过真实模型选择，无法验证这轮能力地图、`scope` 信号和调用门禁。真实对话测试要等 DeepSeek 充值后再跑。
- 测试脚本和场景已备好：`E:\office_agent_review\dialog_tests\cases.json`、`E:\office_agent_review\dialog_tests\run.py`；模拟记录在 `E:\office_agent_review\mocktest\mock-dialog-report.md`。

## 9. 以后加知识包

完整做法和判断依据在 `docs/knowledge-pack-sop.md`。这里只给一个可调整的推荐顺序，不是必须逐条照抄的流水线：

1. **先定边界**：复用已有分类；确实装不下再开新分类，并想好页面领域归属。先写清「不做什么」，比写「还能做什么」更重要。
2. **写最小可用内容**：`scope` 五字段 + 三章左右正文 + 一份能改的资料 + 一条国内 https 来源。资料正文写「用法」，模板提醒按素材改，不暗示原样填满。
3. **按改动范围自检**：只改文案就跑内容体检；新增包再加前端 typecheck/build；改了读取层或分类边界再加后端相关单测。体检不过时先看提示指向哪里：缺内容就补，规则不适配就调规则，别为了过线把内容改坏。
4. **接进 Agent**：页面打开专题包确认章节/资料/来源；`knowledge.pack` 按 mtime 自动识别，不用重启。新分类建议在 `capability_catalog._CATEGORY_SCOPE` 补分类级边界，不补也能跑。
5. **打包前确认**：`packaging/office_agent.spec` 的 packs datas 仍在；这条不是新增包才要做的，是每次改打包方式都要看一眼。

## 10. 风险与遗留

- **地图长度**：42 包 + 15 技能 + 33 工具已到 59508 字符 system prompt；继续扩包/扩技能需要压缩分类行或分层注入，否则会接近 `MAX_MAP_CHARS`。
- **分类级边界手工维护**：`_CATEGORY_SCOPE` 是手写的 20 类边界；新增分类未补时会退回第一个包的 `scope`，能用但不稳定。
- **门禁覆盖不完整**：只覆盖技能、知识包、媒体编辑/渲染、论文工具，以及「待问状态下不许落盘」的几类写动作；其他插件靠参数校验与写权限门控。子智能体内部调用绕过引擎门禁。
- **反思自学习未做**：用户明确要求暂缓，本轮未设计未实现。
- **缺口记录未做**：用户明确「先不要动」。
- **审批与授权保持只读**：本轮未加写操作。
- **真实对话测试未完成**：DeepSeek 余额为 0；mock 引擎不触发能力地图/技能/知识包，只能验证 SSE 和产物落盘。真实模型下的选线准确率、模板灵活度和门禁误拦率尚未验证，等充值后按 `E:\office_agent_review\dialog_tests\run.py` 跑。
- **RAG 与专题包仍分离**：`knowledge.search` 不索引 42 个专题包；要全文检索需另行灌入语料，当前设计是「包走 `knowledge.pack`，语料走 `knowledge.search`」。

## 11. 同批前端改动（知识库 / 设置页）

这一轮前端只做「让知识包和设置页更稳、更安静」，没有新增页面。

- `frontend/src/features/knowledge/KnowledgePage.tsx`：领域卡删除「上翻/下翻」两个胶囊按钮，改为底部渐隐；卡片高度不再被按钮挤占。
- `frontend/src/features/knowledge/KnowledgePackModal.tsx`：
  - 资料预览按类型分流：有 `table` 的 `.csv` 走自研 `renderTable()`，其余走 `renderTextDoc`，不再把一屏 `- [ ]` Markdown 原样丢给用户；
  - 来源徽标从品牌蓝改为中性灰：深链用 `border-line/70 bg-surface-sunken text-muted`「直达正文」，普通国内来源用 `bg-surface text-faint`「国内可访问」；
  - `isDeepLink()` 判定深链，避免把首页/栏目链接标成「直达正文」；
  - 宽表 `nowrap` + 压紧字号，10 列台账不再塌成一列；报销台账从 10 列减到 9 列。
- `frontend/src/features/settings/SettingsPage.tsx`：左栏 6 项带状态（`flash` / `3 分钟` / `深色` / `C:\` / `27 包` / `0.2.0`），宽度加到 `13.5rem` 解决「模型与…」省略号；模型区块合并成一个面板；降级链收窄到 `26rem`；数字与单位放进同一容器保证同底色；审批与授权只读（读 `settings.approval_timeout_seconds` 显示「180 秒 · 3 分钟」，不接表单、不触发 save）。
- `frontend/src/styles/tokens.css`：`.prose-docx table` 样式；宽表 `nowrap` 与压紧字号。
- `frontend/src/features/skills/usePlugins.ts`：`knowledge` 插件组加入 `knowledge.pack`，插件页不会多出一个同名陌生分组。
- `frontend/src/features/knowledge/knowledgePacks.ts`：新增「沟通与协作」「语言与调研」两个领域，把「邮件与会议 / 项目管理 / 培训与演讲」和「翻译与本地化 / 调研与数据」收进去；「工作总结」并入「公文与汇报」。当前共 **10 个领域**，新分类不再掉进兜底「其他」。`knowledgePacks.test.ts` 20 条全过。

> 设置页左栏的包数是 `KNOWLEDGE_TOTAL_PACKS`，由 `knowledgePacks.ts` 按 import 的 JSON 数量自动计算；新增包并构建后自动从 27 变为 42，不需要手改常量。

## 12. 改动文件索引

| 文件 | 改动 |
| --- | --- |
| `backend/app/services/capability_catalog.py` | 能力地图、20 类分类边界、地图规则、新分类 |
| `backend/app/domain/pack_library.py` | 包读取层、目录探测、mtime 缓存、词面匹配 |
| `backend/app/domain/capability_gate.py` | 新增：技能/知识包/媒体/论文调用前门禁 |
| `backend/app/tools/builtin/knowledge.py` | 新增 `knowledge.pack`、`reason` 参数、scope 输出、候选状态 |
| `backend/app/tools/builtin/skill.py` | `skill.open` 增加 `reason`、停用拦截、打开状态；`skill.route` 记录候选 |
| `backend/app/tools/spec.py` | `ToolContext` 增加 `skill_routes/opened_skills/pack_candidates/opened_packs` |
| `backend/app/agents/real_engine.py` | 插入能力门禁、拦截事件与 tool message、`_capability_blocks`；发问前调用 `clarify_question`，并接住 `ask_default` |
| `backend/app/agents/reading.py` | 新增 `ask_focus/ask_why/ask_default`，`question_is_specific()`、`clarify_question()`；`needs_confirm` 覆盖缺信息场景 |
| `backend/app/prompts/system.md` | 「说人话」增加追问质量标准：只问会改变结果的事、不问「你想怎么做」、同一件事只问一次 |
| `backend/app/tools/builtin/file.py` | `file.list` 明确「用户没点名就先给清单」；无素材时不再暗示按默认模板生成 |
| `backend/tests/unit/test_capability_gate.py` | 新增 7 条门禁测试（含待问状态下写动作被拦） |
| `backend/tests/unit/test_reading.py` | 新增空问法识别、追问补全、`ask_focus` 解析测试 |
| `frontend/src/features/knowledge/knowledgePacks.ts` | `scope` 增加 `signals/requires/handoff` 类型 |
| `frontend/src/features/knowledge/packs/*.json` | 27 存量包补 scope，新增 15 包，共 42 |
| `docs/knowledge-pack-sop.md` | 新增：知识包字段、scope 写法、加包流程、体检提示处理与追问口径 |
| `docs/knowledge-extension.md` | 更新专题包章节到 42 包与 `knowledge.pack` |
| `packaging/office_agent.spec` | 已有 packs 副本 datas，打包版仍可读 |
