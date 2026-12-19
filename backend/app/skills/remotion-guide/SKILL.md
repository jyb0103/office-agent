---
name: remotion-guide
title: Remotion 视频总纲
description: 用 Remotion 做视频的总入口：可直接落盘的项目骨架、三种版式模板、动画片段、可用 API 清单与失败对照。
triggers: [视频, 动画, 动效, 短片, 合成, 渲染视频, 做视频, 片子]
category: 视频制作
icon: video
enabled: true
badge: 开源
source: remotion-dev/remotion
license: Remotion License
stars: 78316
---

# 照这个写，一次就能跑通

本机 **Remotion 4.0.548**，没有 Remotion Studio，不能 `npm install`，也没有 `@remotion/transitions`。
下面每个代码块都是完整的、能直接当 `files` 传进 `media.render_video` 的文件，改文案就能用。

三条铁律，违反任何一条都要重跑一次渲染（30 秒起）：

1. **只写 `Root.tsx` 和组件，不写 `index.ts`** —— 运行时自动生成并 `registerRoot`，你写的会被覆盖。
2. **`Root.tsx` 必须 `export const RemotionRoot`** —— 入口按这个名字 import，导出名写错整包失败。
3. **不用 `@remotion/transitions`** —— 这个包在本机没装。转场用 `<Sequence>` 叠加 + `interpolate` 自己做，见第 4 节。

## 0. 先别写代码：把一句话翻译成提示词

用户说「帮我做个视频」时，他脑子里有画面，但写不出「分镜、景别、转场」这些词——
**那是你的活，不是他的活**。你要做的是把一句大白话补成一份能开工的说明。

### 先问清三件事（一次问完，别挤牙膏）

1. **给谁看、在哪儿用**（发朋友圈 / 课堂讲一段 / 交给领导看）
2. **多长**（15 秒 / 30 秒 / 1 分钟——超过 1 分钟先说清会更贵更慢）
3. **要不要人声讲解**（知识讲解/宣传优先人声；不做人声也必须有配乐，成片绝不能静音）

问完就把下面的模板填好，**回给用户看一眼再开工**。

### 按题材定视觉风格（不要套固定骨架）

先定这支片子「看起来像什么」，再决定用哪些组件；下面的结构只是思维提示，不是要照抄的模板：

| 题材 | 视觉语言 | 典型结构（可自由变化） |
|---|---|---|
| 儿童科普 / 自然常识 | 手绘矢量插画、大色块、拟人角色、明亮配色 | 生活提问 → 动画演示 → 类比 → 回扣 |
| 数学 / 控制 / 电路 | 坐标网格、真实函数曲线、公式推导、信号流 | 概念 → 曲线/框图动画 → 结论 |
| 产品 / 作品展示 | 深色 UI 窗口、光标交互、界面局部放大、动效标签 | 痛点画面 → 界面操作 → 价值收束 |
| 像素 / 复古创意 | 8-bit 方格、有限调色板、逐像素绘制 | 由题材自由设计 |
| 写实宣传 / 人文故事 | 真实实拍素材 + 克制电影化剪辑（走 `media.create_video`） | 按叙事设计 |
| 数据 / 成果汇报 | 动态数字、图表增长、对比 | 按结论设计 |

**硬规则**：
- 文字层只做 `opacity` 淡入淡出（或 0–4 帧极慢 `scale(1→1.02)`），禁止逐帧位移、spring 弹跳、随机抖动、整层运镜，否则字幕会抖。
- 图形/曲线/粒子/图标可以自由动画；公式与坐标必须按真实函数计算，不贴英文截图。
- 不默认加片尾和「谢谢观看」；不同片子不要复用同一套圆角卡片或同一套版式。
- **成片必须有声音（R92）**：知识讲解/科普/宣传优先旁白（`media.synthesize_voice` → 渲染 → `media.dub_video`）；纯视觉动画至少按题材配音乐/节奏音效；`<Audio>` 在复杂合成里会静默丢音轨，不要依赖；若忘了给音轨，`render_video` 渲染后会自动按风格合成原创配乐并封装（像素→8-bit、科技→合成器、儿童→铃音、讲解→轻音乐），返回 `audio` 字段可核对。

### 填完长这样（这才是「完整提示词」）

