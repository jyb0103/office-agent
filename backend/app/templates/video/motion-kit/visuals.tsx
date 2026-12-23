/**
 * motion-kit/visuals.tsx — 可复用的数据驱动场景构图组件
 *
 * 这里不是固定片型模板：每个组件的内容、数量、配色、出现节奏都由 props/数组决定，
 * Agent 可以自由组合成开场、数据、赛道/方案、流程、收获、片尾等不同场景。
 */
import React from 'react';
import { useCurrentFrame, useVideoConfig } from 'remotion';
import { OrbitRings } from './backdrop';
import { Icon, IconName } from './icons';
import { clamp01, easeOutCubic, easeOutExpo, ramp } from './motion';
import {
  BulletList,
  Chip,
  ChipGroup,
  Eyebrow,
  GradText,
  IconBadge,
  Metric,
  Panel,
  Reveal,
} from './primitives';
import { MotionTheme, resolveTheme, toneColor, withAlpha } from './theme';

/* ------------------------------------------------------------------------- */
/* CodeWindow：代码窗/终端行逐行打字登场                                      */
/* ------------------------------------------------------------------------- */

export type CodeTone = 'text' | 'muted' | 'keyword' | 'accent' | 'accent2' | 'warn' | 'good' | 'danger';

export type CodeSegment = {
  text: string;
  tone?: CodeTone | string;
};

export type CodeWindowProps = {
  theme: MotionTheme;
  lines: Array<string | CodeSegment[]>;
  title?: string;
  file?: string;
  delay?: number;
  lineDelay?: number;
  typeFrames?: number;
  width?: number | string;
  windowControls?: boolean;
  cursor?: boolean;
  glow?: boolean;
  showLineNumbers?: boolean;
  textSize?: number;
  /** 3D 透视倾斜：rotateY / rotateX 角度（deg），0 为平面 */
  tiltY?: number;
  tiltX?: number;
  perspective?: number;
  /** 标题栏右侧强调标签，如 “future.ts” / “LIVE” */
  headerRight?: string;
  /** 底部状态栏左/右文案，传入即渲染状态栏 */
  footerLeft?: string;
  footerRight?: string;
  statusDot?: boolean;
  style?: React.CSSProperties;
};

/** 代码窗：每一行按字符依次显示，支持分段着色、行号、闪烁光标、3D 倾斜与状态栏。 */
export const CodeWindow: React.FC<CodeWindowProps> = ({
  theme,
  lines,
  title,
  file,
  delay = 0,
  lineDelay = 6,
  typeFrames = 9,
  width = 860,
  windowControls = true,
  cursor = true,
  glow = true,
  showLineNumbers = false,
  textSize = 24,
  tiltY = 0,
  tiltX = 0,
  perspective = 1500,
  headerRight,
  footerLeft,
  footerRight,
  statusDot = true,
  style,
}) => {
  const frame = useCurrentFrame();
  const T = resolveTheme(theme);
  const normalized: CodeSegment[][] = lines.map((line) =>
    typeof line === 'string' ? [{ text: line, tone: 'text' }] : line,
  );
  const lastIdx = normalized.length - 1;
  const hasFooter = Boolean(footerLeft || footerRight);
  const tiltStyle: React.CSSProperties =
    tiltY || tiltX
      ? {
          transform: `perspective(${perspective}px) rotateY(${tiltY}deg) rotateX(${tiltX}deg)`,
          transformOrigin: '34% 50%',
        }
      : {};
  const statusLive = Math.floor(frame / 14) % 2 === 0;
  return (
    <Reveal delay={delay} rise={22} duration={14} style={{ width, ...style }}>
      <div
        style={{
          ...tiltStyle,
          borderRadius: 24,
          border: `1px solid ${withAlpha(T.accent, glow ? 0.34 : 0.18)}`,
          background: `linear-gradient(158deg, ${withAlpha(T.surface, 0.94)} 0%, ${withAlpha(T.surface2, 0.96)} 100%)`,
          boxShadow: glow
            ? `0 30px 90px rgba(0, 0, 0, 0.42), 0 0 70px ${withAlpha(T.accent, 0.14)}, inset 0 1px 0 ${withAlpha(T.ink, 0.08)}`
            : '0 22px 60px rgba(0, 0, 0, 0.30)',
          overflow: 'hidden',
          fontFamily: T.fontMono,
        }}
      >
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 12,
            padding: '16px 22px',
            borderBottom: `1px solid ${withAlpha(T.ink, 0.10)}`,
            background: withAlpha(T.ink, 0.035),
            fontFamily: T.font,
          }}
        >
          {windowControls ? (
            <div style={{ display: 'flex', gap: 8 }}>
              {[T.palette[4] || '#FF7FBF', T.warn, T.good].map((color, idx) => (
                <div key={idx} style={{ width: 12, height: 12, borderRadius: '50%', background: withAlpha(color, 0.85) }} />
              ))}
            </div>
          ) : null}
          {file ? <span style={{ fontSize: 19, color: T.muted, letterSpacing: 0.6 }}>{file}</span> : null}
          {title ? <span style={{ fontSize: 18, color: T.muted, marginLeft: file ? 10 : 0 }}>{title}</span> : null}
          {headerRight ? (
            <span
              style={{
                marginLeft: 'auto',
                fontSize: 17,
                fontWeight: 700,
                letterSpacing: 1.2,
                padding: '4px 12px',
                borderRadius: 8,
                color: T.accent,
                background: withAlpha(T.accent, 0.12),
                border: `1px solid ${withAlpha(T.accent, 0.25)}`,
              }}
            >
              {headerRight}
            </span>
          ) : null}
        </div>
        <div style={{ padding: '26px 28px', display: 'flex', flexDirection: 'column', gap: 10 }}>
          {normalized.map((segments, lineIdx) => {
            const start = delay + 8 + lineIdx * lineDelay;
            const p = easeOutCubic(ramp(frame, start, Math.max(1, typeFrames)));
            if (p <= 0) {
              return <div key={lineIdx} style={{ minHeight: textSize * 1.5 }} />;
            }
            const totalChars = segments.reduce((sum, seg) => sum + seg.text.length, 0);
            let remaining = Math.floor(totalChars * p);
            const visible: CodeSegment[] = [];
            for (const seg of segments) {
              if (remaining <= 0) break;
              const take = Math.min(seg.text.length, remaining);
              visible.push({ text: seg.text.slice(0, take), tone: seg.tone });
              remaining -= take;
            }
            const typing = p < 1;
            const showCursor = cursor && (typing || lineIdx === lastIdx);
            const blinkOn = typing || Math.floor(frame / 8) % 2 === 0;
            return (
              <div
                key={lineIdx}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 14,
                  minHeight: Math.round(textSize * 1.5),
                  whiteSpace: 'pre',
                  fontSize: textSize,
                  lineHeight: 1.5,
                }}
              >
                {showLineNumbers ? (
                  <span style={{ width: textSize * 1.8, textAlign: 'right', color: withAlpha(T.muted, 0.55), fontSize: textSize * 0.78, flexShrink: 0 }}>
                    {String(lineIdx + 1).padStart(2, '0')}
                  </span>
                ) : null}
                <span style={{ color: T.ink }}>
                  {visible.map((seg, segIdx) => (
                    <span key={segIdx} style={{ color: toneColor(T, seg.tone) }}>
                      {seg.text}
                    </span>
                  ))}
                  {showCursor ? (
                    <span
                      style={{
                        display: 'inline-block',
                        width: Math.max(8, Math.round(textSize * 0.5)),
                        height: Math.round(textSize * 1.12),
                        marginLeft: 4,
                        verticalAlign: 'middle',
                        borderRadius: 2,
                        background: T.accent,
                        boxShadow: `0 0 12px ${withAlpha(T.accent, 0.7)}`,
                        opacity: blinkOn ? 0.95 : 0.22,
                      }}
                    />
                  ) : null}
                </span>
              </div>
            );
          })}
        </div>
        {hasFooter ? (
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: 16,
              padding: '12px 22px',
              borderTop: `1px solid ${withAlpha(T.ink, 0.09)}`,
              background: withAlpha(T.ink, 0.035),
              fontFamily: T.font,
              fontSize: 18,
              color: T.muted,
            }}
          >
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 9 }}>
              {statusDot ? (
                <span
                  style={{
                    width: 8,
                    height: 8,
                    borderRadius: '50%',
                    background: T.good,
                    boxShadow: `0 0 10px ${T.good}`,
                    opacity: statusLive ? 0.95 : 0.35,
                  }}
                />
              ) : null}
              {footerLeft}
            </span>
            {footerRight ? <span style={{ fontFamily: T.fontMono, fontSize: 17, color: withAlpha(T.accent, 0.9) }}>{footerRight}</span> : null}
          </div>
        ) : null}
      </div>
    </Reveal>
  );
};

