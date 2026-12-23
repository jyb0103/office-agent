/**
 * motion-kit/primitives.tsx — 通用基础视觉原语
 *
 * 包含入场、场景淡入淡出、面板、标题组、渐变字、逐字标题、标签组、图标徽章、
 * 数字指标卡、点阵与要点列表等；所有文案/数值/颜色都由 props 传入。
 */
import React from 'react';
import { AbsoluteFill, useCurrentFrame } from 'remotion';
import { Icon, IconName } from './icons';
import { clamp01, easeOutCubic, easeOutExpo, ramp } from './motion';
import { MotionTheme, resolveTheme, withAlpha } from './theme';

export type RevealProps = {
  children?: React.ReactNode;
  delay?: number;
  duration?: number;
  rise?: number;
  scaleFrom?: number;
  style?: React.CSSProperties;
};

/** 文字/卡片入场：只做一次淡入 + 轻微上浮，位移默认 18px（上限 24px）。 */
export const Reveal: React.FC<RevealProps> = ({
  children,
  delay = 0,
  duration = 14,
  rise = 18,
  scaleFrom = 1,
  style,
}) => {
  const frame = useCurrentFrame();
  const p = ramp(frame, delay, Math.max(1, duration), easeOutCubic);
  const y = (1 - p) * Math.max(-24, Math.min(24, rise));
  const scale = scaleFrom + (1 - scaleFrom) * p;
  return (
    <div
      style={{
        opacity: p,
        transform: `translateY(${y.toFixed(2)}px) scale(${scale.toFixed(4)})`,
        ...style,
      }}
    >
      {children}
    </div>
  );
};

export type SceneFadeProps = {
  children?: React.ReactNode;
  durationInFrames: number;
  fadeIn?: number;
  fadeOut?: number;
  style?: React.CSSProperties;
};

/** 场景级淡入淡出：放进各自 <Sequence> 里，用相邻 Sequence 叠出交叉淡化。 */
export const SceneFade: React.FC<SceneFadeProps> = ({
  children,
  durationInFrames,
  fadeIn = 10,
  fadeOut = 10,
  style,
}) => {
  const frame = useCurrentFrame();
  const dur = Math.max(1, durationInFrames);
  const fi = Math.max(1, Math.min(fadeIn, Math.floor(dur / 2)));
  const fo = Math.max(1, Math.min(fadeOut, Math.floor(dur / 2)));
  const inP = clamp01(frame / fi);
  const outP = clamp01((dur - frame) / fo);
  return (
    <AbsoluteFill style={{ opacity: Math.min(inP, outP), ...style }}>
      {children}
    </AbsoluteFill>
  );
};

export type PanelProps = {
  theme: MotionTheme;
  children?: React.ReactNode;
  active?: boolean;
  padding?: number | string;
  radius?: number;
  accent?: string;
  style?: React.CSSProperties;
};

/** 玻璃面板：只做容器；高度、对齐由外层 flex/grid 控制，动态高亮看 active/accent。 */
export const Panel: React.FC<PanelProps> = ({
  theme,
  children,
  active = false,
  padding = '32px 34px',
  radius = 28,
  accent,
  style,
}) => {
  const T = resolveTheme(theme);
  const hot = accent || T.accent;
  const baseSurface = T.surface2 || T.bg2;
  return (
    <div
      style={{
        position: 'relative',
        padding,
        borderRadius: radius,
        border: `1px solid ${active ? withAlpha(hot, 0.62) : withAlpha(T.ink, 0.14)}`,
        background: active
          ? `linear-gradient(145deg, ${withAlpha(hot, 0.16)}, ${withAlpha(T.surface || baseSurface, 0.55)} 60%, ${withAlpha(T.ink, 0.04)})`
          : `linear-gradient(145deg, ${withAlpha(T.surface || baseSurface, 0.78)}, ${withAlpha(T.ink, 0.025)})`,
        boxShadow: active
          ? `0 0 0 1px ${withAlpha(hot, 0.22)}, 0 24px 80px ${withAlpha(hot, 0.14)}, inset 0 1px 0 ${withAlpha(T.ink, 0.08)}`
          : `0 18px 50px rgba(0, 0, 0, 0.20), inset 0 1px 0 ${withAlpha(T.ink, 0.05)}`,
        fontFamily: T.font,
        color: T.ink,
        boxSizing: 'border-box',
        overflow: 'hidden',
        ...style,
      }}
    >
      {children}
    </div>
  );
};

