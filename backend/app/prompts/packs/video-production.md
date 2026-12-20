<!-- id: video-production; title: 视频制作·导演统筹、剪辑语法、镜头与声音; keywords: 做视频,做个视频,做一个视频,做一段视频,制作视频,视频制作,生成视频,短片,宣传片,混剪,成片,短视频,抖音,片头,片尾,开场,口播,配乐,分镜,故事板,Remotion,动画,MV,导演,运镜,转场,镜头,人声,旁白,剪辑风格,卡点,踩点,旅拍,蒙版,调色 -->

## 视频制作内核：先做导演，再选技巧

<<<<<<< HEAD
### 1. 先定片型、风格、画幅、剪辑风格
- 片型 `template`：宣传/发布 `promo`；故事/回顾 `story`；数据 `data`；竖屏 `social`；教程 `tutorial`。
- 视觉风格 `style`：`cinematic/realistic/documentary/pixel/ancient/comic/anime/watercolor/vintage/cyberpunk/minimal/motion/children`，可写中文，挑最近预设；用户没提儿童教学就不用卡通、儿歌、幼稚口吻。
- 画幅 `aspect`：`16:9 / 9:16 / 1:1`；剪辑风格 `edit_style`：`cinematic_verite` 人文纪实 / `beat_pulse` 节拍卡点 / `travel_flash` 旅拍闪白分屏 / `street_grade` 街头调色 / `creative_portal` 蒙版转场 / `tutorial_voice` 教程口播；不写按片型推断。
- **默认先问**：`template/style/aspect` 任一未明确时 `media_create_video` 返回 `needs_confirmation`（不渲染）；把 question 用一句人话转问，给推荐+2–3 方向；用户说「按你建议/默认/你定」才传 `allow_defaults=true`，前文已明确直接补参，别重复问。

### 2. 分镜：结构由内容决定，不套模板
- 镜头类型：`cover/point/stat/chart/image/video/compare/timeline/quote/montage/split/outro`；`montage` 快剪 `clips:[{asset,title,caption,transition}]` 2–6 段，是节奏高点不是全程碎切；`split` 双屏并置。
- **不套路化**：不要每支都「封面→要点→快剪→片尾」，观众一眼就能猜到；开场可以直接切画面，中段可以先给结论再补证据。
- **不默认片尾**：不写「完 / 谢谢观看 / THANK YOU」——那是最没信息量、也最容易被猜到的一帧。收尾由内容定：停在最后一个有信息的画面、写一句具体的 `cta`、或让画面自己淡出；确需落版才写 `outro`，并写这支片子自己的话。
- 节奏快慢并进：封面/图≥2s、双屏/要点≥2.4s、快剪单段≥1.2s、片尾≥1.6s；不够就减镜头，别压到 1 秒。
- 时长：竖屏 4–8 镜、每镜 2–4 秒；横屏 30–60 秒，教程可 90 秒；上限 150 秒。
- 每屏一句话，最多 3 条短要点；素材写进 `asset`，保留比例不拉伸；文案带具体数字/时间/地点/原话，不喊空口号、不编造。
- 单素材多镜头：先衍生 2–3 个不同景别/特写，split/montage 不原样重复同一张。

### 3. 参考片剪辑语法（按 `edit_style` 落，不照搬花活）
- 人文纪实：镜头 1.2–2.4s 按情绪呼吸；环境建立→人物近景→事件→高点→留白；硬切/淡入为主，少字，环境声+音乐。
- 节拍卡点：**先音乐后剪辑**；快剪写 `beat_sync:true` 并给 `audio`（可给 `bpm`），引擎把每段对齐整数拍且≥1.2s；快剪内可用 `camera:"pulse"` 卡点缩放≤6%；强拍后留停顿。
- 旅拍闪白/画框分屏：远景每景 0.8–1.4s；闪白/斜切/分屏只在高潮用一次；全片一个居中大标题，内页不叠说明文。
- 街头漫游调色：镜头 1–1.8s 跟脚步/车流；手持/跟拍/失焦前景，暖高光冷阴影统一；几乎无字。
- 创意蒙版转场：全片只做 1 次门户式大转场（`iris` 圆形扩张 / `diagonal` 斜切），转场点配音乐重音，其余镜头克制。
- 教程口播：跟语义每 2.5–5s 切；屏幕/图表固定；关键词 4–8 字用强调色高亮，一步只讲一件事；人声优先、配乐压低。
- 底线：好剪辑是色彩、内容、人声、切换、镜头技巧的搭配，不是技巧数量；全片强转场 1 个就够，先让故事成立再上技巧。

