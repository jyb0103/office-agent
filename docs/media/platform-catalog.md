# 媒体素材平台目录（RAG 参考）

按用途分组；接入前先看 `docs/media/README.md` 的选源红线与许可要求。本目录只列平台与用途，不提供抓取脚本；能走官方 API 的优先走 API。

## 1. PPT 模板与设计参考

| 类型 | 平台 |
| --- | --- |
| 模板站（海外） | Slidesgo、SlidesCarnival、SlidesMania、PresentationGO |
| 模板站（国内） | OfficePLUS、稻壳儿、包图网、觅知网、千图网、演界网、优品PPT、第一PPT |
| 在线设计/生成 | Canva、Pitch、Gamma、Beautiful.ai、Figma Slides、站酷、花瓣 |
| 图标 | Iconfont、Flaticon、Lucide、Heroicons、Tabler、Iconify API、unDraw、Storyset、Open Doodles、Humaaans、Blush |
| 配色 | Coolors、Color Hunt、Adobe Color、中国色 |
| 数据可视化 | ECharts、Datawrapper、Flourish |
| 代码参考 | PPTist、Slidev、reveal.js、Marp、PptxGenJS、python-pptx、Apache POI XSLF、LibreOffice headless |

制作提示：模板只借版式与配色思路，不搬运付费素材；本系统默认用代码原生渲染（python-pptx + 主题色板），避免模板版权风险。

## 2. 图片素材与 AI 图像

| 类型 | 平台 |
| --- | --- |
| 免费图库（海外） | Unsplash、Pexels、Pixabay、Wikimedia Commons、Openverse、Burst、Kaboompics、StockSnap、Reshot、ISO Republic |
| 图库（国内） | 视觉中国、站酷海洛 |
| AI 生图 / 改图 API | OpenAI Images、Google Gemini（Nano Banana）、火山方舟 Seedream / SeedEdit、阿里百炼通义万相、腾讯混元、硅基流动、fal.ai、Replicate、BFL FLUX、Stability AI、Ideogram、Recraft |
| 本地处理 | Pillow（已用于 media 工具）、OpenCV、rembg、SAM 2、Real-ESRGAN、ImageMagick |

本系统已接入的语义改图 adapter：`openai`、`volcengine`、`gemini`；其他平台可在 `image_edit_provider.py` 新增 adapter 后按同一工具调用。

## 3. 视频素材、音频与生成

| 类型 | 平台 |
| --- | --- |
| 视频素材 | Pexels Videos、Pixabay Videos、Coverr（REST + MCP：`https://mcp.coverr.co/mcp`）、Mixkit、Videvo、Mazwai、Life of Vids、NASA、Internet Archive、爱给网 |
| 音乐 / 音效 | Pixabay Music / SFX、Free Music Archive、Freesound、Chosic、Uppbeat、耳聆网、ElevenLabs |
| 本地视频工具 | FFmpeg（`media.edit_video`）、PyAV、Remotion（`video.py` + `media_render.py`）、Motion Canvas、Manim、MoviePy、PySceneDetect |
| 语音转写 / 合成 | Whisper、faster-whisper、WhisperX、FunASR、SenseVoice、CosyVoice、F5-TTS |
| 视频生成 API | 可灵 Kling（`api-beijing.klingai.com`）、即梦 / Seedance（火山方舟）、Vidu、海螺 MiniMax、通义万相、Runway、Luma、Pika、Google Veo、OpenAI Sora、fal.ai、Replicate |

## 4. 多模态与解析评测

| 类型 | 项目 / 平台 |
| --- | --- |
| 开源 / 本地模型 | HF、ModelScope、Ollama、vLLM、LM Studio；Qwen-VL、InternVL、MiniCPM-V、LLaVA、GLM-4V、Gemma / PaliGemma、Llama 4、Pixtral |
| 云端模型 | OpenAI、Anthropic、Google AI Studio / Vertex、阿里百炼、火山方舟、智谱、腾讯混元、硅基流动、OpenRouter、Together、Groq、Replicate / fal.ai |
| 协议 | OpenAI 视觉 `image_url`、Responses `input_image` / `input_audio`、Anthropic Messages image/document、Gemini inline_data / file_data、MCP、LiteLLM、OpenAI 兼容三要素 |
| 文档解析 | MinerU、Docling、Marker、olmOCR、PaddleOCR、PyMuPDF、unstructured |
| 评测基准 | MMMU、MathVista、DocVQA、ChartQA、SlideVQA、Video-MME、VBench、VLMEvalKit、OpenCompass |

本系统实现：OpenAI 兼容 `image_url` 多模态输入；`media_context.py` 生成图片/视频故事板与跨模态清单；MCP 客户端支持 stdio 与 Streamable HTTP。

## 5. 生成侧当前落地清单

- PPT：主题自动推断（13 套调色板）+ 10 类版式（cover/bullet/two_col/image/timeline/matrix/gallery/chart/quote/outro）。
- 视频：5 套 Remotion 模板 + `media.create_video` + 会话素材通道 + 静帧预览。
- 图片：本地裁剪/调色/旋转/水印/风格化 + 三 provider 语义改图。
- 多模态：最多 4 张图；视频 4 格带时间码故事板；跨模态对照清单。
- MCP：stdio + Streamable HTTP；tools / resources / prompts；环境变量展开与公网校验。