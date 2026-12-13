---
name: remotion-components
title: Remotion 现成组件
description: 本机没有 Elements 组件库，也不能装。标题条、下三分之一、图表这些要自己写，这里给现成代码。
triggers: [现成组件, 组件库, 元素库, 标题条, 下三分之一]
category: 视频制作
icon: video
enabled: true
badge: 开源
source: remotion-dev/remotion
license: Remotion License
stars: 78316
---

# 没有 Elements 组件库，组件自己写

`@remotion/elements` 不在本机 `node_modules` 里，也不能 `npm install`。
网上看到的下三分之一条、标题条、图表组件都要自己写。常用的三个放在下面，复制即用。

## 下三分之一（人名条）

采访、讲解、人物介绍的标准件：

```tsx
// file: LowerThird.tsx
import React from 'react';
import { interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';

export const LowerThird: React.FC<{
  name: string;
  role: string;
  start?: number;
}> = ({ name, role, start = 0 }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const enter = spring({
    frame: frame - start,
    fps,
    config: { damping: 200 },
    durationInFrames: 20,
  });
  const exit = interpolate(frame, [start + 90, start + 105], [1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  return (
    <div
      style={{
        position: 'absolute',
        left: 100,
        bottom: 120,
        opacity: exit,
        transform: `translateX(${(1 - enter) * -60}px)`,
        display: 'flex',
        alignItems: 'center',
        gap: 20,
      }}
    >
      <div style={{ width: 6, height: 76, background: '#38BDF8', borderRadius: 3 }} />
      <div>
        <div style={{ fontSize: 46, fontWeight: 700, color: '#F8FAFC' }}>{name}</div>
        <div style={{ fontSize: 28, color: '#94A3B8', marginTop: 4 }}>{role}</div>
      </div>
    </div>
  );
};
```

左边那条竖线是视觉锚点，**别省**——只有文字时在复杂背景上会飘。

## 标题条（章节卡）

```tsx
// file: ChapterTitle.tsx
import React from 'react';
import { interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';

export const ChapterTitle: React.FC<{ index: string; title: string }> = ({
  index, title,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const enter = spring({ frame, fps, config: { damping: 200 }, durationInFrames: 24 });
  const line = interpolate(frame, [8, 32], [0, 120], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  return (
    <div style={{ position: 'absolute', left: 120, top: '42%' }}>
      <div style={{ fontSize: 96, fontWeight: 900, color: '#38BDF8', opacity: 0.35, lineHeight: 1 }}>
        {index}
      </div>
      <div
        style={{
          fontSize: 68,
          fontWeight: 800,
          color: '#F8FAFC',
          marginTop: -20,
          opacity: enter,
          transform: `translateY(${(1 - enter) * 30}px)`,
        }}
      >
        {title}
      </div>
      <div style={{ width: line, height: 4, background: '#38BDF8', marginTop: 20, borderRadius: 2 }} />
    </div>
  );
};
```

大号半透明序号压在标题左上，是「有设计感」最省事的一招。用 `opacity: 0.35` 而不是灰色，
这样它跟着强调色走。

## 简易柱状图

不引图表库，用 div 摆：

```tsx
// file: BarChart.tsx
import React from 'react';
import { interpolate, useCurrentFrame } from 'remotion';

const DATA = [
  { label: '一月', value: 32 },
  { label: '二月', value: 58 },
  { label: '三月', value: 41 },
  { label: '四月', value: 76 },
];

export const BarChart: React.FC = () => {
  const frame = useCurrentFrame();
  const max = Math.max(...DATA.map((d) => d.value));

  return (
    <div style={{ display: 'flex', alignItems: 'flex-end', gap: 40, height: 420 }}>
      {DATA.map((d, i) => {
        const h = interpolate(frame, [i * 8, i * 8 + 26], [0, (d.value / max) * 100], {
          extrapolateLeft: 'clamp',
          extrapolateRight: 'clamp',
        });
        return (
          // 列容器必须有确定高度（height:'100%'），否则柱子 height:'x%' 相对
          // 一个「高度由内容决定」的盒子算，结果是 0，画面只剩标签没有柱
          <div
            key={d.label}
            style={{ display: 'flex', flexDirection: 'column', height: '100%', flex: 1 }}
          >
            <div style={{ flex: 1, display: 'flex', alignItems: 'flex-end' }}>
              <div
                style={{
                  width: '100%',
                  height: `${Math.max(1, h)}%`,
                  background: 'linear-gradient(180deg, #38BDF8, #0EA5E9)',
                  borderRadius: '8px 8px 0 0',
                }}
              />
            </div>
            <div style={{ height: 44, fontSize: 24, color: '#94A3B8', textAlign: 'center', lineHeight: '44px' }}>
              {d.label}
            </div>
          </div>
        );
      })}
    </div>
  );
};
```

柱子从下往上长，靠 `height` 百分比。**列容器必须 `height: '100%'`**——
不给高度时 `height: '86%'` 会相对「由内容决定的盒子」计算，得出 0，画面只剩标签没有柱。
`Math.max(1, h)` 保证起始那一帧也有 1% 的高度，不然柱子从画面里凭空出现。

## 不要做的事

- 不要 `import` 任何 `@remotion/elements`、`@remotion/three`、`@remotion/skia` —— 都没装。
- 不要引 `chart.js`、`recharts`、`echarts` —— 需要 `npm install`，本机不行。
- 不要指望 `@remotion/cli/config` 去加载组件——那个包是给 CLI 用的配置文件，本机没有 CLI。
