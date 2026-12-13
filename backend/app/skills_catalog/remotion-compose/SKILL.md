---
name: remotion-compose
title: Remotion 写合成
description: 项目只有一个文件入口 Root.tsx。这里说清文件怎么摆、Composition 怎么注册、多合成与多场景怎么组织。
triggers: [写合成, 建合成, 搭项目, 新建视频, 视频结构, 场景]
category: 视频制作
icon: video
enabled: true
badge: 开源
source: remotion-dev/remotion
license: Remotion License
stars: 78316
---

# 项目结构：只有 `Root.tsx` 是必需的

本机不跑脚手架，不生成 `package.json`，也不执行 `npm install`。渲染时项目从
`files` 数组凭空拼出来，所以**你传什么就是什么**。

```
项目根/
├── Root.tsx        ← 必需。export const RemotionRoot，里面注册 <Composition>
├── Sections.tsx    ← 可选。子组件，按 import 关系一起传
└── （没有 index.ts）
```

`index.ts` 由运行时自动写，内容是：

```ts
import { registerRoot } from 'remotion';
import { RemotionRoot } from './Root';
registerRoot(RemotionRoot);
```

**自己写一遍会被覆盖**，而且如果写成别的导出名，整包就找不到根组件。别写。

## `Root.tsx` 的最小形状

```tsx
import React from 'react';
import { Composition } from 'remotion';

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Composition
        id="MyVideo"
        component={MyVideo}
        durationInFrames={150}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={{ title: '标题' }}
      />
    </>
  );
};
```

四条硬要求：

1. 导出名必须是 **`RemotionRoot`**（不是 `Root`、不是 default）。
2. `id` 是字符串，之后 `composition_id` 就是它。**中文 id 可以，但少用**，报错信息里不好看。
3. `durationInFrames` 必须是整数。用算式（`30 * 5`）也行，`list_compositions` 认得出来。
4. `component` 必须在同一个文件里定义或 import 进来。

## 多合成：一个项目出多个片子

同一份源码里注册多个 `<Composition>`，用 `composition_id` 选：

```tsx
export const RemotionRoot: React.FC = () => (
  <>
    <Composition id="Landscape" component={Wide} durationInFrames={150} fps={30} width={1920} height={1080} />
    <Composition id="Portrait" component={Tall} durationInFrames={150} fps={30} width={1080} height={1920} />
  </>
);
```

**横竖两版共用一套文案时这么做**，比改两遍源码省事。渲染时 `composition_id="Portrait"` 即可。

## 多场景：一个合成里串多幕

不要注册多个 Composition 再拼接（本机没有 `@remotion/transitions` 的 `TransitionSeries`）。
用 `<Sequence>` 在一个合成内部排时间：

```tsx
import { AbsoluteFill, Sequence } from 'remotion';

export const MyVideo: React.FC = () => (
  <AbsoluteFill style={{ background: '#0B1220' }}>
    <Sequence from={0} durationInFrames={120}>
      <Act1 />
    </Sequence>
    <Sequence from={120} durationInFrames={150}>
      <Act2 />
    </Sequence>
    <Sequence from={270} durationInFrames={90}>
      <Act3 />
    </Sequence>
  </AbsoluteFill>
);
```

总时长 = 120 + 150 + 90 = 360 帧。`Sequence` 的 `from` 是**绝对帧**，要自己累加。
`Sequence` 内部 `useCurrentFrame()` 从 0 开始，不用减偏移。

要转场重叠就把后一段的 `from` 提前、前一段的 `durationInFrames` 加长，见 `remotion-transitions` 技能。

## 文件怎么拆

| 情况 | 拆法 |
| --- | --- |
| 一个 20 秒内的短片 | 全写在 `Root.tsx`，一个文件最省事 |
| 有 3 个以上场景 | `Root.tsx` 只做注册，每幕一个文件 `Act1.tsx`… |
| 有复用组件（卡片、条、图表） | 抽到 `Parts.tsx`，各幕 import |

**拆得越细，`files` 数组越长，输出 token 越多**。20 秒的片子拆成 6 个文件不值得——
一个 200 行的 `Root.tsx` 比 6 个 40 行的文件便宜。

## 传文件的规则

```json
"files": [
  {"path": "Root.tsx", "content": "..."},
  {"path": "Sections.tsx", "content": "..."}
]
```

- `path` 用**正斜杠**，相对项目根，不要 `./`、不要盘符。
- `Root.tsx` 必须在**项目根**（`path` 就是 `"Root.tsx"`），放子目录要在 import 里写对相对路径。
- 每个被 `import` 的文件都要有一条记录，漏一个就是 `Cannot find module`。
- `content` 是完整文件内容，不是片段。

## 视频排版（不是网页排版）

- **一个画面只说一件事**。标题 + 三条卡片就满了，再加就是堆。
- 1920×1080 下：左右留 100px、上下留 110px，内容不出这个框。
- 字号：主标题 84–96、副标题 44、正文 30–34、角标 22–26。**比网页大得多**，因为观众在手机上看。
- 一行中文不超过 18 字；超了就缩字号或换行。
- 每屏至少留 30 帧静止让人读完，全程都在动会显得廉价。

## 不要做的事

- 不要写 `index.ts`、`package.json`、`remotion.config.ts`：运行时自己管，写了也被覆盖或忽略。
- 不要 `import` 任何需要 npm 安装的第三方包（`framer-motion`、`gsap`、`tailwindcss`、`chart.js`）。
- 不要把 `Root.tsx` 放进 `src/` 然后 `path` 写 `"Root.tsx"`——文件位置和 path 必须一致。
