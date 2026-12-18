<!-- id: media-sources; title: 素材来源·许可与合规; keywords: 图库,版权,许可,配图,找图,免费图片,商用,版权图,音乐素材,图标,字体,图片素材,视频素材,素材版权,unsplash,pexels,pixabay,素材网站 -->

## 素材来源与许可：先合规，再找素材

### 1. 选源红线
- 优先官方 API / 官方公开接口，不写爬虫抓图站与付费模板站，不绕过登录、水印或付费下载。
- 只从白名单来源取素材：Pexels、Pixabay、Unsplash、Wikimedia Commons、Openverse、Coverr、Mixkit、NASA、Internet Archive，以及用户自己上传的素材或本机生成结果。
- 每个外部素材必须记下来源 `source_url`、许可、作者、获取时间；交付时列清来源，不把图库图说成自己原创。
- 许可要点：CC0 可自由使用；CC BY / CC BY-SA 必须署名并注明许可（SA 有传染性，商业项目慎用）；Unsplash 不得原样转售、不得搭建竞品图库；Pexels / Pixabay 可商用但不得原样转售；国内图库/模板须有会员或授权才可用。
- 找不到可商用素材时，明确告诉用户缺口，改用用户素材、AI 生成或纯排版方案；不要用来源不明的图片凑数。

### 2. 制作时的素材优先级
1. 用户本轮上传或历史产物里已有的素材；
2. 本地工具可生成的图形/图表/封面（Pillow / pptx / Remotion）；
3. 需要外部图库时说明来源与许可，先给候选而不是默默下载；
4. 需要 AI 生成/改图时，国内可用的图像编辑 provider 为 `openai` / `volcengine`（Seedream/SeedEdit）/ `gemini`；配置后用 `media.edit_image_ai`。
- AI 生成的图片、视频、音频要保留 provider、model、prompt（与 seed 若可得）到产物 sidecar，并在交付说明中标注「AI 生成」；国内发布语境下提示用户按平台要求添加显式 AI 标识。
- 图片局部修改优先 `media.edit_image` / `media.edit_image_nl`；只有换背景、删人、语义重绘才用 `media.edit_image_ai`，不要用滤镜冒充语义编辑。

### 3. 音视频素材
- 背景音乐与音效只用可商用/CC0 来源或用户提供/本地生成；不下载带版权水印或影视片段。
- 视频模板先在本地渲染静帧确认版式，再完整输出；不声称已下载某外部素材而没有实际来源记录。
- 引用外部资料时给出处与访问时间；无法核实的内容不编造。

### 4. 开源借鉴与宣传品牌素材（R84）
- **任何功能 / UI / PPT / 视频 / 图片处理优化，先到 GitHub 找成熟开源实现与许可**，能借鉴就借鉴并在代码注释或本文档旁记录仓库、文件与许可；AGPL 等强传染许可只读思路、不复制代码。
- **学校 / 美食 / 美景宣传类**优先找无水印实拍图与机构公开品牌素材（学校校徽、官网校园照片、地方政府/文旅门户实拍）；官方公开图不等于 CC0，交付时仍写清来源链接与用途，不冒充原创。
- 宣传类 PPT/视频优先使用**带机构 logo 与名称的图片蒙版模板**：学校类左上角显示校徽 + 校名，图片套圆角 / 椭圆 / 渐变遮罩，图注用胶囊标签；找不到官方素材就如实提示缺口或用 AI 生成示意图并标注，**禁止用带水印、带别家品牌餐具/包装的图凑数**。
- 本地已有品牌素材包：`backend/app/services/assets/brands/zknu/`（周口师范学院校徽与校园实拍，见 `SOURCE.md`）、`backend/app/services/assets/cuisine/henan/hulatang.jpg`（河南逍遥胡辣汤无水印俯拍）、蒙版开源参考 `backend/app/services/assets/MASKS_SOURCES.md`。