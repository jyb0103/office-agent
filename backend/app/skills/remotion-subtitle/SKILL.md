---
name: remotion-subtitle
title: Remotion 字幕显示
description: 用本机可用的 @remotion/captions 解析 SRT，配三种字幕组件（整句切换、中英双行、逐字高亮）。SRT 内容要内联成字符串。
triggers: [字幕, 字幕条, srt, 字幕高亮, 导入字幕]
category: 视频制作
icon: video
enabled: true
badge: 开源
source: remotion-dev/remotion
license: Remotion License
stars: 78316
---

# `@remotion/captions` 能用，SRT 要内联

本机有 `@remotion/captions`（`parseSrt` / `parseVtt` / `serializeSrt` / `createTikTokStyleCaptions` 都在）。
但**没有文件系统访问**：SRT 不能从磁盘读，要作为字符串写进代码。

## 第一步：把 SRT 解析成帧号

`parseSrt` 输出的是毫秒，要自己换成帧：

```ts
// file: cues.ts
import { parseSrt } from '@remotion/captions';

export type Cue = { text: string; from: number; to: number };

/** srt 是整段 SRT 文本，fps 是合成的帧率。 */
export const srtToCues = (srt: string, fps: number): Cue[] => {
  const { captions } = parseSrt({ input: srt });
  return captions.map((c) => ({
    text: (c.text || '').replace(/\n+/g, ' ').trim(),
    from: Math.round((c.startMs / 1000) * fps),
    to: Math.round((c.endMs / 1000) * fps),
  }));
};
```

`parseSrt` 返回 `{ captions: Caption[] }`，每项有 `text` / `startMs` / `endMs`。
**解析结果里换行要压成空格**，否则字幕会突然跳行。

## 第二步：字幕组件

### 整句切换（最稳）

```tsx
// file: Subtitles.tsx
import React from 'react';
import { interpolate, useCurrentFrame } from 'remotion';
import type { Cue } from './cues';

export const Subtitles: React.FC<{ cues: Cue[] }> = ({ cues }) => {
  const frame = useCurrentFrame();
  const active = cues.find((c) => frame >= c.from && frame < c.to);
  if (!active) return null;

  const opacity = interpolate(
    frame,
    [active.from, active.from + 4, active.to - 4, active.to],
    [0, 1, 1, 0],
    { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' },
  );

  return (
    <div style={{ position: 'absolute', bottom: 110, left: 0, right: 0, display: 'flex', justifyContent: 'center', opacity }}>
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

### 中英双行（默认建议加）

`Cue` 加一个可选 `en` 字段，中文主行、英文次行：

```tsx
<div style={{ fontSize: 42, fontWeight: 600, lineHeight: 1.35, textAlign: 'center' }}>
  {active.text}
  {active.en ? (
    <div
      style={{
        marginTop: 6,
        fontSize: 21,
        fontWeight: 500,
        letterSpacing: 2.4,
        textTransform: 'uppercase',
        opacity: 0.72,
      }}
    >
      {active.en}
    </div>
  ) : null}
</div>
```

- 英文**全大写 + 加字距**，像片头字幕；字号压到中文的一半，抢主行就不好看了
- 英文是给人「扫一眼」用的，**意译优先**，别逐字对译（"光伏板"写 `SOLAR PANEL`，不是 `PHOTOVOLTAIC PANEL`）
- 两行加起来超过 3 行，说明这句太长——**拆成两句**，不要缩字号

### 逐字高亮（短视频风）

一条字幕从暗到亮逐字推进，比整句切换抓注意力：

```tsx
// file: Karaoke.tsx
import React from 'react';
import { useCurrentFrame } from 'remotion';
import type { Cue } from './cues';

export const Karaoke: React.FC<{ cues: Cue[] }> = ({ cues }) => {
  const frame = useCurrentFrame();
  const active = cues.find((c) => frame >= c.from && frame < c.to);
  if (!active) return null;

  const chars = Array.from(active.text);
  const progress = Math.min(
    1,
    Math.max(0, (frame - active.from) / Math.max(1, active.to - active.from)),
  );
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

## 第三步：接进合成

```tsx
export const Ep: React.FC<{ srt: string }> = ({ srt }) => {
  const { fps } = useVideoConfig();
  const cues = srtToCues(srt, fps);
  return (
    <AbsoluteFill style={{ background: '#0B1220' }}>
      {/* 画面内容 */}
      <Karaoke cues={cues} />
    </AbsoluteFill>
  );
};
```

## 没有 SRT 时自己排时间

用户只给了台词文本时，按「中文口语每秒 4–5 个字」估：

| 一句字数 | 停留帧数（30fps） |
| --- | --- |
| 10 字 | 60–75 |
| 15 字 | 90–110 |
| 20 字 | 120–150 |

**宁可慢一点**，观众跟不上比片子长两秒糟得多。

## 字幕排版五条

- 底部留 110px 以上，不要压到底边。
- 一句最多 2 行，超过就拆成两条 cue。
- 中文一行不超过 20 字；1080 宽下 42px 字号一行最多 22 字。
- 背景用 `rgba(0,0,0,0.6)` 半透明黑条，纯黑太硬、无背景在亮画面上看不清。
- 进出各留 4 帧淡入淡出，硬切会闪。

## 不要做的事

- 不要从磁盘读 SRT（没有文件系统），内容必须内联成字符串。
- 不要用 `@remotion/whisper-webgpu` 自动转写（包不存在），转写走 `audio-to-text` 技能。
- 不要把字幕做成 `position: fixed` 或 `bottom: 0`：Remotion 里没有视口概念，`fixed` 会跑到奇怪位置。