### 4. 导演统筹：色彩、内容、人声、运镜、转场是一套搭配
- 先定三件事：观众记住的一句话、情绪曲线（哪里快哪里停）、色彩气质（全片统一）。
- 技巧预算：`director_note` 会收敛过量技巧；炫技转场 1 个（表现型最多 2 且不相邻）；快剪内部默认硬切/轻推。
- 运镜 `camera`：`push-in/pull-out/pan-left/pan-right/tilt-up/tilt-down/handheld/orbit/static/pulse`；景别 `shot`：`wide/medium/close-up/extreme-close/aerial/low-angle/high-angle/macro`；信息/图表/文字页固定。
- 转场：默认 `cut/fade/zoom/slide-*`，需要时再选 `whip-*/wipe-*/iris/flip/spin/zoom-blur/glitch/blinds/flash/diagonal/push-*`；高潮才 `flash/zoom-blur` 且全片一次；重点句硬切。
- 文字：展示/旅拍/街头尽量少字；教程用关键词高亮；字幕不遮主体、不逐字重复旁白。
- 声音：讲解/品牌/教程优先旁白（口语短句 8–18 字，先 `media_synthesize_voice` 再 `media_dub_video`）；纯氛围可只有音乐+环境声；配乐走 `audio`/`assets`，无合适音乐宁可不配。
- 自检：删掉所有转场/运镜，故事是否还成立？节奏是否有长有短？每镜是否只承担一个信息？否则先改内容与节奏再加技巧。

### 5. 版式、素材与交付
- **开源优先（R84）**：视频模板、蒙版转场、字幕/调色/图片处理有任何优化需求，先从 GitHub 找成熟开源项目与许可（如 remotion-dev/templates、Revideo、Motion Canvas 等），借鉴思路或模板并记录来源；AGPL 只参考不复制代码。
- **宣传类蒙版与机构品牌（R84）**：学校 / 美食 / 美景 / 地方文旅宣传片优先采用**带机构 logo 与名称的图片蒙版模板**——学校类在片头与常驻角标左上角显示「校徽 + 校名」，美食/景点用无水印实拍配圆角 / 椭圆 / 拱形 / 渐变遮罩与胶囊图注；素材优先官方公开无水印实拍，找不到就如实说明缺口，**不用带水印、带别家品牌餐具/包装的图凑数**。内置引擎暂不支持复杂形状蒙版时，先用 Pillow 把实拍图预处理成带透明蒙版/渐变遮罩的 PNG 再作为 asset 导入，或参照开源模板设计版式，不裸放拉伸图。
- 版式 `variant`：`editorial/spotlight/cards/grid/list/stack/split/full/plain`；图表 `chart_type`：`bar/column/donut`；同层级保持相近版式，关系变化才换。
- **缺素材先问、再联网找**：先问用户有没有素材；没有或说「你找」→ `web_search` 找直链图片 → `media_fetch_asset` 下载成会话素材 → 写进 `assets`/分镜 `asset`；交付时写来源链接并提醒版权。
- **找图别靠猜**：`web_search` 搜不到就用 `web_fetch` 打开图片搜索页，返回的 `image_links` 是原图直链；凭记忆写文件名只会 404，随机图/占位图（picsum、loremflickr、Example.jpg）会被拒。
- **取不到就停手**：`media_fetch_asset` 一轮连续 3 次零成功会直接喊停——别换图源重试，如实说清卡在哪，请用户给素材或换主题。
- **不交纯文字片**：宣传/故事/竖屏（写实/纪实/电影感）分镜里没有画面素材时 `create_video` 返回 `no_media` 拒绝渲染——回去找素材；用户明确要纯文字/图表片才换 `data`/`tutorial`。
- **交付物是 mp4**：要视频不能用分镜脚本 docx、大纲 pdf 顶替；用户明确要脚本才只交文档。
- **同名不重渲**：会话里已有同名 mp4 时直接复用（`reused=true`）；要重做才传 `overwrite=true`。
- **不要抽帧核对**：工具结果不会把图片交给你看，抽了也核对不了，只会往产物仓库塞调试图；核对用 `media.inspect` 与 `duration_sec`/`scenes`。
- 常规成片用 `media.create_video`；自定义工程才 `media.render_video`；先 `still=true` 看静帧再渲整片；交付写清时长、画幅、风格、镜头数、素材、配音/配乐与被收敛的技巧（`director_note/pacing_note/editing_note/beat_sync_note` 如实转述）；改已有视频只重做点名镜头，用 `media.edit_video`。
=======
### 1. 先定片型、视觉风格、画幅、剪辑风格
- 片型 `template`：商业宣传/发布 `promo`；图文故事/活动回顾 `story`；数据汇报 `data`；竖屏短视频 `social`；教程讲解 `tutorial`。
- 视觉风格 `style`：`cinematic/realistic/documentary/pixel/ancient/comic/anime/watercolor/vintage/cyberpunk/minimal/motion/children`，可写中文；不写死，挑最近预设。
- 画幅 `aspect`：`16:9 / 9:16 / 1:1`；剪辑风格 `edit_style` 可选：`cinematic_verite` 人文纪实、`beat_pulse` 节拍卡点、`travel_flash` 旅拍闪白/画框分屏、`street_grade` 街头漫游调色、`creative_portal` 创意蒙版转场、`tutorial_voice` 教程口播；不写按片型推断。
- **默认必须先问**：`template/style/aspect` 任一未明确时，`media_create_video` 返回 `needs_confirmation`（不渲染）；把 question 用一句人话转问，给推荐+2–3 方向；用户说「按你建议/默认/你定」才传 `allow_defaults=true`，前文已明确直接补参，别重复问。
- 用户没提儿童教学时，不用卡通、儿歌、幼稚拟人化口吻。