/* ------------------------------------------------------------------------- */
/* FloatingTags：围绕主视觉漂浮的标签胶囊                                      */
/* ------------------------------------------------------------------------- */

export type FloatingTag = {
  label: string;
  /** 绝对定位（相对父容器，px） */
  x: number;
  y: number;
  accent?: string;
  delay?: number;
  icon?: IconName;
  /** 漂浮周期（秒），默认 3.6；0 关闭漂浮 */
  period?: number;
};

export type FloatingTagsProps = {
  theme: MotionTheme;
  items: FloatingTag[];
  style?: React.CSSProperties;
};

/** 漂浮标签层：父容器需 `position: relative`，标签做一次性淡入 + 极慢上下浮动。 */
export const FloatingTags: React.FC<FloatingTagsProps> = ({ theme, items, style }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const T = resolveTheme(theme);
  return (
    <div aria-hidden style={{ position: 'absolute', inset: 0, pointerEvents: 'none', ...style }}>
      {items.map((item, idx) => {
        const delay = item.delay ?? 26 + idx * 8;
        const p = ramp(frame, delay, 16, easeOutExpo);
        const period = item.period ?? 3.6;
        const bob = period > 0 ? Math.sin((frame / fps) * ((Math.PI * 2) / period) + idx * 1.3) * 7 : 0;
        const hot = item.accent || T.palette[idx % T.palette.length] || T.accent;
        return (
          <div
            key={idx}
            style={{
              position: 'absolute',
              left: item.x,
              top: item.y,
              opacity: p,
              // 只做位移不做 scale：实测软件光栅下「非整数 scale + 999 圆角胶囊 + 圆角内阴影」
              // 会触发 Chromium 光栅化卡死（单帧静帧超过 120 秒超时），位移+淡入观感已足够。
              transform: `translateY(${(bob + (1 - p) * 14).toFixed(2)}px)`,
            }}
          >
            <div
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 9,
                padding: '10px 20px',
                borderRadius: 999,
                background: `linear-gradient(150deg, ${withAlpha(T.surface, 0.94)}, ${withAlpha(T.surface2, 0.96)})`,
                border: `1px solid ${withAlpha(hot, 0.46)}`,
                boxShadow: `0 16px 40px rgba(0,0,0,0.32), 0 0 26px ${withAlpha(hot, 0.15)}`,
                fontFamily: T.fontNum,
                fontSize: 23,
                fontWeight: 700,
                letterSpacing: 1.4,
                color: T.ink,
                whiteSpace: 'nowrap',
              }}
            >
              {item.icon ? <Icon name={item.icon} size={20} color={hot} strokeWidth={2.3} /> : <span style={{ width: 8, height: 8, borderRadius: '50%', background: hot, boxShadow: `0 0 10px ${hot}` }} />}
              {item.label}
            </div>
          </div>
        );
      })}
    </div>
  );
};

