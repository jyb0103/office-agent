---
name: remotion-timeline
title: Remotion 时间线结构
description: 把视频结构写成可单独调整的时间线，每段独立可控。
triggers: [时间线结构, 分镜编排, 可编辑结构, 片段串联]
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

把视频结构写成可单独调整的时间线：每一层的时长与嵌套关系，
以及怎么把内联效果写成可复用的形式。细则见下方参考。

要点：能用 props 参数化的就别写死；能用 data 驱动的就别写死在 JSX 里。

---

# 参考细则

> 本节摘自 Remotion 官方 Agent Skills（remotion-dev/skills，Apache-2.0 / MIT）。

### timeline-structure.md

# Editable timeline structure

Choose what the user should be able to move, trim, style, duplicate, or delete
together before adding timeline items. A scene, a captioned shot, a summary
card, or a sticker with its entrance sound can each be one editable unit.
Use plain HTML for the layout and decoration inside that unit. Add an
`Interactive` element when it needs independent selection or controls.

Write each independently editable instance as its own JSX node, with a literal
name and inline timing and appearance props. Reuse the component implementation
for repeated cards or stickers, but keep their instances separate. Use loops for
output intentionally controlled as one template, such as particles or chart
bars, rather than independently editable clips.

## Choose how items share time

| Editing behavior                                                 | Structure                                                           |
| ---------------------------------------------------------------- | ------------------------------------------------------------------- |
| Items have independent start times and do not overlap            | A named `Track`, with timing on each item                           |
| Consecutive clips should stay adjacent when one changes duration | `TransitionSeries`, with timing on each `TransitionSeries.Sequence` |
| Several layers must move, trim, or change speed together         | One timed component or `Sequence` containing those layers           |

A track is useful for scenes, music segments, cutaways, stickers, or sound
effects. Group non-overlapping siblings by role instead of giving every item
its own row. Items that remain visible together need separate tracks or a
component that contains their shared layout. Staggered entrances do not make
overlapping cards suitable for one track.

Put timing directly on components that accept it. Avoid a `Sequence` around a
single timing-capable child just to name or register it. Keep wrappers that
provide shared timing, dimensions, or `TransitionSeries` behavior. Use
`layout="none"` on a `Sequence` when it should not introduce a layout element.

For captioned footage and overlays spanning cuts, read
editable video timelines (`video-editing.md` in the `remotion-markup` skill).

## Give substantial groups their own timelines

Create a connected composition when a scene or reusable element benefits from
being edited on its own. Export it with `Interactive.create()` and register the
same reference with `Composition`.

- Use `layout: 'absolute-fill'` for a scene. Return a fragment and put its
  background and alignment styles on the instance; the managed root applies them.
- Use `layout: 'none'` for a bounded element. Forward `style` to its plain root.
  The component already owns a timeline item, so the root does not need another
  `Interactive.Div` for the same controls.

Connection enables drill-down and shared implementation. It does not guarantee
fewer rows in the parent: Studio can display connected children inside a series.
Choose useful editing boundaries, then inspect the actual parent timeline.
Do not add wrapper components or hide editable content just to alter row counts.

## Complete example

The title is one editable element. Its scene has a connected timeline, while
independently timed scenes and music segments each share a named track.

```tsx title="Title.tsx"
import type React from 'react';
import {Interactive} from 'remotion';

const TitleInner = ({
  children,
  style,
}: {
  readonly children: React.ReactNode;
  readonly style: React.CSSProperties;
}) => <h1 style={{margin: 0, ...style}}>{children}</h1>;

export const Title = Interactive.create({
  Component: TitleInner,
  layout: 'none',
  schema: {
    ...Interactive.textSchema,
    ...Interactive.childrenSchema,
  },
});
```