> 主题：光伏板怎么把阳光变成电
> 给谁看：初中生，课堂前 1 分钟
> 时长：45 秒，1920×1080，30fps
> 结构：抛问题（为什么晒晒太阳就有电）→ 光撞出电子 → 电子被推着走 → 电流进电网
> 画面：深蓝底 + 暖黄光斑，每镜一个大字标题 + 一个动效图形
> 字幕：每镜一句，不超过 18 字
> 人声：要，中文女声
> 不做什么：不放真实照片、不做转场特效

### 用户懒得回答时

**别追问第二遍。** 按「知识讲解 + **15 秒** + 轻配乐（或轻旁白）+ **中英双行字幕**」直接开工，
出片后补一句「要加人声、改长，或只留中文字幕，跟我说」——先给东西，比先问十个问题强。

15 秒是有意的：这是「先让你看到东西」的尺寸，不是成片尺寸。真要做长，用户看完会说。

## 1. 最小可运行项目

只传这一个文件就能出片。标题卡版式，深色底，带入场动效：

```tsx
// file: Root.tsx
import React from 'react';
import {
  AbsoluteFill, Composition, interpolate, spring,
  useCurrentFrame, useVideoConfig,
} from 'remotion';

const THEME = {
  bg: '#0B1220',
  fg: '#F8FAFC',
  accent: '#38BDF8',
  muted: '#94A3B8',
};

const TitleCard: React.FC<{ title: string; subtitle: string }> = ({ title, subtitle }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const rise = spring({ frame, fps, config: { damping: 200 }, durationInFrames: 30 });
  const lineW = interpolate(frame, [12, 42], [0, 220], { extrapolateRight: 'clamp' });
  const fade = interpolate(frame, [0, 20], [0, 1], { extrapolateRight: 'clamp' });

  return (
    <AbsoluteFill style={{ background: THEME.bg, justifyContent: 'center', alignItems: 'center' }}>
      <div style={{ opacity: fade, transform: `translateY(${(1 - rise) * 40}px)`, textAlign: 'center' }}>
        <div style={{ color: THEME.fg, fontSize: 84, fontWeight: 800, letterSpacing: -1 }}>
          {title}
        </div>
        <div style={{ width: lineW, height: 4, background: THEME.accent, margin: '28px auto', borderRadius: 2 }} />
        <div style={{ color: THEME.muted, fontSize: 44, marginTop: 8 }}>{subtitle}</div>
      </div>
    </AbsoluteFill>
  );
};

export const RemotionRoot: React.FC = () => (
  <>
    <Composition
      id="TitleCard"
      component={TitleCard}
      durationInFrames={120}
      fps={30}
      width={1920}
      height={1080}
      defaultProps={{ title: '作品展示', subtitle: '把想法做成看得见的东西' }}
    />
  </>
);
```

传参：`files=[{"path":"Root.tsx","content":"..."}]`，`composition_id="TitleCard"`。
动画跑完还停一会儿就用 `durationInFrames` 加大；`120` 帧 = 4 秒。

想先确认排版对不对，先出一张静帧看一眼，比渲整片快十倍：

```
media.render_video(still=True, frame=100, composition_id="TitleCard", files=[...])
```

`frame` 不能省。第 0 帧所有元素都还没进场，渲出来是纯背景色。

## 2. 三个版式骨架

### 2.1 三段递进（图标 + 标题 + 说明，依次入场）

适合讲三个要点、三个步骤、三个作品。复制到独立文件 `Sections.tsx`，`Root.tsx` 里 `import { Sections } from './Sections'`：