### 2. 分镜：数量、长短与节奏由内容和情绪决定
- 每个镜头有作用：钩子→背景/痛点→核心信息→证据/数据→情绪高点→行动号召；短广告 3–6 镜，常规 6–10 镜，长教程 ≤14 镜，够讲清就停。
- 镜头类型：`cover/point/stat/chart/image/video/compare/timeline/quote/montage/split/outro`。
  - `montage`：快剪 `clips:[{asset,title,caption,transition}]` 2–6 段，是全片节奏高点，不是全程碎切。
  - `split`：双屏并置 `left/right/divider`，适合对比。
- **节奏快慢并进**：该快则快、该停就停，勿平均切；封面/图≥2s、双屏/要点≥2.4s、快剪单段≥1.2s、片尾≥1.6s；不够就减镜头，别压到 1 秒。
- 时长参考：竖屏 4–8 镜、每镜 2–4 秒；横屏 30–60 秒，教程可达 90 秒；上限 150 秒。
- 每屏一句话，最多 3 条短要点；上传素材写进 `asset`，保留比例不拉伸；文案带具体数字/时间/地点/原话，不喊空口号、不编造。
- 单素材多镜头：先衍生 2–3 个不同景别/特写，split/montage 不原样重复同一张。

### 3. 参考片剪辑语法（按 `edit_style` 落，不照搬花活）
- 人文纪实：镜头 1.2–2.4s 按情绪呼吸；环境建立→人物近景→事件→情绪高点→留白；硬切/淡入为主，少字，环境声+音乐；可留一次慢动作或黑白段落换气。
- 节拍卡点：**先音乐后剪辑**；快剪写 `beat_sync:true` 并给 `audio`（可给 `bpm`），引擎识别约 BPM 把快剪每段对齐整数拍且≥1.2s；快剪内可用 `camera:"pulse"` 卡点缩放，幅度 ≤6%；强拍后留停顿，不全片闪切。
- 旅拍闪白/画框分屏：远景每景 0.8–1.4s；闪白/斜切/百叶/分屏只在高潮用一次，前后留静景；全片一个居中衬线大标题（可配副标题、拉开字距），内页不叠说明文。
- 街头漫游调色：镜头 1–1.8s 跟脚步/车流/环境声走；手持/跟拍/失焦前景，暖高光冷阴影全片统一；几乎无字，环境声先入音乐后进。
- 创意蒙版转场：全片只做 1 次门户式大转场（`iris` 圆形扩张/`diagonal` 斜切/遮罩展开），转场前镜头固定或轻推把视线引到遮罩中心，转场点配音乐重音，其余镜头克制。
- 教程口播：跟口播语义每 2.5–5s 切；屏幕/图表固定；关键词 4–8 字用强调色高亮，一步只讲一件事；人声优先、配乐压低。
- 共通底线：好剪辑是色彩、内容、人声、画面切换、镜头技巧的搭配，不是技巧数量；全片高记忆点/强转场 1 个就够，先让故事成立再上技巧。

