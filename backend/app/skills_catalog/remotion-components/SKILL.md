---
name: remotion-components
title: Remotion 现成组件（motion-kit）
description: 内置 motion-kit 场景组件的正确用法、精确 props 与场景骨架；写 scene_*.tsx 前必读，别再手写简化卡片或猜 props。
triggers: [现成组件, 组件库, 元素库, 标题条, 下三分之一]
category: 视频制作
icon: video
enabled: true
badge: 开源
source: remotion-dev/remotion
license: Remotion License
stars: 78316
---

# 现成组件就在 motion-kit，不要自己重写

本机没有 `@remotion/elements`，也不能 `npm install`。但 `media.render_video(kit=True)`
（长片自动注入）已经带了一整套按 R115/R119 成片标准打磨过的内置组件库 `./motion-kit`。
**不要**再手写只有背景+淡入的 `shared.tsx` 卡片；**不要**猜 props 同义词（传错会被忽略）——
严格按下面列出的字段写。

## 三条硬规则

1. **每个场景最外层必须是 `<SceneStage theme={THEME}>`**。内置场景组件都是按内容自适应高度的
   流式块，不会自己留页面边距；直接塞进 `<AbsoluteFill>` / `<div style={{position:'absolute', inset:0}}>`
   会贴在 (0,0)，压住顶栏、左侧被裁、下半屏大片空白。
2. **`theme` 统一用 `makeMotionTheme({...})` 生成一份 `THEME`**，每个组件都传 `theme={THEME}`；
   不在组件里写死颜色。
3. **props 名字必须精确**（见下表）。所有 `*_items` 缺字段不会报错，只会静默渲染成空卡片/空标签，
   静帧一看就露馅。

## 标准 Root + SceneStage 骨架

```tsx
// Root.tsx
import React from 'react';
import { AbsoluteFill, Composition, useCurrentFrame, interpolate } from 'remotion';
import { Backdrop, ProgressBar, SceneTrack, sceneTrackDuration, TopChrome, makeMotionTheme } from './motion-kit';
import Scene1 from './scene1';
import Scene2 from './scene2';

export const THEME = makeMotionTheme({
  bg: '#050A18', bg2: '#0B1B3A',
  ink: '#EAF2FF', muted: '#8195BF',
  accent: '#3BE3FF', accent2: '#9B6BFF',
  font: '"Microsoft YaHei","PingFang SC",sans-serif',
  palette: ['#3BE3FF', '#4C7DFF', '#9B6BFF', '#FFC45C', '#FF7FBF', '#5EF0B0'],
});

const SCENES = [
  { Component: Scene1, duration: 200 },
  { Component: Scene2, duration: 300 },
];
const TOTAL = sceneTrackDuration(SCENES, 10);

const Main: React.FC = () => {
  const f = useCurrentFrame();
  const chromeOpacity = interpolate(f, [180, 210], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  return (
    <AbsoluteFill style={{ background: THEME.bg }}>
      <Backdrop theme={THEME} />
      <SceneTrack scenes={SCENES} fade={10} background={THEME.bg} />
      <TopChrome theme={THEME} label="……" style={{ opacity: chromeOpacity }} />
      <ProgressBar theme={THEME} />
    </AbsoluteFill>
  );
};

export const RemotionRoot: React.FC = () => (
  <Composition id="Promo" component={Main} durationInFrames={TOTAL} fps={30} width={1920} height={1080} />
);
```

```tsx
// scene2.tsx —— 章节头 + 数据/流程/多列，必须包在 SceneStage 里
import React from 'react';
import { SceneStage, ChapterHeader, StatBoard, RadialDots } from './motion-kit';
import { THEME } from './Root';

const STATS = [
  { value: '8', label: '已连续举办' },
  { value: '1700+', label: '累计参赛院校' },
  { value: '23万+', label: '累计参赛大学生' },
  { value: '87%', label: '覆盖“双一流”高校' },
];

export default function Scene2() {
  return (
    <SceneStage theme={THEME} gap={48}>
      <ChapterHeader theme={THEME} chapter="02 / 数据" title="八届沉淀，" highlight="一场技术之约" />
      <StatBoard theme={THEME} items={STATS} columns={4} valueSize={64} />
      <div style={{ display: 'flex', justifyContent: 'center' }}>
        <RadialDots theme={THEME} size={420} fill={0.87}>
          <div style={{ textAlign: 'center', color: THEME.ink }}>
            <div style={{ fontSize: 88, fontWeight: 800 }}>87%</div>
            <div style={{ fontSize: 22, color: THEME.muted }}>双一流高校覆盖</div>
          </div>
        </RadialDots>
      </div>
    </SceneStage>
  );
}
```

