# 知识库扩展说明

知识库不是只为 docx / pdf / xlsx 服务的格式工具箱。它把「一类办公资料」抽象成 **知识域（collection）**，文档只是其中一种载体；以后加制度、合同、项目记录、个人笔记、表格台账、会议转写、邮件、网页摘录时，都走同一条链。

## 新增一个知识域

先准备资料目录，再指定 `--collection` 灌入。`collection` 是稳定英文名，页面和 Agent 都按它过滤。

```powershell
cd C:\Users\16650\WorkBuddy\Worktrees\office-agent-mvp\master-d1f26b0f
.\.venv\Scripts\python.exe backend\scripts\ingest_knowledge.py `
  --no-defaults `
  --source "E:\knowledge\制度" `
  --collection policy
```

- 目录里可以混放 `.md` / `.txt` / `.docx` / `.pdf` / `.xlsx` / `.pptx` / `.html` / `.csv` / `.json` / `.srt` / `.vtt`。
- 每批只指定一个 `--collection`；多个知识域分多次灌入，互不覆盖。
- 新增知识域时加 `--no-defaults`，否则脚本会把项目 `docs/` 也带进这个域。
- 默认增量追加，按「来源 + 片段正文」哈希去重；`--reset` 会清空整个语料，只在新库初始化时用。
- 文档的 `kind` 由扩展名推断，但后端不限制取值；新增载体时只要产出文本块，检索、目录、打开原文、精确查找都不用改。

## 检索时会看到什么

- `GET /api/v1/knowledge/collections`：每个知识域的文档数、片段数。
- `GET /api/v1/knowledge/search?q=...&collection=policy`：只在制度域召回。
- `GET /api/v1/knowledge/outline?collection=policy`：只看制度域的目录。
- `GET /api/v1/knowledge/find?pattern=...&collection=policy`：在制度域做字面精确查找。
- Agent 工具对应 `knowledge_collections` / `knowledge_search` / `knowledge_outline` / `knowledge_find`，都带 `collection` 参数。

## 以后加非文本载体时

按下面的边界扩展，不要把格式判断塞进检索层：

1. **解析**：在 `backend/scripts/ingest_knowledge.py` 的 `collect()` 里为新的扩展名补一个解析分支，产出纯文本。
2. **类型**：在 `kind_of()` 里给一个稳定的 `kind`（例如 `email` / `meeting` / `table` / `image_ocr`）。
3. **定位**：如果新载体需要页码、单元格、时间戳等坐标，扩展 `Passage.locator` 和 API 的 `KnowledgeLocatorOut`，保留现有的 `file` / `section` / `block` / `start` 作为兜底。
4. **权限**：当前没有 ACL；接入企业共享库前，先在 `KnowledgeStore` 的过滤入口加租户 / 可见范围，不要只在前端隐藏。

这样新增内容只需要改「解析 + 类型 + 可选坐标」，页面、检索评分和 Agent 工具路由都不需要重写。

## 已经预留的位置

- **英文资料目录 / 独立项目**：各自建一个 `collection`（例如 `project-en`、`project-xxx`），不新增硬编码枚举；前端知识域列表从 `/knowledge/collections` 读。
- **翻译 / 会议转写**：`kind` 用 `translation` / `transcript`，`locator` 保留 `start` 作为时间戳或段落起点；检索、目录、打开原文沿用现有接口。
- **引用边界**：知识库返回的 `citation` 只用于智能体思考和聊天回复；写进用户文档正文时默认去掉 `[S3]` / `[K...]` 和来源落款，除非用户当次明确要求附出处。

## 前端专题知识包

`frontend/src/features/knowledge/packs/*.json` 是面向用户的专题库，不替代后端 RAG 语料。当前有 42 个知识包，覆盖 Word、Excel、PPT、PDF、公文、校对、论文、简历、数据安全、归档、合同、报销、图表、Python、邮件与会议、项目管理、工作总结、翻译与本地化、调研、培训与演讲等分类。每包带 3 个以上章节、可下载模板/参数表和公开来源链接；页面检索在本地完成，卡片点开是详情弹窗。

- 内容新增或改写只改 `packs/` 下的 JSON：`KnowledgePack` 固定 `sections` / `resources` / `sources` / `scope` 的形状，页面和详情弹窗按形状渲染。文件名带两位顺序前缀，这个顺序就是页面上的展示顺序。
- **新增/改写流程、字段标准、`scope` 写法、来源体检和常见退回原因**统一写在 [专题知识包操作流程](knowledge-pack-sop.md)。不要凭记忆改 JSON。
- 内容不是直接进库的：每个包都要过 [准入审查门禁](tech/16-knowledge-pack-and-review-gate.md)——内容门禁（离线，CI 跑）+ 来源链接体检（联网，手动跑）。不合规的包不许留在库里。
- Agent 读取专题包走 `knowledge.pack`，不再需要把 `packToMarkdown()` 灌进 RAG；`knowledge.pack` 与页面读同一批 JSON，按包 id / 章节 / 资料逐层展开，并给出 `scope` 的「能 / 做不到 / 信号 / 需要素材 / 换线」。
- 来源链接只写能公开访问的官方标准、政府/学校规范或软件官方帮助页；不要用虚构书名或搜索跳转链接充数。**必须是 `https://`**；第一条必须是国内可访问来源。

## 知网论文规则画像

论文格式、论文修改和论文翻译共用一份可更新的「知网学位论文风格画像」，不是把字号写死在提示词里。

```powershell
# 只用用户自己下载/授权的知网 PDF/DOCX；脚本不联网、不抓付费全文
.\.venv\Scripts\python.exe backend\scripts\update_cnki_corpus.py `
  --input "E:\knowledge\cnki_theses" `
  --dry-run
```

- 画像文件：运行期写到 `data/cnki_thesis/profile.json`；首次运行回退到 `backend/data/cnki_thesis/profile.json` 种子。
- 只聚合统计：章节编号、关键词数、摘要字数、参考文献类型分布、常见学术句式；样本原文仍留在用户目录，画像只保存文件名、哈希和计数。
- 查看当前画像：`GET /api/v1/knowledge/cnki-profile`；Agent 工具为 `doc.cnki_style_profile`。
- 规则优先级：学校模板 > 知网画像 > 通用默认。画像与学校模板冲突时不要覆盖学校规定。
- 新增/替换样本后运行一次脚本，`version`、`updated_at` 和 `corpus_stats` 会更新；论文工具下次调用自动读取新版本。


