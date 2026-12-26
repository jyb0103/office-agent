import { useId, useMemo } from 'react';

/* eslint-disable jsx-a11y/no-noninteractive-tabindex -- 图表数据点没有点击动作，但需要键盘聚焦读出日期和金额 */

export interface BarPoint {
  label: string;
  value: number;
}

/**
 * 轻量图表（零依赖）：柱状 / 折线两种读法，框架高度固定。
 *
 * 柱状用于看「单日花了多少」，折线用于看「这几天的走势」；两种模式共用同一套
 * y 轴刻度、日期标签和悬浮提示，切换时只换画法，不改变数据口径。
 * 之前用面积图时，某一天突然冒出一个消费尖峰会把整张图拉成「一条平线 + 一个尖」，
 * 折线也只画有记录的日期，不把空白日补成 0。
 */
export function BarChart({
  data,
  formatValue,
  height = 132,
  unit = '',
  gapClassName = 'gap-[2px]',
  barClassName = 'w-full',
  mode = 'bar',
}: {
  data: BarPoint[];
  formatValue: (value: number) => string;
  height?: number;
  unit?: string;
  /** 柱间距：审计页等宽卡片里留一点空气，默认保持旧页面的紧凑排布。 */
  gapClassName?: string;
  /** 柱子样式：审计页限制最大宽度，日期少时不会变成一排粗方块。 */
  barClassName?: string;
  /** bar = 柱状（默认，保持旧页面行为）；line = 折线 */
  mode?: 'bar' | 'line';
}) {
  const maxValue = useMemo(() => Math.max(...data.map((point) => point.value), 0), [data]);
  const gradientId = `chart-fill-${useId().replace(/[^a-zA-Z0-9_-]/g, '')}`;

  if (data.length === 0 || maxValue <= 0) {
    return (
      <div className="flex items-center justify-center text-caption text-faint" style={{ height }}>
        这段时间还没有消费记录
      </div>
    );
  }

  const ticks = [maxValue, maxValue / 2, 0];
  // 标签太多会挤在一起：最多显示 6 个（首、尾各一个，中间均匀取）
  const labelStep = Math.max(1, Math.ceil(data.length / 6));

  return (
    <div className="px-1">
      <div className="flex items-stretch gap-2" style={{ height }} data-chart-frame>
        {/* y 轴刻度：固定宽度，绘图区宽度不随数值变化 */}
        <div className="flex w-12 shrink-0 flex-col justify-between py-0.5 text-right text-caption text-faint">
          {ticks.map((tick, index) => (
            <span key={index}>{formatValue(tick)}</span>
          ))}
        </div>

        {mode === 'line' ? (
          <LinePlot
            data={data}
            maxValue={maxValue}
            formatValue={formatValue}
            unit={unit}
            gradientId={gradientId}
          />
        ) : (
          <div className={`flex min-w-0 flex-1 items-end ${gapClassName}`}>
            {data.map((point) => {
              const ratio = maxValue > 0 ? point.value / maxValue : 0;
              return (
                <div
                  key={point.label}
                  role="img"
                  tabIndex={0}
                  aria-label={`${point.label} · ${formatValue(point.value)}${unit}`}
                  className="group relative flex h-full flex-1 items-end rounded-sm outline-none focus-visible:ring-2 focus-visible:ring-brand/40"
                >
                  <div
                    data-bar
                    className={`${barClassName} rounded-t-[3px] bg-brand-solid/70 transition-colors duration-150 group-hover:bg-brand-solid group-focus-visible:bg-brand-solid`}
                    style={{ height: `${Math.max(ratio * 100, point.value > 0 ? 2 : 0)}%` }}
                  />
                  <span
                    data-bar-tip
                    className="pointer-events-none absolute bottom-full left-1/2 z-10 mb-1 hidden -translate-x-1/2 whitespace-nowrap rounded-chip border border-line bg-tooltip/95 px-1.5 py-0.5 text-caption text-tooltip-ink shadow-card backdrop-blur-[2px] group-hover:block group-focus:block"
                  >
                    {point.label} · {formatValue(point.value)}
                    {unit}
                  </span>
                </div>
              );
            })}
          </div>
        )}
      </div>

      <div className="mt-1 flex gap-2">
        <span className="w-12 shrink-0" />
        <div className="flex min-w-0 flex-1 justify-between text-caption text-faint">
          {data
            .filter((_, index) => index % labelStep === 0 || index === data.length - 1)
            .map((point) => (
              <span key={point.label}>{point.label}</span>
            ))}
        </div>
      </div>
    </div>
  );
}