export type EyebrowProps = {
  theme: MotionTheme;
  children: React.ReactNode;
  delay?: number;
  accent?: string;
  style?: React.CSSProperties;
};

export const Eyebrow: React.FC<EyebrowProps> = ({ theme, children, delay = 0, accent, style }) => {
  const T = resolveTheme(theme);
  const color = accent || T.accent;
  return (
    <Reveal
      delay={delay}
      rise={12}
      duration={12}
      style={{ display: 'flex', alignItems: 'center', gap: 12, ...style }}
    >
      <span style={{ width: 28, height: 2, background: color, display: 'inline-block', boxShadow: `0 0 10px ${withAlpha(color, 0.7)}` }} />
      <span style={{ fontSize: 22, fontWeight: 700, letterSpacing: 3, color }}>{children}</span>
    </Reveal>
  );
};

export type GradTextProps = {
  theme: MotionTheme;
  children: React.ReactNode;
  colors?: string[];
  style?: React.CSSProperties;
};

/** 渐变字：颜色顺序取 colors 或 theme.palette，不绑定具体配色。 */
export const GradText: React.FC<GradTextProps> = ({ theme, children, colors, style }) => {
  const T = resolveTheme(theme);
  const list = colors && colors.length ? colors : [T.accent, T.accent2, ...T.palette.slice(2, 4)];
  return (
    <span
      style={{
        display: 'inline-block',
        backgroundImage: `linear-gradient(100deg, ${list.join(', ')})`,
        WebkitBackgroundClip: 'text',
        backgroundClip: 'text',
        color: 'transparent',
        paddingRight: '0.06em',
        ...style,
      }}
    >
      {children}
    </span>
  );
};

export type SplitTextProps = {
  text: string;
  delay?: number;
  stagger?: number;
  duration?: number;
  by?: 'char' | 'word';
  rise?: number;
  style?: React.CSSProperties;
  unitStyle?: React.CSSProperties;
};

/** 逐字/逐词位移淡入：只做一次 easeOutExpo 上浮（≤24px），用于大标题的字幕级节奏。 */
export const SplitText: React.FC<SplitTextProps> = ({
  text,
  delay = 0,
  stagger = 1.1,
  duration = 10,
  by = 'char',
  rise = 22,
  style,
  unitStyle,
}) => {
  const frame = useCurrentFrame();
  const clampedRise = Math.max(0, Math.min(24, rise));
  const units = by === 'word' ? text.split(/(\s+)/).filter((u) => u.length > 0) : Array.from(text);
  return (
    <span style={{ display: 'inline-block', whiteSpace: 'pre', ...style }}>
      {units.map((unit, idx) => {
        const p = ramp(frame, delay + idx * stagger, Math.max(1, duration), easeOutExpo);
        const blank = /^\s+$/.test(unit);
        return (
          <span
            key={idx}
            style={{
              display: 'inline-block',
              opacity: blank ? 1 : p,
              transform: blank ? undefined : `translateY(${((1 - p) * clampedRise).toFixed(2)}px)`,
              ...unitStyle,
            }}
          >
            {blank ? '\u00A0' : unit}
          </span>
        );
      })}
    </span>
  );
};

export type HeadlineProps = {
  theme: MotionTheme;
  kicker?: string;
  title: string | string[];
  subtitle?: string | string[];
  delay?: number;
  titleSize?: number;
  subtitleSize?: number;
  align?: 'left' | 'center';
  accent?: string;
  style?: React.CSSProperties;
  titleStyle?: React.CSSProperties;
};

