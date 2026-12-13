---
name: remotion-map
title: Remotion 地图动画
description: 地图与地理动画：静态底图、路线动画、标记、镜头跟随。
triggers: [地图动画, 路线动画, 地理, 轨迹, 飞行]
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

# Remotion Maps

Choose exactly one technique from the intended shot, then load only that technique's `TECHNIQUE.md`.
Every technique directory is self-contained and may be removed without breaking the others.

## [Static map](techniques/static-map/TECHNIQUE.md)

- Requires you grab a satellite image and mount it in a `<Img>` tag, and animate on top

## [Mapbox](techniques/mapbox/TECHNIQUE.md)

- Requires a Mapbox key
- Nicer styles by default
- Map can display a round globe when zoomed out
- Includes nice 3D buildings such as the Eiffel tower

## [MapLibre](techniques/maplibre/TECHNIQUE.md)

- Requires no API key, fully free
- Does not include 3D building

## [MapTiler](techniques/maptiler/TECHNIQUE.md)

- Uses MapTiler
- Annotations can be drawn on top of geographic features: borders, rivers, labels

## [CesiumJS](techniques/cesium/TECHNIQUE.md)

- Flythroughs through terrain and mountains
- "Flight simulator" perspective