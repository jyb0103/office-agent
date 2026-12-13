---
name: remotion-video-editing
title: Remotion 视频剪辑
description: 把多个视频或音频片段剪成一条时间线：裁剪、拼接、每段独立可控。
triggers: [视频剪辑, 剪片段, 多场景, 拼接视频, 分镜]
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

把已有的视频或音频片段剪成一条时间线：
每段独立裁剪、拼接、保留哪一段。细则见下方参考。

要点：每个要被单独编辑的片段，都要给它一个独立的 JSX 节点（不要塞循环里
共用一个节点），否则改不了其中一段。

---

# 参考细则

> 本节摘自 Remotion 官方 Agent Skills（remotion-dev/skills，Apache-2.0 / MIT）。

### video-editing.md

# Editable video timelines

Structure the timeline around the things the user edits together: a captioned
shot, a set of cutaways, or an independently timed music segment. Write every
independently editable clip as its own JSX node with inline names and props.
Use the timeline structure guide (`timeline-structure.md` in the `remotion-interactivity` skill)
for choosing tracks, timing groups, and connected compositions.

## Choose the cut behavior

Use a named `Track` for non-overlapping clips with independent start times. Keep
`from`, `trimBefore`, `durationInFrames`, and `playbackRate` on each clip. Moving
or resizing one clip then leaves the other start times unchanged.

Use `TransitionSeries` when consecutive clips should remain adjacent. Put
`durationInFrames` on each `TransitionSeries.Sequence`; the series calculates
start times and repositions later clips after a duration change. It also handles
overlapping transitions. Preserve these specialized boundaries when refactoring.

Get `fps` from `useVideoConfig()` for seconds-to-frames expressions, and keep
them on the JSX node, such as `trimBefore={4 * fps}`. Literal frame counts are
appropriate when the edit is already specified in frames.

## Keep synchronized layers on one clock

Put a source's video and full inline transcript in a component created with
`Interactive.create()`. Keep source-synchronized overlays in that component too.
Apply `trimBefore`, `durationInFrames`, and `playbackRate` to the shared timing
boundary once. For an independently placed group, also set its `from`.

Moving, trimming, retiming, or deleting the group in Studio affects all its layers.
For consecutive shots, reuse the source component inside the existing
`TransitionSeries.Sequence`:

```tsx
import {Video} from '@remotion/media';
import {TransitionSeries} from '@remotion/transitions';
import {Interactive, staticFile, useVideoConfig} from 'remotion';
import {BasicCaptions} from './basic-captions.element';

const InterviewSourceInner = () => {
  return (
    <>
      <Video name="Interview footage" src={staticFile('interview.mp4')} />
      <BasicCaptions
        name="Interview captions"
        width={900}
        style={{position: 'absolute', bottom: 80, translate: '510px 0px'}}
        captions={[
          {
            text: 'Hello',
            startMs: 4500,
            endMs: 4900,
            timestampMs: 4700,
            confidence: null,
          },
          {
            text: ' world',
            startMs: 4900,
            endMs: 5400,
            timestampMs: 5150,
            confidence: null,
          },
          {
            text: 'Next',
            startMs: 10500,
            endMs: 11000,
            timestampMs: 10750,
            confidence: null,
          },
        ]}
      />
    </>
  );
};

export const InterviewSource = Interactive.create({
  Component: InterviewSourceInner,
  layout: 'absolute-fill',
});

export const Interview = () => {
  const {fps} = useVideoConfig();
  return (
    <TransitionSeries name="Interview shots">
      <TransitionSeries.Sequence
        name="Opening"
        trimBefore={4 * fps}
        durationInFrames={3 * fps}
      >
        <InterviewSource />
      </TransitionSeries.Sequence>
      <TransitionSeries.Sequence
        name="Next shot"
        trimBefore={10 * fps}
        durationInFrames={2 * fps}
      >
        <InterviewSource />
      </TransitionSeries.Sequence>
    </TransitionSeries>
  );
};
```

Both cuts use one inline transcript, with timestamps relative to the original
media file. Splitting a clip reuses the source component instead of duplicating
its transcript, and the captions remain editable in Studio. See
displaying captions (`display-captions.md` in the `remotion-captions` skill)
for the caption component and setup.

## Place overlays at the scope they span

Keep a source-synchronized HUD inside its shot. Put a sticker that continues
across several cuts in the enclosing scene, so the end of the first cut does
not unmount it. Use that scene's frame coordinates for its timing.

Within a shot or scene, put successive cutaways on a named `Cutaways` track.
Keep simultaneous visuals on separate tracks. If cutaways cover a speaking
video, retain the underlying speech or deliberately separate its audio; removing
an obscured video can also remove the voice.

Group a sticker or other visual with its accompanying sound when they should
move or be deleted together. Keep their local offsets inside the group. Give
both the visual and sound their intended durations so the group neither cuts
off a sound tail nor extends the visual to cover that tail.

## Put music segments on a shared track

Music clips with gaps or adjacent boundaries can share one named track. They
remain separately editable, including their source trims and volume envelopes:

See the complete timeline example (`timeline-structure.md` in the `remotion-interactivity` skill)
for a music track alongside scene tracks.

Check natural audio durations as well as explicit bounds before putting sounds
on a track. An item may end exactly where the next begins, but overlapping tails
need separate tracks. Do not shorten sounds just to make them fit.

## Preserve the edit when restructuring

Keep source trims, cut lengths, playback rates, caption arrays, volume envelopes,
and stacking order unchanged unless the user requested an edit. Moving content
under a new timing boundary can change the frame returned by `useCurrentFrame()`;
preserve the source clock or adjust local offsets deliberately.

Rendered frames CAN show cuts and overlay boundaries across the full composition
and connected views. Audio timing CAN be checked through clip durations, trims,
and volume envelopes.

> 本节摘自 Remotion 官方 Agent Skills（remotion-dev/skills，Apache-2.0 / MIT）。

### multi-scene-video.md

# Multi-scene videos

Give each substantial scene its own component and connect it when it benefits
from an independent editing timeline. Keep each instance's name, timing, and
props inline in the parent.

Choose the parent structure from the editing behavior:

- For independent scene start times, use a named `Track` with explicit `from`
  and `durationInFrames` on each scene. Its items must not overlap.
- For scenes that should remain adjacent as their durations change, use
  `TransitionSeries`. Keep each scene inside its own
  `TransitionSeries.Sequence`, with duration and source trim on that boundary.
  Add transitions when needed and account for their overlaps in the total
  composition duration.

Follow editable timeline structure (`timeline-structure.md` in the `remotion-interactivity` skill)
for a complete scene, parent, and registration example. See
[transitions](transitions.md) for transition timing and presentations, and
[connected compositions](connected-compositions.md) for extraction and
verification in the full video.
