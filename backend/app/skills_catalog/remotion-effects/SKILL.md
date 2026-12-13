---
name: remotion-effects
title: Remotion 视觉效果
description: 用 CSS filter、渐变叠层、伪元素做光效噪点暗角。不依赖 @remotion/effects，全部可渲染。
triggers: [视觉效果, 光效, 漏光, 模糊, 滤镜, 阴影, 噪点]
category: 视频制作
icon: video
enabled: true
badge: 开源
source: remotion-dev/remotion
license: Remotion License
stars: 78316
---

# 效果全用 CSS 做，不要引 `@remotion/effects`

`@remotion/effects` 虽然在本机 `node_modules` 里，但它的用法要求配 `remotion.config.ts`
和自定义 effect 注册，本机没有那套配置流程。**用 CSS 达成同样效果，代码更短、更可控。**

## 一、暗角（vignette）

最提气质的一招，任何画面加上立刻变「电影感」：

```tsx
// file: Vignette.tsx
import React from 'react';
import { AbsoluteFill } from 'remotion';

export const Vignette: React.FC<{ strength?: number }> = ({ strength = 0.55 }) => (
  <AbsoluteFill
    style={{
      pointerEvents: 'none',
      background: `radial-gradient(ellipse at center, rgba(0,0,0,0) 40%, rgba(0,0,0,${strength}) 100%)`,
    }}
  />
);
```

放在画面的最后（最上层），`pointerEvents: 'none'` 不影响下面。

## 二、光斑 / 漏光

两三个柔和径向渐变叠在角落，模拟镜头进光：

```tsx
// file: LightLeak.tsx
import React from 'react';
import { AbsoluteFill, interpolate, useCurrentFrame } from 'remotion';

export const LightLeak: React.FC = () => {
  const frame = useCurrentFrame();
  // 缓慢左右游走
  const x = interpolate(frame, [0, 300], [10, 30], { extrapolateRight: 'clamp' });
  const opacity = interpolate(frame, [0, 40], [0, 0.5], { extrapolateRight: 'clamp' });

  return (
    <AbsoluteFill style={{ pointerEvents: 'none', overflow: 'hidden' }}>
      <div
        style={{
          position: 'absolute',
          top: -200,
          left: `${x}%`,
          width: 900,
          height: 900,
          borderRadius: '50%',
          background: 'radial-gradient(circle, rgba(56,189,248,0.35) 0%, rgba(56,189,248,0) 70%)',
          opacity,
          filter: 'blur(40px)',
        }}
      />
      <div
        style={{
          position: 'absolute',
          bottom: -300,
          right: '8%',
          width: 700,
          height: 700,
          borderRadius: '50%',
          background: 'radial-gradient(circle, rgba(168,85,247,0.28) 0%, rgba(168,85,247,0) 70%)',
          opacity,
          filter: 'blur(50px)',
        }}
      />
    </AbsoluteFill>
  );
};
```

关键：`radial-gradient` 到边缘必须透明（`rgba(...,0)`），`filter: blur()` 把硬边化开。
**叠在深色底上最好看**，白底上会显脏。

## 三、噪点（film grain）

细密颗粒感，让纯色背景不显得像 PPT：

```tsx
// file: Grain.tsx
import React from 'react';
import { AbsoluteFill } from 'remotion';

export const Grain: React.FC<{ opacity?: number }> = ({ opacity = 0.05 }) => (
  <AbsoluteFill
    style={{
      pointerEvents: 'none',
      opacity,
      mixBlendMode: 'overlay',
      // 用 SVG feTurbulence 造噪点，不需要图片素材
      backgroundImage: `url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='200' height='200'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.85' numOctaves='3'/%3E%3C/filter%3E%3Crect width='200' height='200' filter='url(%23n)'/%3E%3C/svg%3E")`,
      backgroundRepeat: 'repeat',
    }}
  />
);
```

`opacity` 别超过 0.08，超过就像画质差了。`mixBlendMode: 'overlay'` 让它在深底和浅底上都融合。

## 四、毛玻璃卡片

卡片背后有内容时用这个，比实色卡片高级：

```tsx
<div
  style={{
    background: 'rgba(255,255,255,0.08)',
    backdropFilter: 'blur(20px)',
    border: '1px solid rgba(255,255,255,0.14)',
    borderRadius: 24,
    padding: 40,
  }}
>
```

`backdropFilter` 在 Chromium 里可用（本机就是 Chromium 渲染），比 `filter` 更准。

## 五、渐变文字

标题要出彩时：

```tsx
<div
  style={{
    fontSize: 96,
    fontWeight: 900,
    background: 'linear-gradient(90deg, #38BDF8, #A855F7)',
    WebkitBackgroundClip: 'text',
    WebkitTextFillColor: 'transparent',
    backgroundClip: 'text',
  }}
>
  渐变标题
</div>
```

两个 `Webkit` 前缀都要写，只写 `backgroundClip` 不生效。

## 六、故障风（glitch）

偏移 + 色差，适合科技类片头：

```tsx
const glitch = Math.sin(frame * 0.8) * (frame > 20 && frame < 45 ? 6 : 0);
<div style={{ position: 'relative' }}>
  <div style={{ position: 'absolute', color: '#F43F5E', transform: `translateX(${glitch}px)`, opacity: 0.7 }}>
    {text}
  </div>
  <div style={{ position: 'absolute', color: '#38BDF8', transform: `translateX(${-glitch}px)`, opacity: 0.7 }}>
    {text}
  </div>
  <div style={{ color: '#F8FAFC' }}>{text}</div>
</div>
```

用 `Math.sin(frame * 0.8)` 而不是 `random()`：`random()` 每帧跳变太剧烈，`sin` 有连续性更像信号故障。

## 效果叠加顺序

从下到上依次：

1. 背景色 / 背景渐变
2. 内容（文字、卡片、图表）
3. 光斑 / 漏光（`pointerEvents: none`）
4. 暗角（`pointerEvents: none`）
5. 噪点（`pointerEvents: none`，放最上）

**顺序错了会出现「暗角盖住文字」「噪点盖住光斑」**。

## 不要做的事

- 不要 `import { blur } from '@remotion/effects/blur'`：那套 API 要配 `remotion.config.ts` 和 effect 注册，本机没有配置流程。
- 不要给整帧加 `filter: blur(2px)` 当「柔焦」：会把文字一起糊掉，且每帧重算很慢。
- 不要用 `box-shadow` 做大面积发光：`radial-gradient` + `blur` 更快、效果更好。
- 不要在 1080p 上叠超过 3 层全屏透明图层：每层都要合成，渲染时间线性增加。