/** 标题组：多行显式数组传进来，避免自动换行拆词；支持 kicker/副标题逐层入场。 */
export const Headline: React.FC<HeadlineProps> = ({
  theme,
  kicker,
  title,
  subtitle,
  delay = 0,
  titleSize = 82,
  subtitleSize = 32,
  align = 'left',
  accent,
  style,
  titleStyle,
}) => {
  const T = resolveTheme(theme);
  const titleLines = Array.isArray(title) ? title : [title];
  const subLines = subtitle === undefined ? [] : Array.isArray(subtitle) ? subtitle : [subtitle];
  return (
    <div style={{ textAlign: align, fontFamily: T.font, color: T.ink, ...style }}>
      {kicker ? (
        <Eyebrow
          theme={T}
          delay={delay}
          accent={accent}
          style={{ justifyContent: align === 'center' ? 'center' : 'flex-start', marginBottom: 18 }}
        >
          {kicker}
        </Eyebrow>
      ) : null}
      <Reveal delay={delay + 4} rise={20} duration={16}>
        {titleLines.map((line, idx) => (
          <div
            key={idx}
            style={{
              fontSize: titleSize,
              lineHeight: 1.16,
              fontWeight: 800,
              letterSpacing: -0.5,
              color: T.ink,
              ...titleStyle,
            }}
          >
            {line}
          </div>
        ))}
      </Reveal>
      {subLines.length ? (
        <Reveal delay={delay + 10} rise={16} duration={14} style={{ marginTop: 22 }}>
          {subLines.map((line, idx) => (
            <div
              key={idx}
              style={{
                fontSize: subtitleSize,
                lineHeight: 1.55,
                color: T.muted,
                fontWeight: 400,
              }}
            >
              {line}
            </div>
          ))}
        </Reveal>
      ) : null}
    </div>
  );
};

export type ChipProps = {
  theme: MotionTheme;
  children: React.ReactNode;
  active?: boolean;
  accent?: string;
  icon?: React.ReactNode;
  style?: React.CSSProperties;
};

export const Chip: React.FC<ChipProps> = ({ theme, children, active = false, accent, icon, style }) => {
  const T = resolveTheme(theme);
  const hot = accent || T.accent;
  return (
    <div
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: 8,
        padding: '10px 20px',
        borderRadius: 999,
        border: `1px solid ${active ? hot : withAlpha(T.ink, 0.18)}`,
        background: active ? withAlpha(hot, 0.16) : withAlpha(T.ink, 0.04),
        color: active ? T.ink : T.muted,
        fontSize: 23,
        fontWeight: active ? 700 : 500,
        fontFamily: T.font,
        whiteSpace: 'nowrap',
        ...style,
      }}
    >
      {icon}
      {children}
    </div>
  );
};

export type ChipGroupItem = string | { label: string; active?: boolean; accent?: string; icon?: IconName };

export type ChipGroupProps = {
  theme: MotionTheme;
  items: ChipGroupItem[];
  delay?: number;
  stagger?: number;
  justify?: 'flex-start' | 'center' | 'space-between';
  style?: React.CSSProperties;
};

/** 标签组：按数组顺序依次淡入，支持字符串或对象配置。 */
export const ChipGroup: React.FC<ChipGroupProps> = ({
  theme,
  items,
  delay = 0,
  stagger = 6,
  justify = 'flex-start',
  style,
}) => {
  const T = resolveTheme(theme);
  return (
    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 16, justifyContent: justify, ...style }}>
      {items.map((item, idx) => {
        const cfg = typeof item === 'string' ? { label: item } : item;
        return (
          <Reveal key={idx} delay={delay + idx * stagger} rise={12} duration={12}>
            <Chip
              theme={T}
              active={cfg.active}
              accent={cfg.accent}
              icon={cfg.icon ? <Icon name={cfg.icon} size={22} color={cfg.accent || T.accent} /> : undefined}
            >
              {cfg.label}
            </Chip>
          </Reveal>
        );
      })}
    </div>
  );
};

export type IconBadgeProps = {
  theme: MotionTheme;
  name?: IconName;
  icon?: React.ReactNode;
  size?: number;
  radius?: number;
  color?: string;
  variant?: 'soft' | 'solid';
  style?: React.CSSProperties;
};

