<!-- id: video-production; title: 视频制作·按题材定风格、原创分镜与双路线; keywords: 做视频,做个视频,做一个视频,做一段视频,制作视频,视频制作,生成视频,短片,宣传片,混剪,成片,短视频,片头,片尾,开场,口播,配乐,分镜,Remotion,动画,MV,转场,人声,旁白 -->

## 视频制作内核：先做导演，再选技巧

### 1. 先判断画面来源，再定路线
- 视觉语言从题材/情绪/信息/素材推导，不套固定片型/镜头顺序，不默认片尾「谢谢观看」。
- 路线 1 `media.render_video`（手写 Remotion TSX，逐帧原创）：原创动态图形、品牌宣传片、知识讲解、曲线、粒子、插画、UI 演示等程序化画面。
- 路线 2 `media.create_video`（图文/实拍剪辑）：真实图片/视频素材加字幕、图表、版式；`template/style/edit_style` 任意描述；颗粒/霓虹/网点/像素格等必须看得见。

### 2. 导演构思与宣传片基线（R115/R120 标准）
1. **一句话目标**：观众记住什么，情绪/信息曲线怎么走；从题材提取 3–5 主色、底质、字体与图形语言。
2. **分镜与旁白先行**：按内容设计顺序与时长，不套「封面→要点→片尾」。先写 5–9 句口语短句逐场景调 `media.synthesize_voice` 拿真实 `seconds`，再定场景边界、总帧数与每句起点，段末留 0.3–1.0 秒余量；每镜只讲一件事，关键词 4–8 字，长句显式分行。
3. **多文件 + 内置 motion-kit（硬门禁）**：`Root.tsx` 只排时间线；长片一律 `kit=True`（不传也自动注入，`kit=False` 才关）复用 `motion-kit.tsx`+`motion-kit/*`（HeroLockup、ChapterHeader、3D 代码窗、FloatingTags、多列聚焦 ShowcaseColumns、阶梯流程 StepFlow、FeatureGrid、StatBoard、环形点阵 RadialDots、折线图 LineChart、片尾CTA EndCTA）；**不要自写简化 kit.tsx**；每个场景用 `SceneStage` 包住（流式组件直接塞 AbsoluteFill 会贴 0,0 被裁），单场 `ChapterHeader+1 主构图`，整片≥3 种构图组件，props 照 remotion-components 不猜同义词。每场景独立 `scene_*.tsx`。首次建项同时传 `project+files+kit=True+still=True+frame=首场中段帧`，之后静帧只传 `project+still+frame`，改单场只传 `project+改动文件`，最后只传 `project` 渲整片。
4. **节奏与转场**：全片保留统一底色与连续元素，每场至少两层信息；按旁白把 2–4 个信息层分散到场景 15%–75% 时长（主标题→图形/副标→每提一个要点亮一条→末尾全亮/定版），**禁止前 1.5 秒全亮完再定格 5 秒**。`Root.tsx` 用 `SceneTrack` 串场（`scenes=[{Component,duration}]`、`sceneTrackDuration(scenes,10)`，自动重叠 10 帧真交叉淡化）；禁止每场首尾各自淡到 0 且 Sequence 不重叠（会露全黑空帧）。顶栏只在内容场景显示。
5. **文字稳定（硬规则）**：标题/正文/字幕只做一次性 `opacity` 淡入 + 轻微上浮/缩放（≤24px，0–16 帧内完成，`clamp` 锁死）；禁止 `spring` 弹跳、逐帧位移、抖动、旋转或整层运镜；曲线、粒子、图标可自由动，文字入场后锁位。
6. **声音自然且绝不静音**：成片必须有声；人声走 `media.synthesize_voice` → 渲染 → `media.dub_video`；讲解/宣传默认 `female`（晓晓）或 `male`（云希），`rate` -2～0，`pitch` 0；不用 `male2` 新闻腔，不用 +8% 赶时长。返回 `engine="sapi"` 或 `retryable=true`（离线机械音）必须用完全相同文案/音色/语速立刻重试，直到 `edge-tts` 成功再混音。`dub_video` 自带润色与响度归一，默认垫无鼓点协和原创氛围（低人声约 14 LU），纯人声传 `music="none"`；无旁白时系统按视觉与文本特征即时合成配乐兜底。
7. **事实与日期**：届次/数据/赛项/时间/官网以大赛官网最新届别公告为准，高校旧通知与官网冲突时按官网；主办/指导/承办按官网口径（指导单位不写成主办），官网没写的不进画面；CTA 与时间按**当前日期**核对，报名期已过不写「报名已开启」，改真实阶段或「关注官网了解最新赛程」。

### 3. 参考片剪辑语法与素材策略
- 能量/切镜/密度/运镜/节拍/口播权重由连续基因与 `edit_style` 融合，未知词不报错；卡点传 `beat_sync=true`+`audio`/`bpm`，`pulse` 只给快剪，`iris` 仅片头/片尾，复杂转场限额且不相邻。
- 单素材多镜头：先做不同景别/裁切，不原样重复同一张；不足改图表/减镜头/问用户。实拍先问用户有无；说「你找」就 `web_search` 找权威直链→`media_fetch_asset`；机构可加 logo/校名角标蒙版不遮主体。

### 4. `media.create_video` 参数速查
- `template` 任意片型；`spec.style/edit_style/theme` 任意组合；aspect 为 16:9/9:16/1:1；`duration` 按内容定。
- 镜头：`cover/chapter/statement/point/plot/stat/chart/image/video/compare/timeline/quote/montage/split/outro`；`plot` 解析函数曲线；不默认 `outro`。
- `template/style/aspect` 未明确触发 `needs_confirmation`（原创片别调它）；同名 mp4 复用，重做传 `overwrite=true`。

### 5. `media.render_video` 速查
- `files=[{"path":"Root.tsx","content":"..."}]` 多文件一起传；必须 `export const RemotionRoot`，不写 `index.ts`；无 `@remotion/transitions`，转场用 `SceneTrack` 或重叠 `<Sequence>`+`interpolate`。
- `Root.tsx` 注册 `<Composition id component durationInFrames fps={24|30} width={1920} height={1080}/>`；`SceneTrack` 写法见 `remotion-guide`。
- 首次建项同时出静帧：`media.render_video(project="片名", kit=True, still=True, frame=首场中段帧, files=[...])`，不要首次直接渲整片；改单场只传 `project + 改动文件`，最后只传 `project` 渲整片。预检拦缺 Root/禁用包/丢 import/缺素材；多场景长片不用 motion-kit、只套淡入壳、首尾不重叠、节拍挤开头直接报错，按 `errors` 修源码再渲，别降级成简化/模板/轮播；超时调大 `timeout_sec` 重试，不删层次。

### 6. 交付自检
- 构图/配色是否从内容推导而非套模板？静帧查过溢出、遮挡、空洞、断词？文字有无抖动弹跳？
- 是否用 motion-kit 场景组件并按旁白逐层揭示（不是前 2 秒全亮后定格）？转场是否重叠交叉淡化无黑场？
- 人声是否自然（晓晓/云希、-2～0、全部 `edge-tts`），配乐压在人声下？成片确认含音轨、绝不无声？
- 事实/届次/当前报名状态核实不过期？交付说明给时长/画幅/视觉/声音/来源。