```tsx
// file: Sections.tsx
import React from 'react';
import {
  AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig,
} from 'remotion';

const ITEMS = [
  { icon: '01', title: '写合成', desc: '一份 Root.tsx 就能出片' },
  { icon: '02', title: '填内容', desc: '改文案和配色即可' },
  { icon: '03', title: '渲染', desc: '一次调用拿到 mp4' },
];

const Card: React.FC<{ index: number; icon: string; title: string; desc: string }> = ({
  index, icon, title, desc,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const delay = 15 + index * 12;
  const enter = spring({ frame: frame - delay, fps, config: { damping: 200 }, durationInFrames: 24 });
  const opacity = interpolate(frame, [delay, delay + 18], [0, 1], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
  });

  return (
    <div
      style={{
        flex: 1,
        display: 'flex',
        flexDirection: 'column',
        justifyContent: 'center',
        background: 'rgba(255,255,255,0.06)',
        border: '1px solid rgba(255,255,255,0.12)',
        borderRadius: 24,
        padding: '48px 40px',
        opacity,
        transform: `translateY(${(1 - enter) * 60}px)`,
      }}
    >
      <div style={{ fontSize: 56, fontWeight: 800, color: '#38BDF8', opacity: 0.9 }}>{icon}</div>
      <div style={{ fontSize: 48, fontWeight: 700, color: '#F8FAFC', marginTop: 24 }}>{title}</div>
      <div style={{ fontSize: 30, color: '#94A3B8', marginTop: 16, lineHeight: 1.5 }}>{desc}</div>
    </div>
  );
};

export const Sections: React.FC<{ heading: string }> = ({ heading }) => {
  const frame = useCurrentFrame();
  const headOpacity = interpolate(frame, [0, 16], [0, 1], { extrapolateRight: 'clamp' });

  return (
    <AbsoluteFill style={{ background: '#0B1220', padding: '110px 100px', flexDirection: 'column' }}>
      <div style={{ fontSize: 72, fontWeight: 800, color: '#F8FAFC', opacity: headOpacity }}>{heading}</div>
      {/* flex:1 吃掉标题以下的全部高度，stretch 让三张卡等高撑满——
          不写这两条，卡片只占内容高度，下半屏空一大块 */}
      <div style={{ display: 'flex', gap: 32, marginTop: 70, flex: 1, alignItems: 'stretch' }}>
        {ITEMS.map((item, i) => (
          <Card key={item.icon} index={i} {...item} />
        ))}
      </div>
    </AbsoluteFill>
  );
};
```

登记它（`Root.tsx` 与 `Sections.tsx` 一起传）：

```tsx
// file: Root.tsx
import React from 'react';
import { Composition } from 'remotion';
import { Sections } from './Sections';

export const RemotionRoot: React.FC = () => (
  <>
    <Composition
      id="Sections"
      component={Sections}
      durationInFrames={150}
      fps={30}
      width={1920}
      height={1080}
      defaultProps={{ heading: '三步做完一支视频' }}
    />
  </>
);
```

### 2.2 数据条（数字滚动 + 进度条）
做「成果页」「性能对比」「增长数据」时用这个，比纯文字有说服力：

```tsx
// file: Stats.tsx
import React from 'react';
import {
  AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig,
} from 'remotion';

const STATS = [
  { label: '一次通过率', value: 100, unit: '%' },
  { label: '渲染轮次', value: 1, unit: '次' },
  { label: '帧率', value: 60, unit: 'fps' },
];

const Bar: React.FC<{ label: string; value: number; unit: string; index: number; max: number }> = ({
  label, value, unit, index, max,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const delay = 10 + index * 10;
  const enter = spring({ frame: frame - delay, fps, config: { damping: 200 }, durationInFrames: 30 });
  const shown = Math.round(interpolate(frame, [delay, delay + 30], [0, value], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
  }));
  const width = interpolate(frame, [delay, delay + 30], [0, (value / max) * 100], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
  });

  return (
    <div style={{ opacity: enter, marginBottom: 44 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 34, color: '#94A3B8' }}>
        <span>{label}</span>
        <span style={{ color: '#F8FAFC', fontWeight: 700 }}>{shown}{unit}</span>
      </div>
      <div style={{ height: 12, background: 'rgba(255,255,255,0.1)', borderRadius: 6, marginTop: 14 }}>
        <div style={{ width: `${width}%`, height: '100%', background: '#38BDF8', borderRadius: 6 }} />
      </div>
    </div>
  );
};

export const Stats: React.FC<{ heading: string }> = ({ heading }) => {
  const frame = useCurrentFrame();
  const headOpacity = interpolate(frame, [0, 16], [0, 1], { extrapolateRight: 'clamp' });

  return (
    <AbsoluteFill style={{ background: '#0B1220', padding: '140px 160px', flexDirection: 'column', justifyContent: 'center' }}>
      <div style={{ fontSize: 76, fontWeight: 800, color: '#F8FAFC', opacity: headOpacity, marginBottom: 90 }}>
        {heading}
      </div>
      {STATS.map((s, i) => (
        <Bar key={s.label} {...s} index={i} max={Math.max(...STATS.map((x) => x.value))} />
      ))}
    </AbsoluteFill>
  );
};
```