/* ------------------------------------------------------------------------- */
/* ShowcaseColumns：多列卡片 + 按时间轴依次高亮当前项                          */
/* ------------------------------------------------------------------------- */

export type ShowcaseItem = {
  eyebrow?: string;
  title: string;
  /** 兼容 Agent 常写的同义字段：title 为空时回退 name */
  name?: string;
  subtitle?: string;
  bullets?: string[];
  /** 兼容单段描述/别名字段：bullets 缺失时回退 points / items / desc */
  desc?: string;
  points?: string[];
  items?: string[];
  /** 每条要点的出场帧（与 activeSchedule 同一时间基准）；不传则按列入场后依次出现 */
  bulletSchedule?: number[];
  tag?: string;
  icon?: IconName;
  accent?: string;
};

export type ShowcaseColumnsProps = {
  theme: MotionTheme;
  items: ShowcaseItem[];
  /** 每一项成为当前焦点的起始帧（本地帧）；不传则按 activeIndex 或全部常态显示 */
  activeSchedule?: number[];
  activeIndex?: number;
  /** 全部内容讲完后的统一收束帧：所有列同时回到全亮（类似“三条赛道全亮”） */
  allActiveAt?: number;
  delay?: number;
  stagger?: number;
  cardMinHeight?: number;
  /** 要点行用两位数字序号 + 分隔线，适合赛项/清单型长列表 */
  numbered?: boolean;
  /** 卡片右下角显示巨型描边序号水印 */
  watermark?: boolean;
  bulletSize?: number;
  header?: React.ReactNode;
  footer?: React.ReactNode;
  style?: React.CSSProperties;
};

/** 多列展示：每列独立配色与图标，activeSchedule 到点时该列抬升高亮、其余自动退后；支持逐条排期与最终全亮。 */
export const ShowcaseColumns: React.FC<ShowcaseColumnsProps> = ({
  theme,
  items,
  activeSchedule,
  activeIndex,
  allActiveAt,
  delay = 0,
  stagger = 6,
  cardMinHeight = 560,
  numbered = false,
  watermark = false,
  bulletSize = 22,
  header,
  footer,
  style,
}) => {
  const frame = useCurrentFrame();
  const T = resolveTheme(theme);
  const last = items.length - 1;
  const scheduled = Array.isArray(activeSchedule) && activeSchedule.length === items.length;
  const allP = typeof allActiveAt === 'number' ? ramp(frame, allActiveAt, 16, easeOutCubic) : 0;
  const focusStarted = scheduled && (frame >= activeSchedule![0] || allP > 0);
  const hasFocus = typeof activeIndex === 'number' || focusStarted;

  const highlight = (idx: number): number => {
    if (typeof activeIndex === 'number') return idx === activeIndex ? 1 : 0;
    if (!scheduled) return 0;
    const start = activeSchedule![idx];
    const next = idx < last ? activeSchedule![idx + 1] : Infinity;
    const up = ramp(frame, start, 14, easeOutCubic);
    const down = Number.isFinite(next) ? ramp(frame, next, 14, easeOutCubic) : 0;
    return up * (1 - down);
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 26, ...style }}>
      {header ? <div>{header}</div> : null}
      <div style={{ display: 'flex', alignItems: 'stretch', gap: 28 }}>
        {items.map((item, idx) => {
          const hot = item.accent || T.palette[idx % T.palette.length] || T.accent;
          const cardTitle = item.title || item.name || '';
          const cardBullets = item.bullets && item.bullets.length
            ? item.bullets
            : item.points && item.points.length
              ? item.points
              : item.items && item.items.length
                ? item.items
                : item.desc ? [item.desc] : [];
          const raw = highlight(idx);
          const h = Math.max(raw, allP);
          const opacity = hasFocus ? 0.56 + 0.44 * h : 1;
          const lift = -12 * h;
          const scale = 1 + 0.022 * h;
          const bulletDelay = delay + idx * stagger + 10;
          return (
            <Reveal key={idx} delay={delay + idx * stagger} rise={22} duration={14} style={{ flex: 1, minWidth: 0 }}>
              <div
                style={{
                  position: 'relative',
                  opacity,
                  transform: `translateY(${lift.toFixed(2)}px) scale(${scale.toFixed(4)})`,
                  transformOrigin: 'center bottom',
                  minHeight: cardMinHeight,
                  borderRadius: 30,
                  padding: '34px 30px',
                  border: `1px solid ${withAlpha(hot, 0.14 + 0.56 * h)}`,
                  background: `linear-gradient(158deg, ${withAlpha(hot, 0.055 + 0.13 * h)} 0%, ${withAlpha(T.surface, 0.90)} 58%, ${withAlpha(T.surface2, 0.94)} 100%)`,
                  boxShadow: `0 26px 80px ${withAlpha(hot, 0.05 + 0.16 * h)}, inset 0 1px 0 ${withAlpha(T.ink, 0.07)}`,
                  boxSizing: 'border-box',
                  display: 'flex',
                  flexDirection: 'column',
                  fontFamily: T.font,
                  overflow: 'hidden',
                }}
              >
                {watermark ? (
                  <div
                    aria-hidden
                    style={{
                      position: 'absolute',
                      right: 16,
                      bottom: -22,
                      fontFamily: T.fontNum,
                      fontSize: 138,
                      lineHeight: 1,
                      fontWeight: 900,
                      letterSpacing: -4,
                      color: 'transparent',
                      WebkitTextStroke: `1.6px ${withAlpha(hot, 0.14 + 0.18 * h)}`,
                      pointerEvents: 'none',
                      userSelect: 'none',
                    }}
                  >
                    {String(idx + 1).padStart(2, '0')}
                  </div>
                ) : null}
                <div style={{ position: 'relative', zIndex: 1, display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 14 }}>
                  <IconBadge theme={T} name={item.icon || 'spark'} size={62} color={hot} />
                  {item.eyebrow ? (
                    <span style={{ fontFamily: T.fontNum, fontSize: 24, fontWeight: 700, letterSpacing: 2, color: withAlpha(hot, 0.92) }}>
                      {item.eyebrow}
                    </span>
                  ) : null}
                </div>
                <div style={{ position: 'relative', zIndex: 1, marginTop: 24, fontSize: 41, lineHeight: 1.25, fontWeight: 800, color: T.ink }}>{cardTitle}</div>
                {item.subtitle ? (
                  <div style={{ position: 'relative', zIndex: 1, marginTop: 10, fontSize: 22, lineHeight: 1.5, color: withAlpha(hot, 0.9), fontWeight: 600 }}>
                    {item.subtitle}
                  </div>
                ) : null}
                <div style={{ position: 'relative', zIndex: 1, height: 1, margin: '22px 0 20px', background: withAlpha(T.ink, 0.10) }} />
                {cardBullets.length ? (
                  <BulletList
                    theme={T}
                    items={cardBullets}
                    delay={bulletDelay}
                    delays={item.bulletSchedule}
                    stagger={4}
                    marker={numbered ? 'number' : 'icon'}
                    divider={numbered}
                    rowGap={numbered ? 10 : 12}
                    accent={hot}
                    fontSize={bulletSize}
                    style={{ position: 'relative', zIndex: 1, flex: 1 }}
                  />
                ) : (
                  <div style={{ flex: 1 }} />
                )}
                {item.tag ? (
                  <div style={{ position: 'relative', zIndex: 1, marginTop: 22 }}>
                    <Chip theme={T} active={h > 0.5} accent={hot} style={{ fontSize: 20 }}>
                      {item.tag}
                    </Chip>
                  </div>
                ) : null}
              </div>
            </Reveal>
          );
        })}
      </div>
      {footer ? <div>{footer}</div> : null}
    </div>
  );
};

