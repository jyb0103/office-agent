---
name: remotion-timing
title: Remotion 时序与编排
description: 帧与秒的换算、spring 与 interpolate 的参数含义、多个元素依次入场的编排写法。全是可直接抄的数值。
triggers: [时序, 编排, 关键帧, 缓动, 出场, 入场, 先后顺序]
category: 视频制作
icon: video
enabled: true
badge: 开源
source: remotion-dev/remotion
license: Remotion License
stars: 78316
---

# 时序只有两个函数：`spring` 和 `interpolate`

`spring` 做「由快到慢地进入某个状态」，`interpolate` 做「从 A 线性变到 B」。
本机不装 `zod` 之外的东西，也不需要——下面所有数值都是实测好用的。

## 帧与秒

```
帧数 = 秒 × fps
秒数 = 帧数 ÷ fps
```

30fps 下：`0.5 秒 = 15 帧`，`1 秒 = 30 帧`，`4 秒 = 120 帧`，`20 秒 = 600 帧`。

**先写秒数再乘 fps**，不要直接猜帧数。`durationInFrames={30 * 20}` 这种写法本机能算，
`list_compositions` 也认得出来。

## `spring`：入场动效

```tsx
const enter = spring({
  frame: frame - delay,   // 负数表示还没开始，不会动也不会报错
  fps,
  config: { damping: 200 },
  durationInFrames: 24,   // 24 帧走完，30fps 下 0.8 秒
});
```

| 参数 | 作用 | 常用值 |
| --- | --- | --- |
| `frame` | 当前帧减延迟 | `frame - delay` |
| `fps` | 从 `useVideoConfig()` 取 | 30 |
| `config.damping` | 阻尼。越大越不弹 | 200 = 完全无回弹；12 = 明显弹一下 |
| `durationInFrames` | 多少帧走完 | 入场 20–30，强调 12–16 |

`damping: 200` 适合正式内容（标题、卡片、图表）；`damping: 12` 适合活泼的
（气泡、图标、数字跳出来）。

`spring` 返回 0→1 的值，**直接用**：

```tsx
style={{
  opacity: enter,                              // 淡入
  transform: `translateY(${(1 - enter) * 40}px)`,  // 从下方 40px 升上来
}}
```

## `interpolate`：区间变化

```tsx
const width = interpolate(frame, [10, 40], [0, 220], {
  extrapolateLeft: 'clamp',
  extrapolateRight: 'clamp',
});
```

- 输入区间 `[10, 40]` 是帧，输出区间 `[0, 220]` 是像素/透明度/角度。
- **`clamp` 两个都要写**。不写的话，动画跑完会继续外推，画面出现负宽度或反向位移。
- 支持三四个关键帧：`interpolate(frame, [0, 20, 80, 100], [0, 1, 1, 0])` = 淡入、保持、淡出。

## 五个高频编排

### 依次入场（stagger）

```tsx
{items.map((item, i) => {
  const delay = 12 + i * 10;     // 每项差 10 帧
  const enter = spring({ frame: frame - delay, fps, config: { damping: 200 }, durationInFrames: 24 });
  return (
    <div key={i} style={{ opacity: enter, transform: `translateY(${(1 - enter) * 30}px)` }}>
      {item.title}
    </div>
  );
})}
```

间隔 8–12 帧最稳。小于 6 帧看不出先后，大于 15 帧会等太久。

### 数字滚动

```tsx
const shown = Math.round(
  interpolate(frame, [20, 60], [0, 12800], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  }),
);
```

要加千分位就 `shown.toLocaleString('zh-CN')`。

**数字一定要写 `fontFamily`**，不写会掉成衬线体（Times 那种老式 1 和 2）：

```tsx
<div style={{
  fontFamily: '"HarmonyOS Sans SC", "Microsoft YaHei", system-ui, sans-serif',
  fontSize: 88,
  fontWeight: 900,
  fontVariantNumeric: 'tabular-nums',   // 数字等宽，滚动时不抖
  color: '#38BDF8',
}}>
  {shown.toLocaleString('zh-CN')}
</div>
```

`fontVariantNumeric: 'tabular-nums'` 让每个数字占同样宽度，滚动时不会左右跳。


### 进度条

```tsx
const pct = interpolate(frame, [15, 75], [0, 100], {
  extrapolateLeft: 'clamp',
  extrapolateRight: 'clamp',
});
<div style={{ width: '100%', height: 12, background: 'rgba(255,255,255,0.1)' }}>
  <div style={{ width: `${pct}%`, height: '100%', background: '#38BDF8' }} />
</div>
```

### 脉冲强调

```tsx
const pulse = 1 + 0.05 * Math.sin((frame / fps) * Math.PI * 4);
<div style={{ transform: `scale(${pulse})` }}>重点</div>
```

`Math.PI * 4` = 每秒 2 个周期。要慢一点就 `* 2`。

### 打字机

```tsx
const full = '这句话一个字一个字出现';
const count = Math.floor(
  interpolate(frame, [10, 70], [0, full.length], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  }),
);
<div>{full.slice(0, count)}</div>
```

中文用 `slice` 没问题（每个汉字是一个 code unit）；有 emoji 就要 `Array.from(full).slice(0, count).join('')`。

## 编排的整体节奏

一段 4 秒（120 帧）的镜头这样排：

| 帧 | 发生什么 |
| --- | --- |
| 0–20 | 背景/底板先出现 |
| 12–36 | 主标题入场（spring） |
| 30–50 | 强调线/装饰展开（interpolate） |
| 40–70 | 正文或卡片依次入场 |
| 70–100 | 保持（让观众读） |
| 100–120 | 整体淡出或转场 |

**至少留 30 帧静止**。全程都在动的画面，观众看不清内容，显得廉价。

## 不要做的事

- 不要用 CSS `transition` / `animation` / `@keyframes`：Remotion 逐帧截图，CSS 动画和截图时机不同步，
  出来是随机帧。所有动效都必须由 `frame` 算出来。
- 不要用 `requestAnimationFrame`、`setTimeout`、`Date.now()`：渲染时时间是被「按帧推进」的，
  真实时钟只会带来不确定性。
- 不要忘记 `clamp`，这是画面「闪一下又回去」的根源。
- 不要给 `spring` 的 `frame` 传绝对值（`frame` 而不是 `frame - delay`）——那样所有元素同时动。
