<!-- id: video-production; title: 视频制作·导演统筹、剪辑语法、镜头与声音; keywords: 做视频,做个视频,做一个视频,做一段视频,制作视频,视频制作,生成视频,短片,宣传片,混剪,成片,短视频,抖音,片头,片尾,开场,口播,配乐,分镜,故事板,Remotion,动画,MV,导演,运镜,转场,镜头,人声,旁白,剪辑风格,卡点,踩点,旅拍,蒙版,调色 -->

## 视频制作内核：先做导演，再选技巧

### 1. 先定片型、风格、画幅、剪辑风格
- 片型 `template`：宣传/发布 `promo`；故事/回顾 `story`；数据 `data`；竖屏 `social`；教程 `tutorial`。
- 视觉风格 `style`：`cinematic/realistic/documentary/pixel/ancient/comic/anime/watercolor/vintage/cyberpunk/minimal/motion/children`，可写中文，挑最近预设；用户没提儿童教学不用卡通/儿歌/幼稚口吻。
- 画幅 `aspect`：`16:9 / 9:16 / 1:1`；剪辑风格 `edit_style`：`cinematic_verite` 人文纪实 / `beat_pulse` 节拍卡点 / `travel_flash` 旅拍闪白分屏 / `street_grade` 街头调色 / `creative_portal` 蒙版转场 / `tutorial_voice` 教程口播；不写按片型推断。
- **默认先问**：`template/style/aspect` 任一未明确时 `media_create_video` 返回 `needs_confirmation`；把 question 转问并给推荐+2–3 方向；用户说「按你建议/默认/你定」才传 `allow_defaults=true`。

### 2. 分镜：结构由内容决定，不套模板
- 镜头类型：`cover/point/stat/chart/image/video/compare/timeline/quote/montage/split/outro`；`montage` 快剪 `clips:[{asset,title,caption,transition}]` 2–6 段，是节奏高点不是全程碎切；`split` 双屏。
- **不套路化**：别每支都「封面→要点→快剪→片尾」，一眼就能猜到；开场可直接切画面，中段可先给结论再补证据。
- **不默认片尾**：不写「完/谢谢观看/THANK YOU」；收尾停在最后一个有信息的画面、写一句具体 `cta` 或淡出；确需落版才用 `outro`。
- 节奏快慢并进：封面/图≥2s、双屏/要点≥2.4s、快剪单段≥1.2s、片尾≥1.6s；不够就减镜头，别压到 1 秒。
- 时长：竖屏 4–8 镜、每镜 2–4 秒；横屏 30–60 秒，教程可 90 秒，上限 150 秒。
- 每屏一句话，最多 3 条短要点；素材写进 `asset`，保留比例不拉伸；文案带具体数字/时间/地点，不喊空话不编造。
- 单素材多镜头：先衍生 2–3 个不同景别/特写，split/montage 不原样重复同一张。

### 3. 参考片剪辑语法（按 `edit_style` 落，不照搬花活）
- 人文纪实：镜头 1.2–2.4s 按情绪呼吸；环境建立→人物近景→事件→高点→留白；硬切/淡入为主，少字，环境声+音乐
- 节拍卡点：**先音乐后剪辑**；快剪写 `beat_sync:true` 并给 `audio`，引擎把每段对齐整数拍且≥1.2s；快剪内可用 `camera:"pulse"` 卡点缩放≤6%；强拍后停顿。
- 旅拍闪白/画框分屏：远景每景 0.8–1.4s；闪白/斜切/分屏只在高潮用一次；全片一个居中大标题，内页不叠字。
- 街头调色：镜头 1–1.8s 跟脚步/车流；手持/跟拍/失焦前景，暖高光冷阴影统一；几乎无字。
- 创意蒙版转场：全片只做 1 次门户大转场（`iris` 圆形扩张/`diagonal` 斜切），转场点配重音，其余克制。
- 教程口播：跟语义每 2.5–5s 切；屏幕/图表固定；关键词 4–8 字用强调色高亮，一步只讲一事；人声优先、配乐压低。
- 底线：好剪辑是色彩、内容、人声、切换、镜头技巧的搭配，不是技巧数量；全片强转场 1 个就够，先让故事成立