> 一屏里不要同时堆 3 个以上重型组件。典型节奏：`ChapterHeader + 1 个主构图`；
> 想叠漂浮标签/环形点阵用 `position:'relative'` 的容器 + `position:'absolute'` 定位，
> 别让它们和主构图抢同一段纵向空间。

## 组件精确 props（都在 `./motion-kit`）

### 布局与框架
- **`SceneStage`**：`theme?`、`paddingTop=170`、`paddingBottom=110`、`paddingX=120`、`align='center'|'top'`、`gap=44`、`style?`、`children`。
  安全区默认给 TopChrome / ChapterHeader / 进度条让位；长列表用 `align="top"`。
- **`Backdrop`**：`theme`、`particles?`、`grid?`、`glow?: 'split'|'left'|'right'|'center'|'none'`、`orbs?`、`vignette?`。放 Root 最底层。
- **`TopChrome`**：`theme`、`label?`、`section?`、`index?`、`total?`、`safeX?`、`top?`、`showLine?`、`style?`。内容场景用，开场/片尾别放。
- **`ProgressBar`**：`theme`、`bottom?`、`height?`、`safeX?`、`marks?`、`showHead?`。放 Root 顶层。
- **`SceneTrack`**：`scenes=[{Component, duration, id?}]`、`fade=10`、`background?`；总时长用 `sceneTrackDuration(scenes, 10)`。
- **`Reveal`**：`delay?`、`duration?`、`rise?`（≤24）、`scaleFrom?`、`style?`。只做淡入+上浮，文字禁用 `spring()`。

### 标题与主视觉
- **`ChapterHeader`**：`theme`、`chapter?`（小标，如 `"02 / 赛制"`）、`title`（前半句）、`highlight?`（渐变强调后半句）、`right?`（右侧 1–2 行说明；传数组 `['第一行','第二行']` 会自动分行，别拼成一整串）、`delay?`、`titleSize=62`。
- **`HeroLockup`**：`theme`、`eyebrow?`、`pill?`、`title`（2–5 字最佳）、`subtitle?`、`slogan?`、`watermark?`、`watermarkSize?`、`chips?: {label,count?,unit?}[]`、`cta?`、`ctaDetail?`、`ctaIcon?`、`note?`、`notes?`、`titleSize?`、`delay?`、`showRings?`、`compact?`。
  注意没有 `kicker/badge/tag` 等别名；底部胶囊写 `chips={[{label:'...'}]}`，不要写 `tags`。
- **`EndCTA`**：`theme`、`kicker?`、`title: string|string[]`、`highlight?`、`subtitle?: string|string[]`、`cta?`、`ctaSub?`、`chips?: string[]`、`notes?: string[]`、`icon?`、`delay?`、`showRings?`、`titleSize=92`。
  收尾文案写 `notes`（数组），不是 `note/desc`。

### 场景构图
- **`StatBoard`**：`theme`、`items: {value: number|string, label: string, hint?, prefix?, suffix?, decimals?, accent?}[]`、`columns?`、`delay?`、`stagger=8`、`card?`、`align='left'|'center'`、`gap?`、`valueSize=62`。
- **`StepFlow`**：`theme`、`items: {label?, title, subtitle?, lines?: string[], icon?, accent?}[]`、`delay?`、`stagger=12`、`direction='row'|'column'`、`stair=54`、`connector?`、`cardMinHeight=300`、`titleSize=40`。
  阶段/步骤用 `subtitle` 或 `lines`，没有 `desc/time/step` 字段。
- **`FeatureGrid`**：`theme`、`items: {tag?, title, lines?: string[], icon?, accent?}[]`、`columns?`、`delay?`、`stagger=7`、`gap?`、`cardMinHeight=360`、`quote?`、`footnote?`。
  卡片要点写 `lines: ['...']`，没有 `desc` 字段。