/** 图标徽章：柔光玻璃底或实色渐变底，图标与底色都取 props/theme。 */
export const IconBadge: React.FC<IconBadgeProps> = ({
  theme,
  name = 'spark',
  icon,
  size = 58,
  radius,
  color,
  variant = 'soft',
  style,
}) => {
  const T = resolveTheme(theme);
  const hot = color || T.accent;
  const r = radius ?? Math.round(size * 0.28);
  const content = icon || <Icon name={name} size={Math.round(size * 0.5)} color={variant === 'solid' ? T.bg : hot} />;
  return (
    <div
      style={{
        width: size,
        height: size,
        borderRadius: r,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        background:
          variant === 'solid'
            ? `linear-gradient(140deg, ${hot}, ${T.accent2})`
            : `linear-gradient(145deg, ${withAlpha(hot, 0.22)}, ${withAlpha(T.accent2, 0.08)})`,
        border: variant === 'solid' ? 'none' : `1px solid ${withAlpha(hot, 0.34)}`,
        boxShadow: `0 10px 28px ${withAlpha(hot, 0.22)}`,
        flexShrink: 0,
        ...style,
      }}
    >
      {content}
    </div>
  );
};

export type MetricProps = {
  theme: MotionTheme;
  value: number | string;
  label: string;
  hint?: string;
  prefix?: string;
  suffix?: string;
  delay?: number;
  duration?: number;
  decimals?: number;
  align?: 'left' | 'center';
  accent?: string;
  valueSize?: number;
  labelSize?: number;
  /** 是否自带 Reveal 入场；外层已做入场时传 false，避免位移/透明度叠加。 */
  reveal?: boolean;
  style?: React.CSSProperties;
};

const formatMetric = (value: number, decimals: number): string => {
  const fixed = value.toFixed(decimals);
  const [intPart, frac] = fixed.split('.');
  const grouped = intPart.replace(/\B(?=(\d{3})+(?!\d))/g, ',');
  return frac ? `${grouped}.${frac}` : grouped;
};

/** 数据卡：数字从 0 滚动到目标值，ease-out 收尾；value 传字符串时原样展示。 */
export const Metric: React.FC<MetricProps> = ({
  theme,
  value,
  label,
  hint,
  prefix = '',
  suffix = '',
  delay = 0,
  duration = 28,
  decimals = 0,
  align = 'left',
  accent,
  valueSize = 68,
  labelSize = 26,
  reveal = true,
  style,
}) => {
  const frame = useCurrentFrame();
  const T = resolveTheme(theme);
  const p = ramp(frame, delay, Math.max(1, duration), easeOutCubic);
  const eased = 1 - Math.pow(1 - clamp01(p), 3);
  const shown =
    typeof value === 'number'
      ? `${prefix}${formatMetric(value * eased, decimals)}${suffix}`
      : `${prefix}${value}${suffix}`;
  const body = (
    <>
      <div
        style={{
          fontSize: valueSize,
          lineHeight: 1.08,
          fontWeight: 800,
          color: accent || T.accent,
          fontFamily: T.fontNum,
          fontVariantNumeric: 'tabular-nums',
          letterSpacing: -1,
        }}
      >
        {shown}
      </div>
      <div style={{ marginTop: 12, fontSize: labelSize, fontWeight: 700, color: T.ink }}>{label}</div>
      {hint ? <div style={{ marginTop: 8, fontSize: 20, lineHeight: 1.5, color: T.muted }}>{hint}</div> : null}
    </>
  );
  if (!reveal) {
    return <div style={{ textAlign: align, fontFamily: T.font, ...style }}>{body}</div>;
  }
  return (
    <Reveal delay={delay} rise={18} duration={14} style={{ textAlign: align, fontFamily: T.font, ...style }}>
      {body}
    </Reveal>
  );
};

export type DotMatrixProps = {
  theme: MotionTheme;
  cols?: number;
  rows?: number;
  progress?: number;
  delay?: number;
  duration?: number;
  dot?: number;
  gap?: number;
  accent?: string;
  shape?: 'dot' | 'square';
  style?: React.CSSProperties;
};