登记它：

```tsx
// file: Root.tsx
import React from 'react';
import { Composition } from 'remotion';
import { Stats } from './Stats';

export const RemotionRoot: React.FC = () => (
  <>
    <Composition
      id="Stats"
      component={Stats}
      durationInFrames={120}
      fps={30}
      width={1920}
      height={1080}
      defaultProps={{ heading: '本轮实测数据' }}
    />
  </>
);
```

`flex: 1` + `alignItems: 'center'` 这两条不能省：`AbsoluteFill` 默认是竖向 flex，没有 `flex: 1` 时卡片区只占内容高度，画面下半屏会空出一大块。

进度条按组内最大值归一化。**数值量级差超过 20 倍的指标不要放同一组**——「100%」和「1 次」并排时，1 次那条只有一个点，看着像没画出来。

### 2.3 多场景串片（自己拼转场，不靠 transitions 包）

一个 `<Composition>` 里接好几个场景，场景之间用透明度交叉淡化。**这是本机唯一可靠的转场做法**：

```tsx
// file: Scenes.tsx
import React from 'react';
import {
  AbsoluteFill, interpolate, Sequence, useCurrentFrame,
} from 'remotion';

const SceneA: React.FC = () => (
  <AbsoluteFill style={{ background: '#0B1220', justifyContent: 'center', alignItems: 'center' }}>
    <div style={{ color: '#F8FAFC', fontSize: 96, fontWeight: 800 }}>第一幕</div>
  </AbsoluteFill>
);

const SceneB: React.FC = () => (
  <AbsoluteFill style={{ background: '#111C33', justifyContent: 'center', alignItems: 'center' }}>
    <div style={{ color: '#38BDF8', fontSize: 96, fontWeight: 800 }}>第二幕</div>
  </AbsoluteFill>
);

// 场景之间叠 10 帧做交叉淡化：前一幕尾部淡出，后一幕头部淡入
const Fade: React.FC<{ children: React.ReactNode; from: number; to: number }> = ({
  children, from, to,
}) => {
  const frame = useCurrentFrame();
  const opacity = interpolate(frame, [from, to], [0, 1], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
  });
  return <AbsoluteFill style={{ opacity }}>{children}</AbsoluteFill>;
};

export const Scenes: React.FC = () => (
  <AbsoluteFill style={{ background: '#000' }}>
    <Sequence from={0} durationInFrames={110}>
      <SceneA />
    </Sequence>
    <Sequence from={100} durationInFrames={140}>
      <Fade from={0} to={10}>
        <SceneB />
      </Fade>
    </Sequence>
  </AbsoluteFill>
);
```

登记时把时长写成两段的总和：`durationInFrames={240}`。

登记它，时长取两段的总和：

```tsx
// file: Root.tsx
import React from 'react';
import { Composition } from 'remotion';
import { Scenes } from './Scenes';

export const RemotionRoot: React.FC = () => (
  <>
    <Composition
      id="Scenes"
      component={Scenes}
      durationInFrames={240}
      fps={30}
      width={1920}
      height={1080}
    />
  </>
);
```

## 3. 动画四件套

| 要什么 | 写法 |
| --- | --- |
| 淡入 / 位移 | `spring({ frame: frame - delay, fps, config: { damping: 200 }, durationInFrames: 24 })` |
| 指定区间变色 / 位移 | `interpolate(frame, [10, 40], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })` |
| 数字滚动 | 用 `interpolate` 算值再 `Math.round` |
| 依次入场 | `delay = 基准 + index * 间隔`，每个元素用自己的 delay |

`extrapolateLeft/Right: 'clamp'` 不写，动画跑完会往回倒，画面会「回弹」，这是最常见的画面瑕疵。

`spring` 的 `frame` 是**负数时不报错也不动**，这是可以做「延后入场」的原因，不要额外写 if。

## 4. 可用 API 清单（照这个 import，别的都不要用）

能直接从 `remotion` 导入：

