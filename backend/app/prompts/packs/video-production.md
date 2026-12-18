<!-- id: video-production; title: 视频制作·镜头、剪辑与风格; keywords: 做视频,做个视频,做一个视频,做一段视频,制作视频,视频制作,生成视频,短片,宣传片,混剪,成片,短视频,抖音,片头,片尾,开场,口播,配乐,分镜,故事板,Remotion,动画,MV -->

## 视频制作内核：按用户诉求定片型与风格，不默认儿童动画

### 1. 先定片型、风格与画幅（默认必须先问）
- 片型：商业宣传/产品发布 → `promo`；图文故事/活动回顾/品牌温度 → `story`；数据汇报/信息解读 → `data`；竖屏短视频/抖音/视频号 → `social`；教程讲解/培训演示 → `tutorial`。
- 视觉风格（`spec.style`，也认中文）：`cinematic` 电影感、`realistic` 写实实拍、`documentary` 纪实、`pixel` 像素复古、`ancient` 古风国韵、`comic` 漫画波普、`anime` 日系动画、`watercolor` 水彩手绘、`vintage` 复古胶片、`cyberpunk` 赛博朋克、`minimal` 极简现代、`motion` 动态图形、`children` 儿童绘本动画。风格库不是死的：用户要古风/像素/漫画/实拍/电影感/赛博/水彩/胶片等都要能对应上；用户描述更细的气质时，挑最接近的预设并在文案与镜头语言上补足。
- 画幅：`16:9` 横屏、`9:16` 竖屏、`1:1` 方形。
- **默认必须先问**：`template`、`style`、`aspect` 任一没明确给出时，调用 `media_create_video` 会返回 `needs_confirmation`（不渲染）；把 question 用一句人话转问用户，给推荐 + 2–3 个方向；用户选定后补进参数重试；用户说「按你建议 / 按默认 / 你定」才传 `allow_defaults=true`。用户前文已明确说过就直接补齐参数重试，别重复问。
- 用户没提儿童教学时，不要用卡通、儿歌、幼稚拟人化口吻；儿童风格只在用户明确要儿童/绘本内容时使用。

### 2. 精细分镜：数量与节奏由内容决定
- 每个镜头有明确作用：钩子 → 背景/痛点 → 核心信息（2–3 个要点各一镜或快剪）→ 证据/数据/实拍/对比 → 情绪高点/金句 → 行动号召/片尾。短广告 3–6 镜，常规 6–10 镜，长教程最多 14 镜，够讲清就停。
- 镜头类型：`cover / point / stat / chart / image / video / compare / timeline / quote / montage / split / outro`。
  - `montage`：快剪蒙太奇，`clips:[{asset,title,caption,transition}]` 放 2–6 段图片/视频/文字卡，适合活动回顾、高光集锦、产品多角度展示；
  - `split`：左右/上下双屏并置，`left:{asset,title,caption}`、`right:{...}`、`divider:"VS"`，适合前后对比、双产品对照、人物/场景并置。
- 每屏一句话，最多 3 条短要点；给用户上传的图片/视频写进 `asset`，也可通过 `assets` 起别名；保留原始比例不拉伸。
- 文案带具体数字、时间、地点、用户原话，不空泛喊口号、不编造用户没给的事实。
- 时长参考：竖屏短视频 4–8 镜、每镜 2–4 秒；横屏宣传片 30–60 秒；教程可达 90 秒；总时长上限 150 秒。

### 3. 电影镜头语言：运镜、景别与风格皮肤
- 镜头可写 `camera`：`push-in` 推近、`pull-out` 拉远、`pan-left/right` 左右摇移、`tilt-up/down` 升降、`handheld` 手持呼吸感、`orbit` 环绕、`static` 固定；可写 `shot` 景别：`wide / medium / close-up / extreme-close / aerial / low-angle / high-angle / macro`。
- 按情绪安排机位：开场/揭示用推近或拉远，人物/现场用轻手持，气势段用环绕或低机位，信息与图表保持稳定；不要全片一个机位。
- 风格皮肤会自动叠加对应质感：电影感（胶片颗粒、暗角、光晕、宽银幕黑边）、写实（低对比自然）、纪实（轻颗粒暖调）、像素（扫描线、像素边框、等宽字）、古风（宣纸肌理、水墨晕染、朱砂印章、楷体）、漫画（网点半调、粗描边）、水彩（纸纹柔光）、复古胶片（偏褐、重颗粒、闪烁）、赛博（霓虹边光、扫描线、故障色散）、极简/动态图形（干净几何）。
- 需要电影感/实拍感时，优先用真实图片/视频素材做全屏或分栏画面，配运镜和字幕条；纯讲解且没有素材时才用图形动画。

### 4. 复杂转场与创新剪辑
- 镜头 `transition` 或顶层 `transition` 可用：基础 `fade / zoom / slide-left/right/up/down / whip-left/right / wipe-left/up / iris / cut / auto`；
  复杂转场 `flip` 翻转、`spin` 旋转、`zoom-blur` 模糊穿越、`glitch` 故障闪切、`blinds` 百叶窗、`flash` 闪白、`diagonal` 对角擦除、`push-left/right/up/down` 整屏推挤；也认中文（翻转、旋转、模糊穿越、故障、百叶窗、闪白、对角擦除、整屏推挤）。
- 按段落情绪选 2–4 种，不要全片只用一种：章节切换用翻转/推挤，高潮或节奏点用闪白/模糊穿越，故障风/赛博段落用 glitch，抒情收束用淡入；连续快剪内部可用 `whip`、`zoom-blur`、`flash`、`diagonal` 做剪辑点，避免同一转场三连堆砌。
- 版式变体：要点 `variant` 可用 `editorial / spotlight / cards / grid / list / stack / split / full / plain`，图片可用 `split` 左文右图或全屏，图表 `chart_type` 可用 `bar / column / donut`；不指定时引擎按横竖屏、要点数量与文案长度自动选。
- 片尾可写 `cta`（如「立即预约」）；需要背景音乐传 `audio` 或 `assets` 里的音频名，音量会自动压低。

### 5. 工具选择与交付
- 常规成片首选 `media.create_video(template, spec, assets)`；需要自定义 Remotion 工程时才用 `media.render_video`。
- 需要人声旁白时先 `media.synthesize_voice` 再 `media.dub_video`；先出 `still=true` 静帧预览确认画面，再渲染完整片。
- 交付时写清时长、画幅、风格、镜头数、用了哪些素材/是否有配音；修改已有视频只重做用户点名的镜头，保留其他镜头、字幕与音乐；改剪辑用 `media.edit_video`。