- **`ShowcaseColumns`**：`theme`、`items: {eyebrow?, title, subtitle?, bullets?: string[], bulletSchedule?: number[], tag?, icon?, accent?}[]`、`activeSchedule?`、`activeIndex?`、`allActiveAt?`、`delay?`、`stagger?`、`cardMinHeight=560`、`numbered?`、`watermark?`、`bulletSize?`。
  多列要点写 `bullets`/`subtitle`，没有 `items/desc/points` 字段；`activeSchedule` 帧号是**场景本地帧**。
- **`RadialDots`**：`theme`、`rings?`、`size=680`、`fill?`（0–1）、`delay?`、`duration?`、`rotateSpeed?`、`highlightEvery?`、`accent?`、`children?`、`style?`。
  环心数字通过 `children` 传，组件没有 `value/max/total/label` props。
- **`CodeWindow`**：`theme`、`lines: (string | {text,tone?}[][])[]`、`title?`、`file?`（不是 `filename`）、`width=860`、`tiltY?`、`tiltX?`、`delay?`、`lineDelay?`、`typeFrames?`、`showLineNumbers?`、`headerRight?`、`footerLeft?`、`footerRight?`。
- **`FloatingTags`**：`theme`、`items: {label: string, x: number, y: number, accent?, delay?, icon?, period?}[]`。
  **必须是对象数组且给 `x/y` 像素坐标**；传 `string[]` 或 `tags={...}` 会渲染成空标签。
- **`LineChart` / `BarCompare`**：数据数组驱动，写图表场景前再看 `motion-kit/charts.tsx` 顶部类型；不引第三方图表库。

## 反面教材（R121 Agent 实测踩过的坑）

- **不要把 `render_video` 当探针**：不要为了查看组件源码/签名而写一个 `throw new Error(...)` 或打印 `Function.prototype.toString` 的临时 Root 去渲静帧，Remotion 遇到渲染异常会一直挂到 120 秒超时。props 以本技能为准；不确定就先按「骨架」写 `SceneStage + 内置组件` 渲一张正常静帧看画面。
- **禁止双写**：不要在 `<StatBoard/>`、`<StepFlow/>`、`<ShowcaseColumns/>`、`<HeroLockup/>` 下面再手写一套同样的数字卡、时间线、赛道卡或网址做「双保险」。内置组件已经带完整排版与入场，双写会让同一内容出现两遍、下半屏溢出被裁；不放心就先渲一张静帧看效果，不要重复写。
- 内置组件的 `title/subtitle` 由场景自己用 `<ChapterHeader>` 或一个标题 div 提供；`StatBoard/StepFlow/ShowcaseColumns` 本身不吃 `title/subtitle`，不要再传同义字段。
- 主构图组件（`ShowcaseColumns/StepFlow/FeatureGrid/StatBoard/CodeWindow/EndCTA`）的 `delay` 不超过 30 帧（≤1 秒）进场，别让前 3 秒只剩标题空等；错峰交给组件自己的 `stagger/bulletSchedule/activeSchedule/allActiveAt`，最后一张卡亮起后留 ≥2 秒定版。三段式递进（如 代码→作品→简历）优先用 `StepFlow`，别手写三张只剩标题和大片留白的裸卡。
- 把 `<StatBoard>`/`<StepFlow>`/`<ShowcaseColumns>` 直接放在 `AbsoluteFill` 里 → 卡片从 (0,0) 开始、
  左边被裁、压住 ChapterHeader，下面半屏空着。**用 `SceneStage` 包起来**。
- 一次传 `items / features / cards / stats / data / title / desc / time / step` 一堆同义词赌哪个生效 →
  多余 props 全被忽略，画面缺行缺标签。**只传上面列出的精确字段**。
- `FloatingTags` 传 `['A','B']` → 全部空胶囊；`RadialDots` 传 `value={87} label="..."` → 只有环、中心空。
- 场景里再写一套 `shared.tsx` 的 `GlobalBg/TopBar/Progress` → 与 motion-kit 的 Backdrop/TopChrome/ProgressBar
  重复叠加。背景与顶栏交给 Root，场景只写 `SceneStage + ChapterHeader + 主构图`。

## 不要做的事

- 不要 `import` `@remotion/elements`、`@remotion/three`、`@remotion/skia`，不要引 `chart.js/recharts/echarts`——都没装。
- 不要用 `spring()` 做文字弹跳；不要用 `@remotion/transitions`。
- 不要首次直接渲整片：首次 `render_video(files=..., project=..., kit=True, still=True, frame=首场中段)` 先看静帧，
  再按场改到构图不贴边、不裁切、下半屏不空，最后才渲整片。