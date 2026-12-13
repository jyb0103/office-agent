---
name: remotion-export
title: Remotion 渲染导出
description: 出片就是 media.render_video 一次调用。编解码、透明通道、超时这些参数怎么填。
triggers: [渲染, 导出, 输出视频, 出片, 透明背景]
category: 视频制作
icon: video
enabled: true
badge: 开源
source: remotion-dev/remotion
license: Remotion License
stars: 78316
---

# 出片只需要一次调用

本机没有 `remotion.config.ts`，也不能跑 `npx remotion render`。
**所有渲染参数都是 `media.render_video` 的入参**，不需要写配置文件。

## 标准出片

```json
{
  "files": [
    {"path": "Root.tsx", "content": "..."},
    {"path": "Stats.tsx", "content": "..."}
  ],
  "composition_id": "Stats",
  "output_name": "季度数据",
  "timeout_sec": 300
}
```

产物落到会话产物目录，返回里带 `artifact_id`、`filename`、`width`、`height`、`fps`、`duration_sec`、`available`。

## 参数对照

| 参数 | 默认 | 什么时候改 |
| --- | --- | --- |
| `codec` | `h264` | 要透明背景用 `vp8` 或 `prores`；要 GIF 用 `gif` |
| `width` / `height` | 用合成自己的 | 只做临时改尺寸，别用它替代合成里的设置 |
| `fps` | 用合成自己的 | 同上 |
| `props` | `{}` | 多版本内容用 props 切，不要改源码 |
| `timeout_sec` | `300` | 60 秒以上的片子给 `600` |
| `still` | `false` | 只想看画面就 `true`，**同时要给 `frame`** |

## 透明背景

`codec` 用 `vp8`（输出 `.webm`）或 `prores`（输出 `.mov`），且合成里不能有实色背景层：

```tsx
// 不要写 background，或者写 background: 'transparent'
<AbsoluteFill style={{ justifyContent: 'center', alignItems: 'center' }}>
```

`h264` 不支持 alpha 通道，用 `h264` 出来一定是黑底。

## 时长与等待

| 片长（1920×1080 @30fps） | 大致渲染时间 |
| --- | --- |
| 10 秒 / 300 帧 | 20–40 秒 |
| 20 秒 / 600 帧 | 40–90 秒 |
| 60 秒 / 1800 帧 | 2–4 分钟 |

**一次渲染只发一次调用**。渲到一半再发一次会起两个进程抢 CPU，两个都变慢。
要改内容就等上一次结束后再渲。

`timeout_sec` 给够：低于实际耗时进程会被杀，前面的时间全白花。60 秒的片子直接给 600。

## 出片后自检

返回值里核对三件事：

1. `duration_sec` 是不是你要的秒数。20 秒的片子返回 0.5 秒，说明 `durationInFrames` 或 `fps` 写错了。
2. `width` / `height` 对不对。写 1080×1920 出来 1920×1080，是合成注册时写反了。
3. `available` 里有哪些合成。多合成项目顺手确认一下渲染的是不是想要那一个。

## 不要做的事

- 不要写 `remotion.config.ts`、不要 `npx remotion render`：本机没有这套 CLI。
- 不要为了改尺寸去改源码里的 `width`/`height`——优先用调用的 `width`/`height` 参数试，定稿再写回源码。
- 不要在 `still=True` 时忘记 `frame`。
