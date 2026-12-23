/**
 * motion-kit/charts.tsx — 数据可视化图表组件（数据/坐标/配色全部 props 驱动）
 *
 * LineChart：多序列折线/曲线（可做教学曲线、增长趋势）
 * BarCompare：水平对比条（可做排名、占比、差距）
 */
import React from 'react';
import { useCurrentFrame } from 'remotion';
import { clamp01, easeOutCubic, ramp } from './motion';
import { MotionTheme, resolveTheme, withAlpha } from './theme';

export type ChartSeries = {
  label?: string;
  color?: string;
  values: number[];
};

export type LineChartProps = {
  theme: MotionTheme;
  series: ChartSeries[];
  width?: number;
  height?: number;
  yMin?: number;
  yMax?: number;
  xLabels?: string[];
  yTicks?: number;
  delay?: number;
  duration?: number;
  grid?: boolean;
  showDots?: boolean;
  showLegend?: boolean;
  showHead?: boolean;
  strokeWidth?: number;
  title?: string;
  style?: React.CSSProperties;
};

/** 多序列折线图：坐标范围自动推导或显式指定，路径按进度绘制并在末端带光点。 */
export const LineChart: React.FC<LineChartProps> = ({
  theme,
  series,
  width = 900,
  height = 500,
  yMin,
  yMax,
  xLabels,
  yTicks = 4,
  delay = 0,
  duration = 36,
  grid = true,
  showDots = true,
  showLegend = true,
  showHead = true,
  strokeWidth = 4,
  title,
  style,
}) => {
  const frame = useCurrentFrame();
  const T = resolveTheme(theme);
  const padLeft = 76;
  const padRight = 34;
  const padTop = 34;
  const padBottom = 56;
  const plotW = Math.max(10, width - padLeft - padRight);
  const plotH = Math.max(10, height - padTop - padBottom);
  const allValues = series.flatMap((s) => s.values.filter((v) => Number.isFinite(v)));
  const rawMin = yMin !== undefined ? yMin : Math.min(...(allValues.length ? allValues : [0]));
  const rawMax = yMax !== undefined ? yMax : Math.max(...(allValues.length ? allValues : [1]));
  const span = rawMax - rawMin || 1;
  const lo = yMin !== undefined ? yMin : rawMin - span * 0.08;
  const hi = yMax !== undefined ? yMax : rawMax + span * 0.08;
  const range = hi - lo || 1;
  const maxLen = Math.max(1, ...series.map((s) => s.values.length));
  const xAt = (idx: number, len: number): number => {
    if (len <= 1) return padLeft + plotW / 2;
    return padLeft + (idx / (len - 1)) * plotW;
  };
  const yAt = (value: number): number => padTop + plotH - ((value - lo) / range) * plotH;
  const ticks = Array.from({ length: Math.max(2, yTicks + 1) }, (_, i) => i);
  return (
    <div style={{ width, fontFamily: T.font, ...style }}>
      {title ? (
        <div style={{ fontSize: 24, fontWeight: 700, color: T.ink, marginBottom: 12 }}>{title}</div>
      ) : null}
      <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} style={{ display: 'block', overflow: 'visible' }}>
        {grid
          ? ticks.map((tick) => {
              const frac = tick / Math.max(1, yTicks);
              const y = padTop + plotH - frac * plotH;
              const val = lo + frac * range;
              return (
                <g key={`yt-${tick}`}>
                  <line
                    x1={padLeft}
                    x2={width - padRight}
                    y1={y}
                    y2={y}
                    stroke={withAlpha(T.ink, tick === 0 ? 0.22 : 0.09)}
                    strokeWidth={1}
                    strokeDasharray={tick === 0 ? undefined : '4 8'}
                  />
                  <text x={padLeft - 12} y={y + 5} textAnchor="end" fontSize={17} fill={withAlpha(T.muted, 0.85)} fontFamily={T.fontNum}>
                    {Number.isInteger(val) ? val : val.toFixed(1)}
                  </text>
                </g>
              );
            })
          : null}
        <line x1={padLeft} x2={padLeft} y1={padTop} y2={padTop + plotH} stroke={withAlpha(T.ink, 0.22)} strokeWidth={1.4} />
        {xLabels && xLabels.length
          ? xLabels.map((label, idx) => {
              const x = xAt(idx, xLabels.length);
              return (
                <text key={`xl-${idx}`} x={x} y={height - 18} textAnchor="middle" fontSize={18} fill={withAlpha(T.muted, 0.9)}>
                  {label}
                </text>
              );
            })
          : null}
        {series.map((serie, sIdx) => {
          const color = serie.color || T.palette[sIdx % T.palette.length] || T.accent;
          const values = serie.values.filter((v) => Number.isFinite(v));
          if (!values.length) return null;
          const p = ramp(frame, delay + sIdx * 5, Math.max(1, duration), easeOutCubic);
          const points = values.map((v, idx) => ({ x: xAt(idx, values.length), y: yAt(v) }));
          const visibleCount = Math.max(1, Math.ceil(points.length * p));
          const visible = points.slice(0, visibleCount);
          const pathD = visible
            .map((pt, idx) => `${idx === 0 ? 'M' : 'L'} ${pt.x.toFixed(2)} ${pt.y.toFixed(2)}`)
            .join(' ');
          const last = visible[visible.length - 1];
          const head = points[Math.min(points.length - 1, visibleCount - 1)];
          return (
            <g key={`s-${sIdx}`}>
              {p > 0 && visible.length > 1 ? (
                <>
                  <path d={`${pathD} L ${last.x} ${padTop + plotH} L ${visible[0].x} ${padTop + plotH} Z`} fill={withAlpha(color, 0.10)} />
                  <path d={pathD} fill="none" stroke={color} strokeWidth={strokeWidth} strokeLinecap="round" strokeLinejoin="round" />
                </>
              ) : null}
              {showDots
                ? points.map((pt, idx) => {
                    const dotP = ramp(frame, delay + sIdx * 5 + idx * 3, 10, easeOutCubic);
                    return (
                      <circle
                        key={`d-${idx}`}
                        cx={pt.x}
                        cy={pt.y}
                        r={5.5 * dotP}
                        fill={T.bg}
                        stroke={color}
                        strokeWidth={3}
                        opacity={dotP}
                      />
                    );
                  })
                : null}
              {showHead && p > 0 && head ? (
                <g>
                  <circle cx={head.x} cy={head.y} r={11} fill={withAlpha(color, 0.22)} />
                  <circle cx={head.x} cy={head.y} r={6} fill={color} />
                </g>
              ) : null}
            </g>
          );
        })}
        {showLegend && series.some((s) => s.label) ? (
          <g>
            {series.map((serie, idx) => {
              if (!serie.label) return null;
              const color = serie.color || T.palette[idx % T.palette.length] || T.accent;
              const x = padLeft + idx * 190;
              return (
                <g key={`lg-${idx}`} transform={`translate(${x} ${padTop - 10})`}>
                  <rect x={0} y={-10} width={28} height={4} rx={2} fill={color} />
                  <text x={38} y={-4} fontSize={18} fill={T.muted}>
                    {serie.label}
                  </text>
                </g>
              );
            })}
          </g>
        ) : null}
      </svg>
    </div>
  );
};