/** 点阵图：按 progress（0–1）逐渐点亮，适合数据规模、覆盖率等抽象量。 */
export const DotMatrix: React.FC<DotMatrixProps> = ({
  theme,
  cols = 32,
  rows = 10,
  progress = 0.86,
  delay = 0,
  duration = 34,
  dot = 6,
  gap = 9,
  accent,
  shape = 'dot',
  style,
}) => {
  const frame = useCurrentFrame();
  const T = resolveTheme(theme);
  const p = ramp(frame, delay, Math.max(1, duration), easeOutCubic);
  const eased = 1 - Math.pow(1 - p, 2);
  const total = Math.max(1, cols * rows);
  const active = Math.floor(total * Math.max(0, Math.min(1, progress)) * eased);
  const hot = accent || T.accent;
  return (
    <div
      style={{
        display: 'grid',
        gridTemplateColumns: `repeat(${cols}, ${dot}px)`,
        gap,
        ...style,
      }}
    >
      {Array.from({ length: total }, (_, i) => {
        const isActive = i < active;
        return (
          <div
            key={i}
            style={{
              width: dot,
              height: dot,
              borderRadius: shape === 'square' ? 1 : '50%',
              background: isActive ? hot : withAlpha(T.ink, 0.16),
              boxShadow: isActive ? `0 0 8px ${withAlpha(hot, 0.55)}` : 'none',
            }}
          />
        );
      })}
    </div>
  );
};

export type BulletListProps = {
  theme: MotionTheme;
  items: string[];
  delay?: number;
  stagger?: number;
  /** 为每条单独指定出场帧（本地帧，优先级高于 delay+stagger） */
  delays?: number[];
  accent?: string;
  icon?: IconName;
  /** 行首序号样式：勾选图标 / 两位数字序号 / 无图标 */
  marker?: 'icon' | 'number' | 'none';
  /** 行间分隔线：长赛项/清单更清晰 */
  divider?: boolean;
  rowGap?: number;
  fontSize?: number;
  style?: React.CSSProperties;
};

/** 要点列表：逐条淡入；支持勾选/序号/无图标与按旁白逐条排期。 */
export const BulletList: React.FC<BulletListProps> = ({
  theme,
  items,
  delay = 0,
  stagger = 5,
  delays,
  accent,
  icon = 'check',
  marker = 'icon',
  divider = false,
  rowGap = 12,
  fontSize = 24,
  style,
}) => {
  const T = resolveTheme(theme);
  const hot = accent || T.accent;
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: rowGap, fontFamily: T.font, ...style }}>
      {items.map((item, idx) => {
        const at = delays && delays.length > idx ? delays[idx] : delay + idx * stagger;
        return (
          <Reveal key={idx} delay={at} rise={10} duration={12}>
            <div
              style={{
                display: 'flex',
                alignItems: 'flex-start',
                gap: marker === 'number' ? 14 : 10,
                color: marker === 'number' ? T.ink : T.muted,
                fontSize,
                lineHeight: 1.5,
                paddingBottom: divider && idx < items.length - 1 ? Math.max(8, rowGap * 0.65) : 0,
                borderBottom: divider && idx < items.length - 1 ? `1px solid ${withAlpha(T.line, 0.55)}` : 'none',
              }}
            >
              {marker === 'icon' ? (
                <Icon name={icon} size={Math.round(fontSize * 0.95)} color={hot} strokeWidth={2.4} style={{ marginTop: 4, flexShrink: 0 }} />
              ) : null}
              {marker === 'number' ? (
                <span
                  style={{
                    fontFamily: T.fontNum,
                    fontSize: Math.max(15, Math.round(fontSize * 0.72)),
                    fontWeight: 800,
                    color: hot,
                    opacity: 0.86,
                    minWidth: Math.max(24, Math.round(fontSize * 0.92)),
                    paddingTop: Math.max(2, Math.round(fontSize * 0.13)),
                    letterSpacing: 0.5,
                    flexShrink: 0,
                  }}
                >
                  {String(idx + 1).padStart(2, '0')}
                </span>
              ) : null}
              <span style={{ fontWeight: marker === 'number' ? 600 : 400 }}>{item}</span>
            </div>
          </Reveal>
        );
      })}
    </div>
  );
};