/* ------------------------------------------------------------------------- */
/* StepFlow：横向/纵向阶梯流程，节点按节奏推进                                  */
/* ------------------------------------------------------------------------- */

export type StepItem = {
  label?: string;
  title: string;
  subtitle?: string;
  lines?: string[];
  /** 兼容 Agent 常写的同义字段：lines 缺失时回退 desc / text；label 缺失时回退 step */
  desc?: string;
  text?: string;
  step?: string;
  icon?: IconName;
  accent?: string;
};

export type StepFlowProps = {
  theme: MotionTheme;
  items: StepItem[];
  delay?: number;
  stagger?: number;
  direction?: 'row' | 'column';
  stair?: number;
  connector?: boolean;
  cardMinHeight?: number;
  titleSize?: number;
  /** 卡片顶部彩条与右下角巨型序号水印（默认开启，更接近 R115 阶段卡质感） */
  indexWatermark?: boolean;
  topBar?: boolean;
  style?: React.CSSProperties;
};

/** 阶梯流程：卡片逐个抬升/推进，连接箭头逐段点亮；适合阶段、步骤、学习路径。 */
export const StepFlow: React.FC<StepFlowProps> = ({
  theme,
  items,
  delay = 0,
  stagger = 12,
  direction = 'row',
  stair = 54,
  connector = true,
  cardMinHeight = 300,
  titleSize = 40,
  indexWatermark = true,
  topBar = true,
  style,
}) => {
  const frame = useCurrentFrame();
  const T = resolveTheme(theme);
  const isRow = direction === 'row';
  const last = items.length - 1;

  const highlight = (idx: number): number => {
    const start = delay + idx * stagger;
    const next = idx < last ? delay + (idx + 1) * stagger : Infinity;
    const up = ramp(frame, start, 14, easeOutCubic);
    const down = Number.isFinite(next) ? ramp(frame, next, 14, easeOutCubic) : 0;
    return up * (1 - down);
  };

  return (
    <div
      style={{
        display: 'flex',
        flexDirection: isRow ? 'row' : 'column',
        alignItems: isRow ? 'flex-end' : 'stretch',
        gap: isRow ? 12 : 16,
        ...style,
      }}
    >
      {items.map((item, idx) => {
        const hot = item.accent || T.palette[idx % T.palette.length] || T.accent;
        const h = highlight(idx);
        const offset = isRow ? -idx * stair : idx * stair * 0.35;
        const badge = item.label ?? item.step;
        const stepLines = item.lines && item.lines.length
          ? item.lines
          : [item.desc || item.text].filter(Boolean) as string[];
        return (
          <React.Fragment key={idx}>
            <Reveal
              delay={delay + idx * stagger}
              rise={22}
              duration={14}
              style={{ flex: isRow ? 1 : undefined, minWidth: 0 }}
            >
              <div
                style={{
                  position: 'relative',
                  overflow: 'hidden',
                  transform: isRow ? `translateY(${offset.toFixed(2)}px)` : `translateX(${offset.toFixed(2)}px)`,
                  minHeight: cardMinHeight,
                  boxSizing: 'border-box',
                  borderRadius: 28,
                  padding: '30px 30px',
                  border: `1px solid ${withAlpha(hot, 0.16 + 0.56 * h)}`,
                  background: `linear-gradient(155deg, ${withAlpha(hot, 0.05 + 0.12 * h)} 0%, ${withAlpha(T.surface, 0.90)} 60%, ${withAlpha(T.surface2, 0.94)} 100%)`,
                  boxShadow: `0 24px 70px rgba(0, 0, 0, 0.26), 0 0 50px ${withAlpha(hot, 0.12 * h)}, inset 0 1px 0 ${withAlpha(T.ink, 0.07)}`,
                  fontFamily: T.font,
                  display: 'flex',
                  flexDirection: 'column',
                }}
              >
                {topBar ? (
                  <div
                    aria-hidden
                    style={{
                      position: 'absolute',
                      left: 0,
                      right: 0,
                      top: 0,
                      height: 3,
                      background: `linear-gradient(90deg, ${hot}, ${withAlpha(hot, 0.12)})`,
                      opacity: 0.55 + 0.45 * h,
                    }}
                  />
                ) : null}
                {indexWatermark ? (
                  <div
                    aria-hidden
                    style={{
                      position: 'absolute',
                      right: 18,
                      bottom: -18,
                      fontFamily: T.fontNum,
                      fontSize: 112,
                      lineHeight: 1,
                      fontWeight: 900,
                      letterSpacing: -3,
                      color: 'transparent',
                      WebkitTextStroke: `1.4px ${withAlpha(hot, 0.13 + 0.18 * h)}`,
                      pointerEvents: 'none',
                      userSelect: 'none',
                    }}
                  >
                    {String(idx + 1).padStart(2, '0')}
                  </div>
                ) : null}
                <div style={{ position: 'relative', zIndex: 1, display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                  {badge && badge !== item.title ? (
                    <span
                      style={{
                        display: 'inline-flex',
                        alignItems: 'center',
                        gap: 8,
                        padding: '7px 16px',
                        borderRadius: 999,
                        fontSize: 20,
                        fontWeight: 700,
                        letterSpacing: 1.6,
                        color: hot,
                        border: `1px solid ${withAlpha(hot, 0.42)}`,
                        background: withAlpha(hot, 0.12),
                      }}
                    >
                      {badge}
                    </span>
                  ) : <span />}
                  <IconBadge theme={T} name={item.icon || 'arrowRight'} size={52} color={hot} />
                </div>
                <div style={{ position: 'relative', zIndex: 1, marginTop: 20, fontSize: titleSize, lineHeight: 1.2, fontWeight: 800, color: T.ink }}>
                  {item.title}
                </div>
                {item.subtitle ? (
                  <div style={{ position: 'relative', zIndex: 1, marginTop: 8, fontSize: 23, color: withAlpha(hot, 0.92), fontWeight: 600 }}>
                    {item.subtitle}
                  </div>
                ) : null}
                {stepLines.length ? (
                  <div style={{ position: 'relative', zIndex: 1, marginTop: 18, display: 'flex', flexDirection: 'column', gap: 8 }}>
                    {stepLines.map((line, j) => (
                      <div key={j} style={{ fontSize: 21, lineHeight: 1.55, color: T.muted }}>
                        {line}
                      </div>
                    ))}
                  </div>
                ) : null}
              </div>
            </Reveal>
            {connector && idx < last ? (
              <Reveal
                delay={delay + idx * stagger + Math.max(4, Math.floor(stagger * 0.45))}
                rise={0}
                duration={10}
                style={{
                  flexShrink: 0,
                  width: isRow ? 42 : undefined,
                  height: isRow ? 42 : 30,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  transform: isRow ? `translateY(${(-idx * stair - stair * 0.45).toFixed(2)}px)` : undefined,
                }}
              >
                <Icon
                  name="arrowRight"
                  size={32}
                  color={withAlpha(hot, 0.85)}
                  strokeWidth={2.6}
                  style={{ transform: isRow ? undefined : 'rotate(90deg)' }}
                />
              </Reveal>
            ) : null}
          </React.Fragment>
        );
      })}
    </div>
  );
};

/* ------------------------------------------------------------------------- */
/* FeatureGrid：网格卡片（2–6 张）+ 可选引语/脚注                               */
/* ------------------------------------------------------------------------- */

export type FeatureItem = {
  tag?: string;
  title: string;
  lines?: string[];
  /** 兼容 Agent 常写的同义字段：lines 缺失时回退 desc / text */
  desc?: string;
  text?: string;
  icon?: IconName;
  accent?: string;
};

export type FeatureGridProps = {
  theme: MotionTheme;
  items: FeatureItem[];
  columns?: number;
  delay?: number;
  stagger?: number;
  gap?: number;
  cardMinHeight?: number;
  /** 卡片右下角巨型描边序号 + 顶部强调条（默认开启） */
  indexWatermark?: boolean;
  quote?: React.ReactNode;
  footnote?: string;
  style?: React.CSSProperties;
};

/** 网格卡片：列数按内容数量自动取值或由 columns 指定，卡片高度自适应，支持引语收束。 */
export const FeatureGrid: React.FC<FeatureGridProps> = ({
  theme,
  items,
  columns,
  delay = 0,
  stagger = 7,
  gap = 24,
  cardMinHeight = 360,
  indexWatermark = true,
  quote,
  footnote,
  style,
}) => {
  const frame = useCurrentFrame();
  const T = resolveTheme(theme);
  const cols = Math.max(1, Math.min(6, columns || Math.min(4, items.length || 1)));
  const totalQuoteDelay = delay + items.length * stagger + 8;
  const quoteP = ramp(frame, totalQuoteDelay, 16, easeOutCubic);
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 26, ...style }}>
      <div style={{ display: 'grid', gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))`, gap }}>
        {items.map((item, idx) => {
          const hot = item.accent || T.palette[idx % T.palette.length] || T.accent;
          const featureLines = item.lines && item.lines.length
            ? item.lines
            : [item.desc || item.text].filter(Boolean) as string[];
          return (
            <Reveal key={idx} delay={delay + idx * stagger} rise={22} duration={14}>
              <div
                style={{
                  position: 'relative',
                  overflow: 'hidden',
                  minHeight: cardMinHeight,
                  height: '100%',
                  boxSizing: 'border-box',
                  borderRadius: 28,
                  padding: '30px 28px',
                  border: `1px solid ${withAlpha(hot, 0.24)}`,
                  background: `linear-gradient(155deg, ${withAlpha(hot, 0.09)} 0%, ${withAlpha(T.surface, 0.90)} 58%, ${withAlpha(T.surface2, 0.94)} 100%)`,
                  boxShadow: `0 22px 64px rgba(0, 0, 0, 0.24), 0 0 42px ${withAlpha(hot, 0.07)}, inset 0 1px 0 ${withAlpha(T.ink, 0.06)}`,
                  fontFamily: T.font,
                  display: 'flex',
                  flexDirection: 'column',
                }}
              >
                <div
                  aria-hidden
                  style={{
                    position: 'absolute',
                    left: 0,
                    right: 0,
                    top: 0,
                    height: 3,
                    background: `linear-gradient(90deg, ${hot}, ${withAlpha(hot, 0.08)})`,
                    opacity: 0.82,
                  }}
                />
                {indexWatermark ? (
                  <div
                    aria-hidden
                    style={{
                      position: 'absolute',
                      right: 16,
                      bottom: -16,
                      fontFamily: T.fontNum,
                      fontSize: 112,
                      lineHeight: 1,
                      fontWeight: 900,
                      letterSpacing: -3,
                      color: 'transparent',
                      WebkitTextStroke: `1.4px ${withAlpha(hot, 0.2)}`,
                      pointerEvents: 'none',
                      userSelect: 'none',
                    }}
                  >
                    {String(idx + 1).padStart(2, '0')}
                  </div>
                ) : null}
                <div style={{ position: 'relative', zIndex: 1, display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                  <IconBadge theme={T} name={item.icon || 'spark'} size={58} color={hot} />
                </div>
                <div style={{ position: 'relative', zIndex: 1, marginTop: 26, fontSize: 38, lineHeight: 1.25, fontWeight: 800, color: T.ink }}>{item.title}</div>
                {featureLines.length ? (
                  <div style={{ position: 'relative', zIndex: 1, marginTop: 16, display: 'flex', flexDirection: 'column', gap: 8 }}>
                    {featureLines.map((line, j) => (
                      <div key={j} style={{ fontSize: 22, lineHeight: 1.55, color: T.muted }}>
                        {line}
                      </div>
                    ))}
                  </div>
                ) : null}
                {item.tag ? (
                  <div style={{ position: 'relative', zIndex: 1, marginTop: 'auto', paddingTop: 22 }}>
                    <span
                      style={{
                        display: 'inline-flex',
                        alignItems: 'center',
                        gap: 9,
                        padding: '8px 16px',
                        borderRadius: 999,
                        fontSize: 19,
                        fontWeight: 700,
                        letterSpacing: 1.2,
                        color: hot,
                        background: withAlpha(hot, 0.12),
                        border: `1px solid ${withAlpha(hot, 0.38)}`,
                      }}
                    >
                      <span style={{ width: 7, height: 7, borderRadius: '50%', background: hot, boxShadow: `0 0 9px ${hot}` }} />
                      {item.tag}
                    </span>
                  </div>
                ) : null}
              </div>
            </Reveal>
          );
        })}
      </div>
      {quote ? (
        <div style={{ opacity: quoteP, transform: `translateY(${((1 - quoteP) * 16).toFixed(2)}px)`, fontFamily: T.font }}>
          {typeof quote === 'string' ? (
            <div style={{ display: 'flex', alignItems: 'center', gap: 16, fontSize: 27, lineHeight: 1.5, color: T.ink }}>
              <span style={{ width: 3, height: 34, borderRadius: 2, background: T.accent, boxShadow: `0 0 12px ${withAlpha(T.accent, 0.6)}` }} />
              <span>{quote}</span>
            </div>
          ) : (
            quote
          )}
        </div>
      ) : null}
      {footnote ? (
        <div style={{ opacity: quoteP, fontSize: 20, color: T.muted, lineHeight: 1.45, fontFamily: T.font }}>{footnote}</div>
      ) : null}
    </div>
  );
};

/* ------------------------------------------------------------------------- */
/* StatBoard：一组数据卡                                                       */
/* ------------------------------------------------------------------------- */

export type StatItem = {
  value: number | string;
  label: string;
  hint?: string;
  prefix?: string;
  suffix?: string;
  decimals?: number;
  accent?: string;
};

export type StatBoardProps = {
  theme: MotionTheme;
  items: StatItem[];
  columns?: number;
  delay?: number;
  stagger?: number;
  card?: boolean;
  align?: 'left' | 'center';
  gap?: number;
  valueSize?: number;
  style?: React.CSSProperties;
};

/** 数据板：把多个 Metric 按网格排开，数字滚动与卡片入场错峰出现。 */
export const StatBoard: React.FC<StatBoardProps> = ({
  theme,
  items,
  columns,
  delay = 0,
  stagger = 8,
  card = true,
  align = 'left',
  gap = 22,
  valueSize = 62,
  style,
}) => {
  const T = resolveTheme(theme);
  const cols = Math.max(1, Math.min(6, columns || Math.min(4, items.length || 1)));
  return (
    <div style={{ display: 'grid', gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))`, gap, ...style }}>
      {items.map((item, idx) => {
        const hot = item.accent || T.palette[idx % T.palette.length] || T.accent;
        const start = delay + idx * stagger;
        const metric = (
          <Metric
            theme={T}
            value={item.value}
            label={item.label}
            hint={item.hint}
            prefix={item.prefix}
            suffix={item.suffix}
            decimals={item.decimals}
            align={align}
            accent={hot}
            valueSize={valueSize}
            delay={start}
            reveal={!card}
          />
        );
        return card ? (
          <Reveal key={idx} delay={start} rise={18} duration={14}>
            <Panel theme={T} padding="28px 28px" radius={26} accent={hot}>
              <div style={{ height: 3, width: 42, borderRadius: 2, background: hot, marginBottom: 18, boxShadow: `0 0 12px ${withAlpha(hot, 0.6)}` }} />
              {metric}
            </Panel>
          </Reveal>
        ) : (
          <div key={idx}>{metric}</div>
        );
      })}
    </div>
  );
};