```tsx title="Chapter.tsx"
import {Interactive} from 'remotion';
import {Title} from './Title';

const ChapterInner = ({title}: {readonly title: string}) => (
  <>
    <Title
      name="Chapter title"
      style={{fontFamily: 'Arial, sans-serif', fontSize: 96, color: 'white'}}
    >
      {title}
    </Title>
  </>
);

export const Chapter = Interactive.create({
  Component: ChapterInner,
  layout: 'absolute-fill',
  schema: {
    ...Interactive.backgroundSchema,
    title: {type: 'string', default: '', description: 'Title'},
  },
});
```

```tsx title="MyVideo.tsx"
import {Audio} from '@remotion/media';
import {staticFile, Track, useVideoConfig} from 'remotion';
import {Chapter} from './Chapter';

export const MyVideo = () => {
  const {fps} = useVideoConfig();
  return (
    <>
      <Track name="Chapters">
        <Chapter
          name="Opening"
          durationInFrames={3 * fps}
          title="Introduction"
          style={{
            backgroundColor: '#111111',
            justifyContent: 'center',
            alignItems: 'center',
          }}
        />
        <Chapter
          name="Feature"
          from={3 * fps}
          durationInFrames={4 * fps}
          title="New features"
          style={{
            backgroundColor: '#243b53',
            justifyContent: 'center',
            alignItems: 'center',
          }}
        />
      </Track>
      <Track name="Music">
        <Audio
          name="Opening music"
          src={staticFile('music.mp3')}
          durationInFrames={2 * fps}
        />
        <Audio
          name="Closing music"
          src={staticFile('music.mp3')}
          from={4 * fps}
          trimBefore={10 * fps}
          durationInFrames={3 * fps}
        />
      </Track>
    </>
  );
};
```

```tsx title="Root.tsx"
import {Composition, Folder} from 'remotion';
import {Chapter} from './Chapter';
import {MyVideo} from './MyVideo';
import {Title} from './Title';

export const RemotionRoot = () => (
  <>
    <Composition
      id="MyVideo"
      component={MyVideo}
      width={1920}
      height={1080}
      fps={30}
      durationInFrames={210}
    />
    <Folder name="Scenes">
      <Composition
        id="Chapter"
        component={Chapter}
        width={1920}
        height={1080}
        fps={30}
        durationInFrames={90}
        defaultProps={{
          title: 'Introduction',
          style: {
            backgroundColor: '#111111',
            justifyContent: 'center',
            alignItems: 'center',
          },
        }}
      />
    </Folder>
    <Folder name="Elements">
      <Composition
        id="Title"
        component={Title}
        width={1920}
        height={1080}
        fps={30}
        durationInFrames={90}
        defaultProps={{
          children: 'Introduction',
          style: {
            fontFamily: 'Arial, sans-serif',
            fontSize: 96,
            color: 'white',
          },
        }}
      />
    </Folder>
  </>
);
```

Keep metadata and defaults inline on each registration. See
connected compositions (`connected-compositions.md` in the `remotion-markup` skill) for
extracting existing groups and checking both the parent and standalone views.

> 本节摘自 Remotion 官方 Agent Skills（remotion-dev/skills，Apache-2.0 / MIT）。

### inline-effects.md

## Effects should be inline too

The effects array should not be computed.
The same rules for setting keyframes as `interpolate()` apply too here: All values should also be hardcoded: Input range, output range, easing, extrapolation, `output` property.

```tsx title="Effects"
// 👍 Parameters are inline and the array shape is stable
<CanvasImage
  src={src}
  width={1280}
  height={720}
  effects={[
    radialProgressiveBlur({
      center: [0.5, 0.5],
      width: 1.2,
      height: 0.8,
      start: 0.2,
      disabled: true,
      rotation: interpolate(frame, [0, 120], [0, 180]),
    }),
  ]}
/>

const center = [0.5, 0.5] as const;
const rotation = frame * 1.5;

<CanvasImage
  src={src}
  width={1280}
  height={720}
  // ❌ Conditional effect is not animateable
  effects={enabled ? [
    radialProgressiveBlur({
      // ❌ Not inline
      center,
      rotation,
    }),
  ] : []}
/>
```

Render separate elements if one version should have effects and another should not.