export type BarItem = {
  label: string;
  value: number;
  suffix?: string;
  prefix?: string;
  color?: string;
};

export type BarCompareProps = {
  theme: MotionTheme;
  items: BarItem[];
  max?: number;
  delay?: number;
  stagger?: number;
  duration?: number;
  barHeight?: number;
  labelWidth?: number;
  rowGap?: number;
  showValue?: boolean;
  valueDecimals?: number;
  style?: React.CSSProperties;
};

const formatBarValue = (value: number, decimals: number): string => {
  if (decimals <= 0) return String(Math.round(value));
  return value.toFixed(decimals);
};

/** 水平对比条：标签 + 动态增长条 + 数值，条长按 max 或自动最大值归一。 */
export const BarCompare: React.FC<BarCompareProps> = ({
  theme,
  items,
  max,
  delay = 0,
  stagger = 6,
  duration = 26,
  barHeight = 16,
  labelWidth = 210,
  rowGap = 22,
  showValue = true,
  valueDecimals = 0,
  style,
}) => {
  const frame = useCurrentFrame();
  const T = resolveTheme(theme);
  const autoMax = Math.max(...items.map((it) => Math.abs(it.value)), 1);
  const limit = max && max > 0 ? max : autoMax;
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: rowGap, width: '100%', fontFamily: T.font, ...style }}>
      {items.map((item, idx) => {
        const color = item.color || T.palette[idx % T.palette.length] || T.accent;
        const p = ramp(frame, delay + idx * stagger, Math.max(1, duration), easeOutCubic);
        const widthPct = clamp01((Math.abs(item.value) / Math.max(0.0001, limit))) * p * 100;
        const shown = Math.abs(item.value) * p;
        return (
          <div key={idx} style={{ display: 'flex', alignItems: 'center', gap: 18 }}>
            <div style={{ width: labelWidth, flexShrink: 0, fontSize: 23, fontWeight: 600, color: T.ink, textAlign: 'right', lineHeight: 1.35 }}>
              {item.label}
            </div>
            <div style={{ position: 'relative', flex: 1, height: barHeight, borderRadius: barHeight, background: withAlpha(T.ink, 0.08), overflow: 'hidden' }}>
              <div
                style={{
                  position: 'absolute',
                  left: 0,
                  top: 0,
                  bottom: 0,
                  width: `${widthPct.toFixed(2)}%`,
                  borderRadius: barHeight,
                  background: `linear-gradient(90deg, ${withAlpha(color, 0.78)}, ${color})`,
                  boxShadow: `0 0 18px ${withAlpha(color, 0.45)}`,
                }}
              />
            </div>
            {showValue ? (
              <div style={{ width: 120, flexShrink: 0, fontSize: 26, fontWeight: 800, color, fontFamily: T.fontNum, fontVariantNumeric: 'tabular-nums', opacity: p > 0 ? 1 : 0 }}>
                {item.prefix || ''}
                {formatBarValue(shown, valueDecimals)}
                {item.suffix || ''}
              </div>
            ) : null}
          </div>
        );
      })}
    </div>
  );
};