/* ------------------------------------------------------------------------- */
/* RadialDots：同心环点阵（数据规模/覆盖率抽象图）                              */
/* ------------------------------------------------------------------------- */

export type RadialDotsProps = {
  theme: MotionTheme;
  rings?: number[];
  size?: number;
  fill?: number;
  delay?: number;
  duration?: number;
  rotateSpeed?: number;
  highlightEvery?: number;
  accent?: string;
  /** 居中叠加内容（如大数字 + 标签） */
  children?: React.ReactNode;
  style?: React.CSSProperties;
};

/** 同心环点阵：环数与每环点数由数组驱动，按帧逐个点亮并缓慢旋转；可叠加中心内容。 */
export const RadialDots: React.FC<RadialDotsProps> = ({
  theme,
  rings = [16, 26, 34, 44],
  size = 680,
  fill = 0.86,
  delay = 0,
  duration = 42,
  rotateSpeed = 12,
  highlightEvery = 6,
  accent,
  children,
  style,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const T = resolveTheme(theme);
  const p = easeOutCubic(ramp(frame, delay, Math.max(1, duration)));
  const center = size / 2;
  const maxR = size * 0.44;
  const minR = size * 0.17;
  const seconds = frame / Math.max(1, fps || 30);
  const rotation = seconds * rotateSpeed;
  const hot = accent || T.accent;
  const svg = (
    <svg
      width={size}
      height={size}
      viewBox={`0 0 ${size} ${size}`}
      style={{ display: 'block', overflow: 'visible' }}
    >
      {rings.map((count, ringIdx) => {
        const ratio = rings.length <= 1 ? 0.5 : ringIdx / (rings.length - 1);
        const radius = minR + (maxR - minR) * ratio;
        return (
          <circle
            key={`ring-${ringIdx}`}
            cx={center}
            cy={center}
            r={radius}
            fill="none"
            stroke={withAlpha(T.accent2, 0.12)}
            strokeWidth={1.2}
            strokeDasharray={ringIdx % 2 === 0 ? '3 9' : '1 7'}
          />
        );
      })}
      <g transform={`rotate(${rotation.toFixed(2)} ${center} ${center})`}>
        {rings.map((count, ringIdx) => {
          const ratio = rings.length <= 1 ? 0.5 : ringIdx / (rings.length - 1);
          const radius = minR + (maxR - minR) * ratio;
          const ringColor = T.palette[ringIdx % T.palette.length] || T.accent;
          return Array.from({ length: Math.max(0, count) }, (_, i) => {
            const angle = (i / Math.max(1, count)) * Math.PI * 2 + ringIdx * 0.47;
            const wobble = (((i * 37 + ringIdx * 13) % 15) - 7) * 0.85;
            const r = radius + wobble;
            const x = center + Math.cos(angle) * r;
            const y = center + Math.sin(angle) * r;
            const appear = clamp01((p * 1.3 - i / Math.max(1, count)) * 4.5);
            const fraction = i / Math.max(1, count);
            const lit = fraction <= clamp01(fill);
            const accentDot = i % Math.max(1, highlightEvery) === 0;
            const twinkle = 0.72 + 0.28 * Math.sin(frame * 0.08 + i * 0.8 + ringIdx);
            const dotSize = accentDot ? 4.8 : 2.4 + (i % 3) * 0.75;
            const color = accentDot ? (lit ? T.warn : withAlpha(T.warn, 0.35)) : ringColor;
            const opacity = appear * (lit ? (accentDot ? 0.95 : 0.55 * twinkle) : 0.16);
            return (
              <g key={`dot-${ringIdx}-${i}`} opacity={opacity.toFixed(3)}>
                {accentDot && lit ? <circle cx={x} cy={y} r={dotSize * 2.8} fill={color} opacity={0.16} /> : null}
                <circle cx={x} cy={y} r={dotSize} fill={color} />
              </g>
            );
          });
        })}
      </g>
      {rings.length ? (
        <circle cx={center} cy={center} r={size * 0.075} fill={withAlpha(hot, 0.10)} stroke={withAlpha(hot, 0.35)} strokeWidth={1.5} />
      ) : null}
    </svg>
  );
  if (!children) return React.cloneElement(svg, { style: { display: 'block', overflow: 'visible', ...style } });
  return (
    <div style={{ position: 'relative', width: size, height: size, ...style }}>
      {svg}
      <div
        style={{
          position: 'absolute',
          inset: 0,
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          justifyContent: 'center',
          textAlign: 'center',
          fontFamily: T.font,
          pointerEvents: 'none',
        }}
      >
        {children}
      </div>
    </div>
  );
};

/* ------------------------------------------------------------------------- */
/* EndCTA：片尾/收束主视觉（标题 + 行动号召 + 标签组）                          */
/* ------------------------------------------------------------------------- */

export type EndCTAProps = {
  theme: MotionTheme;
  kicker?: string;
  title: string | string[];
  highlight?: string;
  subtitle?: string | string[];
  cta?: string;
  ctaSub?: string;
  chips?: string[];
  notes?: string[];
  icon?: IconName;
  delay?: number;
  showRings?: boolean;
  titleSize?: number;
  style?: React.CSSProperties;
};

const renderTitleLine = (
  line: string,
  highlight: string | undefined,
  theme: MotionTheme,
): React.ReactNode => {
  if (!highlight || !line.includes(highlight)) return line;
  const parts = line.split(highlight);
  return (
    <>
      {parts.map((part, idx) => (
        <React.Fragment key={idx}>
          {part}
          {idx < parts.length - 1 ? <GradText theme={theme}>{highlight}</GradText> : null}
        </React.Fragment>
      ))}
    </>
  );
};

/** 片尾收束：渐变重点字、行动号召胶囊、标签与备注，全部由 props 驱动，不写死「完/谢谢」。 */
export const EndCTA: React.FC<EndCTAProps> = ({
  theme,
  kicker,
  title,
  highlight,
  subtitle,
  cta,
  ctaSub,
  chips,
  notes,
  icon = 'rocket',
  delay = 0,
  showRings = true,
  titleSize = 92,
  style,
}) => {
  const frame = useCurrentFrame();
  const T = resolveTheme(theme);
  const lines = Array.isArray(title) ? title : [title];
  const subs = subtitle === undefined ? [] : Array.isArray(subtitle) ? subtitle : [subtitle];
  const pulse = 1 + 0.018 * Math.sin(frame * 0.09);
  const shineX = ((frame * 0.012) % 1.6) - 0.3;
  return (
    <div
      style={{
        position: 'relative',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        textAlign: 'center',
        fontFamily: T.font,
        ...style,
      }}
    >
      {showRings ? (
        <OrbitRings theme={T} size={980} style={{ top: '42%', opacity: 0.72 }} />
      ) : null}
      <Reveal delay={delay} rise={16} duration={14} style={{ position: 'relative', zIndex: 2 }}>
        <IconBadge theme={T} name={icon} size={86} radius={26} color={T.accent} variant="solid" />
      </Reveal>
      {kicker ? (
        <div style={{ position: 'relative', zIndex: 2, marginTop: 24 }}>
          <Eyebrow theme={T} delay={delay + 3} style={{ justifyContent: 'center' }}>
            {kicker}
          </Eyebrow>
        </div>
      ) : null}
      <div style={{ position: 'relative', zIndex: 2, marginTop: kicker ? 18 : 26 }}>
        {lines.map((line, idx) => (
          <Reveal key={idx} delay={delay + 5 + idx * 3} rise={22} duration={16}>
            <div
              style={{
                fontSize: titleSize,
                lineHeight: 1.14,
                fontWeight: 900,
                letterSpacing: 0.4,
                color: T.ink,
                textShadow: `0 0 40px ${withAlpha(T.accent, 0.16)}`,
              }}
            >
              {renderTitleLine(line, highlight, T)}
            </div>
          </Reveal>
        ))}
      </div>
      {subs.length ? (
        <Reveal delay={delay + 14} rise={14} duration={14} style={{ position: 'relative', zIndex: 2, marginTop: 24 }}>
          {subs.map((line, idx) => (
            <div key={idx} style={{ fontSize: 34, lineHeight: 1.5, color: T.muted }}>
              {line}
            </div>
          ))}
        </Reveal>
      ) : null}
      {cta ? (
        <Reveal delay={delay + 20} rise={18} duration={14} style={{ position: 'relative', zIndex: 2, marginTop: 38 }}>
          <div
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 16,
              padding: '20px 38px',
              borderRadius: 999,
              background: `linear-gradient(100deg, ${T.accent}, ${T.accent2})`,
              color: T.bg,
              fontSize: 32,
              fontWeight: 900,
              letterSpacing: 0.6,
              boxShadow: `0 18px 55px ${withAlpha(T.accent, 0.34)}, inset 0 1px 0 ${withAlpha('#ffffff', 0.35)}`,
              transform: `scale(${pulse.toFixed(4)})`,
              overflow: 'hidden',
              position: 'relative',
            }}
          >
            <span
              style={{
                position: 'absolute',
                top: 0,
                bottom: 0,
                left: `${(shineX * 100).toFixed(1)}%`,
                width: 120,
                background: 'linear-gradient(100deg, transparent, rgba(255,255,255,0.42), transparent)',
                transform: 'skewX(-18deg)',
                pointerEvents: 'none',
              }}
            />
            <span style={{ position: 'relative' }}>{cta}</span>
            <Icon name="arrowRight" size={34} color={T.bg} strokeWidth={2.8} style={{ position: 'relative' }} />
          </div>
        </Reveal>
      ) : null}
      {ctaSub ? (
        <Reveal delay={delay + 25} rise={12} duration={12} style={{ position: 'relative', zIndex: 2, marginTop: 18 }}>
          <div style={{ fontSize: 25, color: T.muted, letterSpacing: 0.4 }}>{ctaSub}</div>
        </Reveal>
      ) : null}
      {chips && chips.length ? (
        <div style={{ position: 'relative', zIndex: 2, marginTop: 30 }}>
          <ChipGroup theme={T} items={chips} delay={delay + 28} stagger={6} justify="center" />
        </div>
      ) : null}
      {notes && notes.length ? (
        <Reveal delay={delay + 34} rise={10} duration={12} style={{ position: 'relative', zIndex: 2, marginTop: 26 }}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6, fontSize: 20, color: withAlpha(T.muted, 0.86), lineHeight: 1.45 }}>
            {notes.map((note, idx) => (
              <div key={idx}>{note}</div>
            ))}
          </div>
        </Reveal>
      ) : null}
    </div>
  );
};