export type QuoteProps = {
  theme: MotionTheme;
  children: React.ReactNode;
  attribution?: string;
  delay?: number;
  accent?: string;
  style?: React.CSSProperties;
};

/** 引语条：左侧强调线 + 主句 + 可选署名，逐层淡入。 */
export const Quote: React.FC<QuoteProps> = ({ theme, children, attribution, delay = 0, accent, style }) => {
  const T = resolveTheme(theme);
  const hot = accent || T.accent;
  return (
    <Reveal delay={delay} rise={14} duration={14} style={{ display: 'flex', alignItems: 'stretch', gap: 18, ...style }}>
      <div style={{ width: 3, borderRadius: 2, background: `linear-gradient(180deg, ${hot}, ${T.accent2})`, boxShadow: `0 0 14px ${withAlpha(hot, 0.55)}` }} />
      <div style={{ fontFamily: T.font }}>
        <div style={{ fontSize: 30, lineHeight: 1.5, fontWeight: 600, color: T.ink }}>{children}</div>
        {attribution ? <div style={{ marginTop: 8, fontSize: 21, color: T.muted }}>{attribution}</div> : null}
      </div>
    </Reveal>
  );
};

export type ChapterHeaderProps = {
  theme: MotionTheme;
  /** 章节小标，如 “02 / 赛事体系” */
  chapter?: string;
  /** 标题前半句（普通字色） */
  title: React.ReactNode;
  /** 标题后半句（渐变强调，可省略） */
  highlight?: React.ReactNode;
  /** 右侧对齐的补充说明（1–2 行；数组时每项占一行） */
  right?: React.ReactNode | React.ReactNode[];
  delay?: number;
  titleSize?: number;
  rightWidth?: number;
  style?: React.CSSProperties;
};

/** 章节标题组：小标 + 大标题(可渐变强调) + 右侧说明，三件套按序入场。 */
export const ChapterHeader: React.FC<ChapterHeaderProps> = ({
  theme,
  chapter,
  title,
  highlight,
  right,
  delay = 0,
  titleSize = 62,
  rightWidth = 430,
  style,
}) => {
  const T = resolveTheme(theme);
  return (
    <div style={{ position: 'relative', zIndex: 2, width: '100%', ...style }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 24 }}>
        {chapter ? (
          <Reveal delay={delay} rise={10} duration={12}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
              <span style={{ width: 34, height: 2, borderRadius: 2, background: T.accent }} />
              <span style={{ fontFamily: T.fontNum, fontSize: 20, fontWeight: 700, letterSpacing: 4.5, color: withAlpha(T.accent, 0.86) }}>
                {chapter}
              </span>
            </div>
          </Reveal>
        ) : (
          <span />
        )}
        {right ? (
          <Reveal delay={delay + 6} rise={10} duration={12} style={{ maxWidth: rightWidth, textAlign: 'right' }}>
            <div style={{ fontSize: 19, lineHeight: 1.55, color: T.muted }}>
              {Array.isArray(right)
                ? right.map((line, i) => (
                    <div key={i}>{line}</div>
                  ))
                : right}
            </div>
          </Reveal>
        ) : null}
      </div>
      <Reveal delay={delay + 3} rise={18} duration={14}>
        <div
          style={{
            marginTop: 14,
            display: 'flex',
            alignItems: 'baseline',
            flexWrap: 'wrap',
            gap: '0 4px',
            fontSize: titleSize,
            fontWeight: 900,
            lineHeight: 1.12,
            letterSpacing: -1,
            color: T.ink,
            fontFamily: T.font,
          }}
        >
          <span>{title}</span>
          {highlight ? (
            <GradText theme={T} colors={[T.ink, T.accent, T.accent2, T.palette[2] || T.accent2]}>
              {highlight}
            </GradText>
          ) : null}
        </div>
      </Reveal>
    </div>
  );
};