```
AbsoluteFill, Composition, Still, Sequence, Series, useCurrentFrame, useVideoConfig,
spring, interpolate, interpolateColors, Easing, random, Img, staticFile,
Audio, Html5Audio, OffthreadVideo, delayRender, continueRender, getInputProps
```

**不存在，写了就打包失败**：`@remotion/transitions`（`TransitionSeries`）、`@remotion/zod-types` 以外的生态包、`measureSpring`、任何需要 `npm install` 的第三方库（`framer-motion`、`gsap`、`tailwindcss` 都不可用）。

独立的 `@remotion/media`、`@remotion/effects`、`@remotion/captions` 装了但**不必用**——同样的效果用 `interpolate` 自己算更可控，也更少出错。

## 5. 失败对照表

| 报错 / 现象 | 原因 | 改法 |
| --- | --- | --- |
| `Can't resolve './Root'` | `Root.tsx` 放进了子目录，但入口按根目录找 | `Root.tsx` 放项目根（`path` 写 `"Root.tsx"`，不加目录） |
| `Can't resolve '@remotion/transitions'` | 用了不存在的包 | 改用第 2.3 节的 `<Sequence>` + `Fade` |
| `Cannot find module './Xxx'` | 组件文件没一起传 | 每个 import 到的文件都要有一条 `files` 记录，路径和 import 一致 |
| `index.ts` 里有自己的代码 | 自己写了入口 | 删掉，只写 `Root.tsx` |
| 画面全黑 | 合成里没有背景色 | `<AbsoluteFill>` 上显式给 `background` |
| 画面回弹 | `interpolate` 没 clamp | 补 `extrapolateLeft: 'clamp'`、`extrapolateRight: 'clamp'` |
| 文字贴边 | 没留安全区 | 1920×1080 下左右至少 100px、上下 110px 内边距 |
| 字体全是默认衬线 | 用了 `fontFamily: serif` | 中文用 `fontFamily: '"HarmonyOS Sans SC", "Microsoft YaHei", sans-serif'` |
| 时长不对 | 帧数算错 | 秒 × fps = 帧。20 秒 @30fps = 600 帧 |

## 6. 工具怎么调

| 想做 | 调 | 关键参数 |
| --- | --- | --- |
| 出片 | `media.render_video` | `files`（源码数组）、`composition_id`、`still=False` |
| 先看一帧 | `media.render_video` | 同上，加 `still=True` **和 `frame`**，产物是 PNG |
| 查合成 | `media.list_compositions` | **多数时候不用调**，`render_video` 返回值里已带 `available` |

`still=True` 时**一定要传 `frame`**：第 0 帧还在入场前（透明度 0、元素没到位），渲出来是一张空画面，会让你误以为代码写错了。想看成品效果就传时长的一半——20 秒 600 帧就传 `frame=300`。出 PNG 只要几秒，比渲整片快十倍，改版式时先用它看。

`files` 每一项：`{"path": "Root.tsx", "content": "..."}`。`path` 用正斜杠，不要绝对路径。

`render_video` 一次要 30 秒到 2 分钟，**同一份源码不要连发两次**。要改就先改源码再渲，不要渲完不满意再渲一遍。

`props` 会作为 `inputProps` 传进合成——**多版本内容用 `props` 切，不要为每版改一遍源码**：

```tsx
const TitleCard: React.FC<{ title: string; subtitle: string }> = ...
```

调用时 `props={"title": "季度总结", "subtitle": "2026 Q1"}`，源码不用动。

## 7. 尺寸与帧率速查

| 场景 | 尺寸 | fps |
| --- | --- | --- |
| 横屏演示 / 官网 | 1920×1080 | 30 |
| 竖屏短视频 | 1080×1920 | 30 |
| 方形社交图 | 1080×1080 | 30 |

字号（按 1920 宽）：主标题 84–96、副标题 44、正文 30–34、角标 22–26。
竖屏 1080 宽时全部乘 0.56 左右（主标题 48–56）。

## 8. 中文排版三条

- 中文字体走 `"Microsoft YaHei", sans-serif`，不要指望 `font-weight: 800` 有粗体——雅黑只有 Regular/Bold，800 会回落到 Bold。
- 中文标题字间距用 `letterSpacing: -1` 到 `0`，不要给正值，会散。
- 一行中文超过 18 个字就要换行或缩字号，1080 宽下 44px 字号一行最多放 22 个字。
