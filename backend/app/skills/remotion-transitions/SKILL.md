---
name: remotion-transitions
title: Remotion 转场
description: 本机没有 @remotion/transitions 包。转场用 Sequence 叠加 + 透明度/位移自己做，这里给四种可直接用的写法。
triggers: [转场, 过渡, 场景切换, 淡入淡出, 擦除, 滑入]
category: 视频制作
icon: video
enabled: true
badge: 开源
source: remotion-dev/remotion
license: Remotion License
stars: 78316
---

# 本机没有 `@remotion/transitions`，别写 TransitionSeries

`import { TransitionSeries } from '@remotion/transitions'` 在本机**一定打包失败**——
`node_modules` 里没有这个包，也不能 `npm install`。

下面四种写法全部只依赖 `remotion` 主包，复制就能跑。核心思路是：
**前后两个场景在时间上重叠 N 帧，重叠区里一个淡出一个淡入**。

## 通用外壳：交叉淡化

```tsx
// file: CrossFade.tsx
import React from 'react';
import { AbsoluteFill, interpolate, useCurrentFrame } from 'remotion';

/** 把子场景包一层，在 [inStart, inEnd] 里淡入。 */
export const FadeIn: React.FC<{
  children: React.ReactNode;
  inStart: number;
  inEnd: number;
}> = ({ children, inStart, inEnd }) => {
  const frame = useCurrentFrame();
  const opacity = interpolate(frame, [inStart, inEnd], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  return <AbsoluteFill style={{ opacity }}>{children}</AbsoluteFill>;
};

/** 在 [outStart, outEnd] 里淡出。 */
export const FadeOut: React.FC<{
  children: React.ReactNode;
  outStart: number;
  outEnd: number;
}> = ({ children, outStart, outEnd }) => {
  const frame = useCurrentFrame();
  const opacity = interpolate(frame, [outStart, outEnd], [1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  return <AbsoluteFill style={{ opacity }}>{children}</AbsoluteFill>;
};
```

用法：两幕各 120 帧、重叠 15 帧，总时长 = 120 + 120 − 15 = 225 帧。

```tsx
import { AbsoluteFill, Sequence } from 'remotion';
import { FadeIn, FadeOut } from './CrossFade';

export const TwoAct: React.FC = () => (
  <AbsoluteFill style={{ background: '#0B1220' }}>
    <Sequence from={0} durationInFrames={120}>
      <FadeOut outStart={105} outEnd={120}>
        <ActA />
      </FadeOut>
    </Sequence>
    <Sequence from={105} durationInFrames={120}>
      <FadeIn inStart={0} inEnd={15}>
        <ActB />
      </FadeIn>
    </Sequence>
  </AbsoluteFill>
);
```

`Sequence` 里的 `useCurrentFrame()` 是**相对这一段的**，从 0 开始，不用自己减偏移。

## 写法二：推入（下一个场景从右侧推进来）

比淡化更有力度，适合章节切换：

```tsx
// file: PushIn.tsx
import React from 'react';
import { AbsoluteFill, interpolate, Easing, useCurrentFrame } from 'remotion';

export const PushIn: React.FC<{
  children: React.ReactNode;
  start: number;
  duration: number;
}> = ({ children, start, duration }) => {
  const frame = useCurrentFrame();
  const x = interpolate(frame, [start, start + duration], [100, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.out(Easing.cubic),
  });
  return (
    <AbsoluteFill style={{ transform: `translateX(${x}%)` }}>{children}</AbsoluteFill>
  );
};
```

## 写法三：擦除（一条竖线扫过去）

适合「前后对比」「数据揭示」：

```tsx
// file: Wipe.tsx
import React from 'react';
import { AbsoluteFill, interpolate, useCurrentFrame } from 'remotion';

export const Wipe: React.FC<{
  from: React.ReactNode;
  to: React.ReactNode;
  start: number;
  duration: number;
}> = ({ from, to, start, duration }) => {
  const frame = useCurrentFrame();
  const edge = interpolate(frame, [start, start + duration], [0, 100], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  return (
    <AbsoluteFill>
      <AbsoluteFill>{from}</AbsoluteFill>
      <AbsoluteFill style={{ clipPath: `inset(0 ${100 - edge}% 0 0)` }}>{to}</AbsoluteFill>
    </AbsoluteFill>
  );
};
```

`clipPath` 的 `inset(上 右 下 左)`，用右侧裁掉的比例做「从左往右揭开」。

## 写法四：缩放切换

前一幕放大淡出、后一幕从小放大，适合重点强调：

```tsx
// file: ZoomSwap.tsx
import React from 'react';
import { AbsoluteFill, interpolate, useCurrentFrame } from 'remotion';

export const ZoomSwap: React.FC<{
  from: React.ReactNode;
  to: React.ReactNode;
  start: number;
  duration: number;
}> = ({ from, to, start, duration }) => {
  const frame = useCurrentFrame();
  const t = interpolate(frame, [start, start + duration], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  return (
    <AbsoluteFill>
      <AbsoluteFill style={{ opacity: 1 - t, transform: `scale(${1 + t * 0.3})` }}>
        {from}
      </AbsoluteFill>
      <AbsoluteFill style={{ opacity: t, transform: `scale(${0.7 + t * 0.3})` }}>
        {to}
      </AbsoluteFill>
    </AbsoluteFill>
  );
};
```

## 转场时长怎么定

| 视频类型 | 重叠帧数（30fps） | 说明 |
| --- | --- | --- |
| 快节奏混剪 | 6–10 帧 | 0.2–0.33 秒，只做衔接 |
| 常规讲解 | 12–18 帧 | 0.4–0.6 秒，观众能感知 |
| 抒情 / 片头 | 24–36 帧 | 0.8–1.2 秒，慢一点更高级 |

**总时长必须减去重叠**。三段各 120 帧、两处各重叠 15 帧 → 120×3 − 15×2 = 330 帧。
算错会在结尾出现一段静止画面（超出时长的部分不播）。

## 不要做的事

- 不要 `import { TransitionSeries } from '@remotion/transitions'` —— 本机没有这个包，写了必失败。
- 不要用 `@remotion/paths` 画路径转场：能 import，但 `evolvePath` 要另配 dash 动画，代码量翻三倍，收益不如上面四种。
- 不要在转场里叠 `filter: blur()` 做运动模糊：Remotion 逐帧渲染时模糊会糊成一片，看起来像掉帧。
