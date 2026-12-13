# 16 · 知识包与准入审查门禁

> 面向**要往知识库里灌内容的人**。知识库页面上的每个知识包，从内容到来源链接，
> 都要先过两道门才允许存在：内容门禁（离线，CI 跑）和链接体检（联网，手动跑）。
>
> 事实来源以代码为准：
> - 规则本体：`backend/app/services/knowledge_review.py`
> - 内容门禁 CLI：`backend/scripts/review_knowledge_packs.py`
> - 链接体检 CLI：`backend/scripts/check_knowledge_links.py`
> - 内容本体：`frontend/src/features/knowledge/packs/*.json`
> - 页面：`frontend/src/features/knowledge/KnowledgePage.tsx`、`KnowledgePackModal.tsx`

---

## 1. 为什么内容要放 JSON，而不是继续放在前端 TS 常量里

最初的写法是把 19 个知识包写成 `frontend/src/features/knowledge/knowledgePacks.ts` 里的常量。
问题出在「审查」上：**后端门禁读不到前端常量**。

后端脚本没法 `import` 一个 TS 文件（除非在脚本里塞一套 esbuild 打包流程），
于是门禁只能写成「前端自己判断」，那就不叫门禁了——页面说什么就是什么，
判定发生在内容入库**之后**，而这正是要防的事。

现在的做法是内容外置：

```
frontend/src/features/knowledge/packs/*.json   ← 内容的唯一真相
        │
        ├── 前端：import.meta.glob('./packs/*.json', { eager: true })
        ├── 后端：review_knowledge_packs.py 直接读同一批文件
        └── CI  ：test_knowledge_pack_gate.py 断言全库一次过审
```

一份内容、三边同读。文件名带 `01-`～`42-` 顺序前缀，这个顺序就是页面上的展示顺序
（`01-kb-word-01.json` → `02-kb-word-02.json` → … → `42-kb-handover-01.json`）。

**新增一个知识包 = 新增一个 JSON 文件。** 不需要动任何 TS 常量、注册表或路由。

文件结构（字段与前端 `KnowledgePack` 类型一一对应）：

```jsonc
{
  "id": "KB-WORD-01",              // 必填，且必须与文件名（去掉顺序前缀）一致
  "title": "…",
  "summary": "…",                  // ≥30 字，≤200 字
  "scope": {                       // 边界与调用信号；不是广告词
    "solves": "能解决什么",
    "notFor": "做不到什么",
    "signals": ["用户说……", "素材里有……"],
    "requires": ["用之前要先拿到的素材"],
    "handoff": "不适用时换哪条线"
  },
  "category": "…",                 // 页面上的分类
  "domain": "…",                   // 页面上的领域（决定领域筛选）
  "audience": "职场人",
  "updatedAt": "2026-12-06",
  "readMinutes": 6,
  "tags": ["…"],                   // ≥3 个
  "sections": [                    // ≥3 节，每节有 heading / body / bullets
    { "id": "…", "heading": "…", "body": ["…"], "bullets": ["…"] }
  ],
  "sources": [                     // ≥1 条，见第 3 节
    { "title": "…", "publisher": "…", "url": "https://…", "note": "…", "origin": "cn" }
  ],
  "resources": [                   // ≥1 份，见第 4 节
    { "name": "…", "filename": "…", "description": "…", "content": "…" }
  ]
}
```

---

## 2. 内容门禁：判定发生在入库之前

规则本体在 `backend/app/services/knowledge_review.py`，判定分三档，和页面上的语义色一致：

| 结论 | 含义 | 页面表现 |
|---|---|---|
| `pass` | 全部达标 | 详情里显示「已过审」；卡片上不显示（不刷屏） |
| `warn` | 有可接受的小瑕疵，允许入库但记录下来 | 卡片显示「有提醒」 |
| `fail` | 硬伤，不许入库 | 卡片显示「未通过」 |

### 2.1 规则清单

| code | 严重度 | 含义 |
|---|---|---|
| `no_title` / `no_summary` | fail | 缺标题或摘要 |
| `title_too_long` / `summary_too_long` | warn | 标题 >60 字、摘要 >200 字 |
| `summary_too_short` | fail | 摘要 <30 字，读者点进来前判断不了这条讲什么 |
| `too_few_sections` | fail | 少于 3 个章节，一段话撑不起一个专题 |
| `no_heading` / `empty_section` | fail | 章节缺标题或没正文 |
| `thin_section` | fail | 单节正文 <80 字 |
| `no_bullets` | warn | 章节没有要点清单 |
| `too_short` | fail | 全篇正文 <600 字 |
| `no_source` / `no_source_title` / `no_source_url` | fail | 没有来源，或来源缺标题/链接 |
| `bad_url` | fail | 链接不合法 |
| **`insecure_source`** | **fail** | **来源用了 `http://` 明文链接** |
| `mislabeled_source` | fail | 把国外站点标成国内来源 |
| `no_cn_source` | fail | 所有来源都是国外站点 |
| `global_first_source` | warn | 第一条来源是国外站点（读者第一个点的就是它） |
| `no_resource` / `no_resource_name` / `empty_resource` | fail | 没有可下载资料，或资料缺名称/内容为空 |
| `few_tags` | warn | 标签少于 3 个，检索时不易被命中 |
| `placeholder` | fail | 正文留着 TODO / 待补充 / `{{…}}` 这类半成品痕迹 |
| `duplicate_title` / `duplicate_content` | fail | 与已有知识包同名或正文重合度 >55% |

