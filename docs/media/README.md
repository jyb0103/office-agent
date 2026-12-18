# Office Agent 媒体内核：素材来源、许可与接入说明

本目录把《智能体参考素材清单》中真正影响决策的部分沉淀为可查文档；运行时由
`backend/app/prompts/packs/` 下的提示词包按关键词注入（`ppt-design`、`video-production`、
`media-sources`、`multimodal-analysis`、`mcp-tools`）。

## 1. 代码映射

| 能力 | 文件 | 说明 |
| --- | --- | --- |
| PPT 主题推断 / 版式词表 | `backend/app/services/slide_lexicon.py` | `infer_theme` / `explain_theme`；`timeline` / `matrix` / `gallery` 版式 |
| PPT 生成与版式渲染 | `backend/app/services/pptx_utils.py`、`backend/app/tools/builtin/doc.py` | `doc.generate_report` 支持 `{cover}` `{bullet}` `{two_col}` `{timeline}` `{matrix}` `{gallery}` `{image}` `{chart}` |
| 视频模板与规范归一化 | `backend/app/services/video_templates.py`、`backend/app/templates/video/deck_root.tsx` | `promo` / `story` / `data` / `social` / `tutorial` 五套模板 |
| 视频成片工具 | `backend/app/tools/builtin/video.py`、`backend/app/services/media_render.py` | `media.create_video`（spec + assets）；`media.render_video` 支持 `assets` 映射 |
| 图片本地处理 / 语义编辑 | `backend/app/tools/builtin/media.py`、`backend/app/services/image_edit_provider.py` | `media.edit_image` / `edit_image_nl`；`edit_image_ai` 支持 `openai` / `volcengine` / `gemini` |
| 多模态上下文 | `backend/app/services/media_context.py` | 当前轮图片最多 4 张；视频拼 4 格带时间码故事板；附跨模态对照清单 |
| MCP | `backend/app/mcp/client.py`、`backend/app/tools/builtin/mcp.py` | stdio + Streamable HTTP；tools / resources / prompts 读取 |

## 2. 选源红线（必须遵守）

1. **优先官方 API / 官方公开接口**：不为图库、模板站写爬虫，不绕过登录、付费、水印或 robots。
2. **素材留痕**：外部素材落库或引用时记录 `source_url`、`license`、`author`、`fetched_at`、`local_path`（若下载）。
3. **署名要求**：Pexels 标来源与摄影师；Pixabay 标来源；Unsplash 标来源且不得原样转售或搭建竞品图库；CC BY / CC BY-SA 必须署名并注明许可（SA 有传染性，商用谨慎）。
4. **AI 生成内容**：记录 `provider`、`model`、`prompt`、`seed`（若可得）；国内发布场景提示按平台规则添加显式 AI 标识；不得把 AI 生成伪装成实拍记录。
5. **本地优先**：用户上传/会话产物 > 本地生成图形图表 > 有许可记录的外部素材 > 生成式 API；找不到合规素材就说明缺口，不凑来源不明的图。

## 3. 抓取/生成结果记录格式（建议 JSONL：`data/media_sources/`）

```json
{
  "source": "pexels",
  "source_url": "https://www.pexels.com/photo/...",
  "license": "Pexels License",
  "author": "Photographer Name",
  "fetched_at": "2026-12-18T10:00:00+08:00",
  "local_path": "data/media_sources/pexels/abc.jpg",
  "used_in": "artifact_id_or_thread_id"
}
```

AI 生成 sidecar 至少包含：`provider`、`model`、`prompt`、`size`、`created_at`、`source_asset`（编辑时）、`output_artifact`。

## 4. 图片编辑 Provider 配置

`IMAGE_EDIT_PROVIDER`（默认 `openai`）：

| provider | 默认地址 | 接口形态 | 适用 |
| --- | --- | --- | --- |
| `openai` | 必须填 `IMAGE_EDIT_BASE_URL` | `POST /v1/images/edits`，multipart 上传 `image` | OpenAI、硅基流动及其他兼容网关 |
| `volcengine` | `https://ark.cn-beijing.volces.com/api/v3` | `POST /images/generations`，JSON 内 `image` 为 data URL | 火山方舟 Seedream / SeedEdit（即梦同源模型） |
| `gemini` | `https://generativelanguage.googleapis.com/v1beta` | `POST /models/{model}:generateContent`，`inline_data` | Gemini / Nano Banana 图像编辑 |

通用配置：`IMAGE_EDIT_API_KEY`、`IMAGE_EDIT_MODEL`、`IMAGE_EDIT_TIMEOUT_SECONDS`（默认 120）。
未配置时 `media.edit_image_ai` 返回 `image_edit_provider_unavailable` 并引导用 `media.edit_image_nl`；不会用滤镜冒充语义编辑。
所有 provider 请求前走 `validate_outbound_url`，结果 URL 逐跳校验公网并限制 40MB。

## 5. 视频制作约定

- 模板选择：`promo`（宣传/发布）、`story`（故事/回顾）、`data`（数据解读）、`social`（竖屏短视频）、`tutorial`（教程培训，仅此场景默认使用教学语气）。
- `spec` 最多 14 个镜头、总时长 ≤150 秒；超出自动截断/压缩；缺封面/片尾自动补齐。
- 分镜引用会话素材：`{"type":"image","asset":"文件名或 artifact_id"}`，或通过 `assets={"别名":"文件名"}` 再写 `staticFile("assets/别名")`。
- 修改已有视频只改点名镜头，保留其他镜头/字幕/配乐；剪辑用 `media.edit_video`，配音用 `media.synthesize_voice` + `media.dub_video`。

## 6. MCP 配置约定

`MCP_SERVERS` 为 JSON 数组：

```json
[
  {"name": "local-tools", "transport": "stdio", "command": "python", "args": ["path/to/server.py"], "env": {"API_KEY": "${MY_KEY}"}},
  {"name": "remote-tools", "transport": "http", "url": "https://mcp.example.com/mcp", "headers": {"Authorization": "Bearer ${TOKEN}"}, "timeout": 30}
]
```

- `stdio` 命令仍受 `MCP_ALLOWED_COMMANDS` 白名单限制，参数禁止 `|`、`&&`、`;`；
- `http` 走 Streamable HTTP（Accept `application/json, text/event-stream`），自动携带 `Mcp-Session-Id`，地址须过公网校验、不跟随重定向；
- 工具：`mcp.servers` → `mcp.tools` → `mcp.call`（只读传 `read_only=true`）；`mcp.resources` → `mcp.read_resource` 只读读取服务器资源。

## 7. 许可速查

| 许可 | 商用 | 署名 | 备注 |
| --- | --- | --- | --- |
| CC0 / Public Domain | 是 | 不要求 | 仍建议记录来源 |
| CC BY | 是 | 必须 | 注明作者与许可链接 |
| CC BY-SA | 是 | 必须 | 衍生作品需同许可，商业项目谨慎 |
| Pexels License | 是 | 建议/按站规 | 不得原样转售 |
| Pixabay License | 是 | 建议/按站规 | 不得原样转售 |
| Unsplash License | 是 | 建议/按站规 | 不得原样转售、不得建竞品图库 |
| 国内模板/图库会员 | 按会员条款 | 按条款 | 不共享账号、不搬运站内资源 |
| AI 生成 | 按 provider 条款 | 标注 AI 生成 | 保留 provider/model/prompt |

> 具体条款以各平台最新官方文本为准；本表只做制作时的快速提醒。