---
name: remotion-media-utils
title: Remotion 媒体处理
description: 浏览器里读写音视频：取时长、尺寸、元数据，裁剪与拼接素材。
triggers: [媒体信息, 视频信息, 音频时长, 裁剪素材]
category: 视频制作
icon: video
enabled: true
badge: 开源
source: remotion-dev/remotion
license: Remotion License
stars: 78316
---

> 开源来源：remotion-dev/remotion（Remotion License，★ 78,316）。正文按本机工具与流程改写，保留上游的做法与验收标准。

## 本环境的做法（先读这段）

本机没有可交互的 Remotion Studio，agent 的代码沙箱也跑不了外部命令（也不能自己装依赖），
所以官方技能里的命令行一律换成项目自己的工具：

| 官方做法 | 这里怎么做 |
| --- | --- |
| `npx remotion compositions` | `media.list_compositions`（只打包不渲染，秒回） |
| `npx remotion render <id> out.mp4` | `media.render_video`（files 传源码，composition_id 传 id） |
| `npx remotion still` | `media.render_video` 加 `still=True`（出 PNG 静帧） |
| `npx remotion studio` | 没有 Studio，改用 `still=True` 先出一张静帧看画面 |

写合成的基本形状：

- 必须有 `Root.tsx`：里面用 `<Composition>` 注册合成，给出 id、时长、帧率、尺寸。
- `index.ts` 由运行时自动提供（它会 `registerRoot`），**不要自己写**，写了也会被覆盖。
- 其他组件文件按 import 关系一并传给 `files`，例如 `files=[{"path":"Root.tsx","content":"..."},
  {"path":"Card.tsx","content":"..."}]`。
- `media.render_video` 的 `props` 会作为 `inputProps` 传给合成。

一次典型流程：

1. 写 `Root.tsx` 与各组件文件。
2. `media.list_compositions` 确认合成 id、尺寸、帧率（这一步只打包，几秒）。
3. `media.render_video` 出片。想先看画面就加 `still=True` 出静帧。
4. 渲染要几十秒到几分钟，属正常，不要重复触发。

Mediabunny is a multimedia library for dealing with audio and video in the browser.
Here is a compact overview of its capabilities: https://mediabunny.dev/llms.txt

## Getting audio duration

See [get-audio-duration.md](get-audio-duration.md) for getting the duration of an audio file in seconds with Mediabunny.

## Getting video dimensions

See [get-video-dimensions.md](get-video-dimensions.md) for getting the width and height of a video file with Mediabunny.

## Getting video duration

See [get-video-duration.md](get-video-duration.md) for getting the duration of a video file in seconds with Mediabunny.