### 2.2 几条规则的取舍（改之前先想清楚）

**「是不是国内站点」以作者标注的 `origin` 为准，再用已知国外站点名单反查。**
为什么不单看域名后缀：`browser.qq.com`、`www.cnki.net`、`co2.cnki.net` 确实是国内站，
但既不是 `.cn` 也不是 `.gov.cn`，按后缀判断只会把真来源误判成国外；
反过来 `microsoft.com` 被人标成 `cn`，按后缀是抓得到的，所以保留这道反查。

**`global_first_source` 只看第一条。**
早先的版本对每条国外来源都报一次警，结果 19 个包里 6 个被标「有提醒」，
真正该看的信号被淹了。改成只看第一条是否国外 + 国内来源与国外来源并存即放行后，
42 个包全部干净通过（0 提醒）。

**`insecure_source` 判 fail 而不是 warn。**
这不是洁癖：Edge / Chrome 默认开启「始终使用安全连接」，
`http://` 页面直接 `ERR_BLOCKED_BY_CLIENT`，读者点「参考来源」只会看到加载失败。
既然同一个权威站点通常都有 https 版本，就要求填 https。

### 2.3 怎么跑

```powershell
# 审查当前全部知识包（人话输出）
.\.venv\Scripts\python.exe backend\scripts\review_knowledge_packs.py

# 新增知识包时先过这一关
.\.venv\Scripts\python.exe backend\scripts\review_knowledge_packs.py --file frontend\src\features\knowledge\packs\24-kb-xxx-01.json

# 机器可读（CI 用）
.\.venv\Scripts\python.exe backend\scripts\review_knowledge_packs.py --json
```

**坏文件不许跳过。** 读不出合法 JSON 就直接失败退出——跳过一个坏文件，
等于让它绕过门禁进库，这正是这道门要防的事。

CI 里由 `backend/tests/test_knowledge_pack_gate.py` 强制执行：

- `test_every_pack_passes_review`：全库一次过审，有不过的直接列出；
- `test_pack_files_are_well_formed`：字段齐、id 唯一、章节/来源/资料都在；
- `test_pack_id_matches_filename`：id 与文件名（去顺序前缀）一致；
- `test_single_pack_passes_review`：逐文件单独审（参数化 42 个）。

---

## 3. 来源链接体检：把「点开到底能不能看到东西」也变成可执行的检查

内容门禁查得出「链接写错了」，查不出「链接现在还通不通」。这中间隔着三件事：

1. `http://` 明文链接被浏览器直接拦掉；
2. 官方站点改版后旧地址变 404；
3. 链接能打开，但落地页讲的是别的东西（标题与正文对不上）。

第 3 条最坏——它不报错，只是悄悄给错东西。

所以另有一道**要联网**的体检：

```powershell
# 人话报告：逐条打开，列出状态码、落地页标题与问题
.\.venv\Scripts\python.exe backend\scripts\check_knowledge_links.py

# 不通过就返回非零（灌库流程里用）
.\.venv\Scripts\python.exe backend\scripts\check_knowledge_links.py --strict

# 只查某一个包
.\.venv\Scripts\python.exe backend\scripts\check_knowledge_links.py --file frontend\src\features\knowledge\packs\22-kb-contract-01.json
```

### 3.1 判定分三档

| 标记 | 含义 | 算不算坏 |
|---|---|---|
| `OK` | 状态正常，且落地页讲的是这条来源 | — |
| `??` | **待人工确认**：403 反爬、本机 OpenSSL 版本问题 | 不算 |
| `BAD` | 404 / 连接失败 / 标题对不上 | 算 |

### 3.2 为什么标题比对这么啰嗦

「来源标题」和「落地页标题」不是一回事，硬比会得到一堆假警报：

- **只查文档型来源**：标题里带「法/条例/规定/办法/通知/公告/规范/标准/规则/格式/文档」才查；
  带「帮助/指南/中心/系统/库/首页/入口」的入口型来源一律放过
  （把「WPS 文字官方帮助」拿去比「WPS 服务中心」，只会得到一条没意义的警报）。