/**
 * 折线绘图区：SVG 只负责线、面积和渐变；数据点用绝对定位的 DOM 铺在上面，
 * 这样 hover / focus 的提示气泡仍然走原来那套样式，读屏也能逐点读日期和金额。
 */
function LinePlot({
  data,
  maxValue,
  formatValue,
  unit,
  gradientId,
}: {
  data: BarPoint[];
  maxValue: number;
  formatValue: (value: number) => string;
  unit: string;
  gradientId: string;
}) {
  const points = data.map((point, index) => {
    const ratio = maxValue > 0 ? point.value / maxValue : 0;
    return {
      point,
      ratio,
      // 每个点落在自己那一格的中心，跟柱状模式的柱子中心对齐
      x: ((index + 0.5) / data.length) * 100,
      y: (1 - ratio) * 100,
    };
  });
  const linePath = points
    .map((item, index) => `${index === 0 ? 'M' : 'L'} ${item.x.toFixed(2)} ${item.y.toFixed(2)}`)
    .join(' ');
  const firstPoint = points[0];
  const lastPoint = points[points.length - 1];
  const areaPath =
    points.length > 1 && firstPoint && lastPoint
      ? `${linePath} L ${lastPoint.x.toFixed(2)} 100 L ${firstPoint.x.toFixed(2)} 100 Z`
      : '';

  return (
    <div className="relative min-w-0 flex-1" data-chart-plot>
      <svg
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 h-full w-full overflow-visible"
        viewBox="0 0 100 100"
        preserveAspectRatio="none"
      >
        <defs>
          <linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="var(--color-brand-solid)" stopOpacity="0.18" />
            <stop offset="100%" stopColor="var(--color-brand-solid)" stopOpacity="0" />
          </linearGradient>
        </defs>
        {areaPath ? <path d={areaPath} fill={`url(#${gradientId})`} /> : null}
        <path
          data-line
          d={linePath}
          fill="none"
          stroke="var(--color-brand-solid)"
          strokeWidth="1.6"
          strokeLinecap="round"
          strokeLinejoin="round"
          vectorEffect="non-scaling-stroke"
        />
      </svg>

      {points.map(({ point, ratio, x }) => (
        <div
          key={point.label}
          role="img"
          tabIndex={0}
          aria-label={`${point.label} · ${formatValue(point.value)}${unit}`}
          className="group absolute z-10 -translate-x-1/2 translate-y-1/2 rounded-full p-1 outline-none focus-visible:z-20 focus-visible:ring-2 focus-visible:ring-brand/50"
          style={{ left: `${x}%`, bottom: `${ratio * 100}%` }}
        >
          <span className="block h-[7px] w-[7px] rounded-full border-2 border-surface bg-brand-solid shadow-[0_0_0_1px_var(--color-brand-line)] transition-transform duration-150 group-hover:scale-125 group-focus-visible:scale-125" />
          <span
            data-bar-tip
            className="pointer-events-none absolute bottom-full left-1/2 z-10 mb-1 hidden -translate-x-1/2 whitespace-nowrap rounded-chip border border-line bg-tooltip/95 px-1.5 py-0.5 text-caption text-tooltip-ink shadow-card backdrop-blur-[2px] group-hover:block group-focus:block"
          >
            {point.label} · {formatValue(point.value)}
            {unit}
          </span>
        </div>
      ))}
    </div>
  );
}