### 4. 导演统筹：色彩、内容、人声、运镜、转场成套搭配
- 先定三件事：观众记住的一句话、情绪曲线（哪里快哪里停）、色彩气质（全片统一）。
- 技巧预算：`director_note` 会收敛过量技巧；炫技转场 1 个（表现型最多 2 且不相邻）；快剪内默认硬切/轻推。
- 运镜 `camera`：`push-in/pull-out/pan-left/pan-right/tilt-up/tilt-down/handheld/orbit/static/pulse`；景别 `shot`：`wide/medium/close-up/extreme-close/aerial/low-angle/high-angle/macro`；图表/文字页固定。
- 转场：默认 `cut/fade/zoom/slide-*`，需要再选 `whip-*/wipe-*/iris/flip/spin/zoom-blur/glitch/blinds/flash/diagonal/push-*`；`flash/zoom-blur` 全片一次且只在重点句。
- 文字：展示/旅拍/街头少字；教程用关键词高亮；字幕不遮主体、不逐字复述旁白。
- 声音：旁白先 `media_synthesize_voice` 再 `media_dub_video`；成片默认 `media_add_bgm` 按内容配 BGM（context 写主题、mood auto/指定；人声闪避；不要配乐才跳过）。
- 自检：删掉所有转场/运镜，故事还成立吗？节奏有长有短吗？每镜只有一个信息吗？否则先改内容与节奏再加技巧。

### 5. 版式、素材与交付
- **开源优先（R84）**：视频模板、蒙版转场、字幕/调色等先从 GitHub 找成熟项目（如 remotion-dev/templates），借鉴并记来源；AGPL 只参考不复制代码。
- **宣传类蒙版（R84）**：学校/美食/美景/文旅宣传片优先用**带机构 logo 与名称的图片蒙版模板**——学校类片头与左上角角标显示「校徽+校名」，美食/景点用无水印实拍配圆角/椭圆/渐变遮罩与胶囊图注；找不到如实说明，**不用带水印或别家品牌图凑数**。引擎不支持复杂蒙版时先用 Pillow 预处理成 PNG 作 asset，不裸放拉伸图。
- 版式 `variant`：`editorial/spotlight/cards/grid/list/stack/split/full/plain`；图表 `chart_type`：`bar/column/donut`；同层级版式相近，关系变才换。
- **缺素材先问、再联网找**：先问用户有没有；没有或说「你找」→ `web_search` 找直链图 → `media_fetch_asset` 存入会话素材并写进 `assets`/分镜 `asset`；交付注明来源与版权。
- **找图别靠猜**：`web_search` 搜不到就用 `web_fetch` 开图片搜索页，`image_links` 是原图直链；随机/占位图（picsum、loremflickr）会被拒。
- **取不到就停手**：`media_fetch_asset` 连续 3 次零成功喊停——别换源重试，说清卡在哪，请用户给素材或换题。
- **不交纯文字片**：宣传/故事/竖屏分镜缺画面素材时 `create_video` 返回 `no_media`——回去找；用户明确要纯文字/图表才换 `data`/`tutorial`。
- **交付物是 mp4**：要视频不能用分镜脚本 docx/大纲 pdf 顶替；明确要脚本才交文档。
- **同名不重渲**：会话里已有同名 mp4 直接复用（`reused=true`）；要重做才传 `overwrite=true`。
- **不要抽帧核对**：工具结果不给你看图片，抽了也核对不了，只会塞调试图进产物库；核对用 `media.inspect` 与 `duration_sec`/`scenes`。
- 常规成片用 `media.create_video`，自定义工程才用 `media.render_video`；先 `still=true` 看静帧再渲整片；交付写清时长、画幅、风格、镜头数、素材、配音配乐与被收敛技巧（`director_note/pacing_note/editing_note/beat_sync_note` 如实转述）；改片用 `media.edit_video`。