### 4. 导演统筹：色彩、内容、人声、运镜、转场是一套搭配
- 先定三件事：①观众记住的一句话；②情绪曲线（起承转合，哪里快哪里停）；③色彩气质（冷暖/对比/饱和/点缀色，从主题推导全片统一）。
- **技巧预算**：`director_note` 会收敛过量技巧；全片炫技转场 1 个（表现型最多 2 且不相邻、不重复）；快剪内部默认硬切/轻推；能不用就不用。
- **镜头/运镜**：`camera`：`push-in/pull-out/pan-left/pan-right/tilt-up/tilt-down/handheld/orbit/static/pulse`；`shot`：`wide/medium/close-up/extreme-close/aerial/low-angle/high-angle/macro`。开场/揭示轻推或轻拉，人物/现场轻手持，气势段才低机位/环绕；信息/图表/文字页固定；`pulse` 只用于快剪卡拍。
- **转场**：默认 `cut/fade/zoom/slide-*`；可用 `whip-*/wipe-*/iris/flip/spin/zoom-blur/glitch/blinds/flash/diagonal/push-*`，只在需要时选：情绪转折用柔和转场、章节用轻滑、故障/赛博才 `glitch`、高潮才 `flash/zoom-blur` 且全片最多一次；重点句硬切。
- **文字**：展示片/旅拍/街头尽量少字甚至无字，只留一个主标题或地点；教程用关键词高亮，不整段念稿；字幕不遮脸、不遮主体，不重复旁白。
- **声音设计**：先判断声部：讲解/品牌故事/教程优先旁白；纯氛围/视觉展示可无旁白，用音乐+环境声；快剪要节奏点但别盖旁白。用户没提声音方案，在确认片型时一并问「要旁白/配乐吗」，用户说「你定」再选最克制方案。
  - 旁白：口语短句每句 8–18 字，先 `media_synthesize_voice` 合成，按语速排镜头，再用 `media_dub_video` 混入；画面给证据，字幕不逐字重复。
  - 配乐：`audio` 或 `assets` 传音频；模板自带 0.6s 淡入/1s 淡出；音乐随情绪曲线，平静段留白，高潮推起来；无合适音乐宁可不配。
- 组合自检：删掉所有转场/运镜，故事是否还成立？节奏是否有长有短？每镜是否只承担一个信息或情绪？色、声、动是否同一气质？否则先改内容与节奏再加技巧。

### 5. 版式、素材与交付
- 版式 `variant`：`editorial/spotlight/cards/grid/list/stack/split/full/plain`；图片可用 `split` 或全屏；图表 `chart_type`：`bar/column/donut`；同段情绪/信息层级保持相近版式，关系变化才换。
- 风格皮肤自动叠加：电影感（颗粒/暗角/光晕/宽银幕）、写实（低对比自然）、纪实（轻颗粒暖调）、像素、古风、漫画（局部半调）、水彩、胶片、赛博、极简/动态图形；皮肤是底子不盖主体。
- 电影/实拍优先真实图片/视频全屏或分栏，配轻运镜和字幕条；纯讲解无素材才用图形动画；片尾可写 `cta`。
- 常规成片首选 `media.create_video(template, spec, assets)`；自定义工程才 `media.render_video`；结果里的 `director_note/pacing_note/editing_note/beat_sync_note` 如实转述，说明被收敛的技巧、节奏/卡点校准。
- 需要旁白先 `media.synthesize_voice` 再 `media.dub_video`；先 `still=true` 看静帧，再渲完整片；交付写清时长、画幅、风格、镜头数、素材、配音/配乐与技巧收敛；改已有视频只重做点名镜头，用 `media.edit_video`。
>>>>>>> 795f6b8a1712d280f6c3dc83ef23ac1b2af6f53f
