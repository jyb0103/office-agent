---
name: remotion-subtitle-transcribe
title: Remotion 字幕转写
description: 本机没有 whisper-webgpu / mediabunny，视频音轨转不了字幕。转写走 audio-to-text，字幕靠手写数组。
triggers: [字幕转写, 语音转字幕, 自动字幕, 转写字幕]
category: 视频制作
icon: video
enabled: true
badge: 开源
source: remotion-dev/remotion
license: Remotion License
stars: 78316
---

# 本机转不了音轨，字幕靠「先转文本 + 手写时间点」

`@remotion/whisper-webgpu`、`mediabunny`、`@mediabunny/server` 这三个包本机都没有，
也没法 `npm install`。所以「扔一段音频进去自动出 SRT」这条路走不通。

## 正确链路

1. 用户给了音视频素材 → 用 **`audio-to-text` 技能**（本机有独立的转写工具）拿到文本。
2. 拿到文本后，**按句拆成数组**，自己分配时间点。
3. 用下面的字幕组件渲染进视频。

不要试图在 Remotion 合成里做转写：合成只在渲染时跑几百毫秒一帧，跑不了模型推理。

## 字幕组件（逐句显示）

```tsx
// file: Subtitles.tsx
import React from 'react';
import { interpolate, useCurrentFrame } from 'remotion';

export type Cue = { text: string; from: number; to: number };

/** 把台词按秒切成 cue。fps=30 时 1 秒 = 30 帧。 */
export const Subtitles: React.FC<{ cues: Cue[] }> = ({ cues }) => {
  const frame = useCurrentFrame();
  const active = cues.find((c) => frame >= c.from && frame < c.to);
  if (!active) return null;

  // 进出各 4 帧的淡入淡出，避免硬切
  const opacity = interpolate(
    frame,
    [active.from, active.from + 4, active.to - 4, active.to],
    [0, 1, 1, 0],
    { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' },
  );

  return (
    <div
      style={{
        position: 'absolute',
        bottom: 110,
        left: 0,
        right: 0,
        display: 'flex',
        justifyContent: 'center',
        opacity,
      }}
    >
      <div
        style={{
          maxWidth: '82%',
          padding: '16px 32px',
          background: 'rgba(0,0,0,0.62)',
          borderRadius: 14,
          color: '#F8FAFC',
          fontSize: 42,
          fontWeight: 600,
          lineHeight: 1.4,
          textAlign: 'center',
        }}
      >
        {active.text}
      </div>
    </div>
  );
};
```

用法：台词数组按「每句停留 2–3 秒」排，`fps=30` 时一句 60–90 帧：

```tsx
const CUES: Cue[] = [
  { text: '这句话是第一句', from: 30, to: 120 },
  { text: '这是第二句，接着来', from: 120, to: 210 },
  { text: '最后一句收尾', from: 210, to: 300 },
];
```

## 逐字高亮（KTV 效果）

比整句切换更有节奏感，但要算每句的字数：

```tsx
// file: KaraokeSubtitle.tsx
import React from 'react';
import { useCurrentFrame } from 'remotion';

export const KaraokeSubtitle: React.FC<{
  text: string;
  from: number;
  to: number;
}> = ({ text, from, to }) => {
  const frame = useCurrentFrame();
  const chars = Array.from(text);
  const progress = Math.min(1, Math.max(0, (frame - from) / Math.max(1, to - from)));
  const lit = Math.floor(chars.length * progress);

  return (
    <div
      style={{
        position: 'absolute',
        bottom: 120,
        left: 0,
        right: 0,
        textAlign: 'center',
        fontSize: 48,
        fontWeight: 700,
      }}
    >
      {chars.map((ch, i) => (
        <span key={i} style={{ color: i < lit ? '#38BDF8' : 'rgba(248,250,252,0.55)' }}>
          {ch}
        </span>
      ))}
    </div>
  );
};
```

`Array.from(text)` 而不是 `text.split('')`——中文和 emoji 用 `split` 会被拆坏。

## 时间点怎么估

没有真实音轨时，按「中文口语每秒 4–5 个字」估：

| 一句字数 | 停留帧数（30fps） |
| --- | --- |
| 10 字 | 60–75 |
| 15 字 | 90–110 |
| 20 字 | 120–150 |

宁可慢一点让人读完，不要按字数精确卡点——观众跟不上。

## 不要做的事

- 不要 `import { transcribe } from '@remotion/whisper-webgpu'`：包不存在。
- 不要 `import { parseMedia } from 'mediabunny'`：包不存在。
- 不要在合成里做任何 I/O 或推理：合成是纯函数，`delayRender` 等太久会超时。
- 不要指望自动生成 SRT：本机没有这个能力，字幕内容必须由你（模型）写出来。