- **去掉括号里的补充说明**：「（法律全文）」「（2012 年修正）」这类尾巴不算文档名。
- **按字符覆盖率判断**，阈值 0.75：政府站点的标题常带「_中国政府网」「_国务院公报」这类前后缀，
  精确相等必然全判错配。
- **落地页标题太短就放弃比对**（<8 字）：「政策法规」「最新文件」是栏目名不是文档名。
- **看 `<h1>` / `<h2>`**：税务总局政策法规库把 `<title>` 写成框架页的名字，
  真正的文档名只在正文标题里。
- **正文兜底**：标题全都对不上时，再看正文有没有覆盖来源标题的九成字符——
  框架页站点靠这条兜住。

宁可漏报也不要每次体检都报一堆假警报：一份满是假警报的报告，读者三秒就不看了。

---

## 4. 可下载资料：一个知识包至少要给一份能直接用的东西

`resources` 里的每一项都要有 `name` / `content`。页面上的「可下载资料」会按
`resourceFormats()` 统一生成多种格式，读者不用先下载一个 `.md` 再自己想办法打开：

| 格式 | 给什么场景 |
|---|---|
| `.md` | 要改、要贴进别处的读者 |
| `.txt` | 只用记事本打开的场合 |
| `.html` | 直接在浏览器里看的场合 |
| `.csv` | 表格类资料（清单、台账） |

清单类资料一定要声明 `csv`——测试里有一条专门钉这个：
取到的第一个带表格的资料正是清单类，工厂没声明 `csv` 时它就没有 csv 格式。

---

## 5. 页面上的审查呈现

| 位置 | 组件 | 表现 |
|---|---|---|
| 工具条 | `KnowledgeReviewSummary` | 整库概览 chip |
| 知识包卡片 | `KnowledgeReviewBadge` | 只在 `warn` / `fail` 时亮出（`pass` 不刷屏） |
| 详情弹窗 | `KnowledgePackModal` 的「准入审查条」 | `pass` 显示核对结论；`warn`/`fail` 列出具体意见 |

前端调用 `POST /api/v1/knowledge/review`，请求体是 `{ packs: [...] }`（一次最多 60 个），
响应里的每一项都带 `pack_id`——标题可能重复，页面靠 id 对回卡片。

**审查失败时静默处理**：宁可页面上没有标记，也不能给一个假的「全部通过」。
批量审查失败就当作没审查过。

---

## 6. 一次真实的排查记录

用户反馈「参考来源点开加载失败」。实拍（Playwright + Edge，1440×900）定位到根因
**不是代码没绑上，而是协议**：

```
直接打开来源 URL => ERR_BLOCKED_BY_CLIENT at http://www.npc.gov.cn/...
同一弹窗里的 https://www.cac.gov.cn/... => status=200
```

`www.npc.gov.cn` 不支持 https（curl 返回 000），所以只能换镜像。四条链接的最终去向：

| 原来 | 换成 | 为什么 |
|---|---|---|
| `http://www.npc.gov.cn/…/劳动合同法` | `https://www.shantou.gov.cn/…/post_799906.html` | 市人社局转载的 **2012 年修正**全文，比 2007 原文新 |
| `http://www.npc.gov.cn/…/个人信息保护法` | `https://www.cac.gov.cn/2021-08/20/c_1631050028355286.htm` | 国家网信办全文 |
| `http://www.npc.gov.cn/…/数据安全法` | `https://www.cac.gov.cn/2021-06/11/c_1624994566919140.htm` | 国家网信办全文 |
| `http://www.npc.gov.cn/…/民法典` | `https://www.shenzhen.jcy.gov.cn/…/post_1957037.html` | 检察院全文（11 万字，含第一千二百六十条） |

链接体检随后又抓出三条**真错配**（能打开，但讲的不是这条来源）：

| 来源 | 原来指向 | 换成 |
|---|---|---|
| 党政机关公文处理工作条例 | `gov.cn/zhengce/2012-04/16/…` → **404** | `gov.cn/gongbao/content/2013/content_2344541.htm`（国务院公报全文） |
| 中央和国家机关会议费管理办法 | 财政部**新闻稿** | `gov.cn/gongbao/content/2013/content_2509241.htm`（办法全文） |
| 发票管理办法 | 税务总局**栏目首页** | `gov.cn/gongbao/2024/…/content_6945583.html`（现行办法全文） |

还有一条**标题与内容错配**：`cac.gov.cn/2021-08/20/c_1631049984897667.htm`
的落地页标题其实是《汽车数据安全管理若干规定（试行）》，
而我们把它标成了《常见类型移动互联网应用程序必要个人信息范围规定》——
读者点进去拿到的是另一份文件。已换成中国政府网政策库里的对应原文。

最终 31 条来源链接在真浏览器里逐条打开，**全部 200**。
