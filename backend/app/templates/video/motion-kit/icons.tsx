/**
 * motion-kit/icons.tsx — 通用线性图标库（name 驱动，props 控制大小与颜色）
 *
 * 只提供语义化通用图标，不绑定具体赛事/产品文案；需要专属图标时可在场景内联 SVG。
 */
import React from 'react';

export type IconName =
  | 'arrowRight'
  | 'code'
  | 'pen'
  | 'briefcase'
  | 'shield'
  | 'layers'
  | 'spark'
  | 'users'
  | 'robot'
  | 'doc'
  | 'globe'
  | 'check'
  | 'chart'
  | 'play'
  | 'bolt'
  | 'star'
  | 'target'
  | 'clock'
  | 'message'
  | 'rocket';

export type IconProps = {
  name?: IconName;
  size?: number;
  color?: string;
  strokeWidth?: number;
  style?: React.CSSProperties;
};

type ShapeFn = (color: string, sw: number) => React.ReactNode;

const strokeProps = {
  fill: 'none',
  stroke: 'currentColor',
  strokeLinecap: 'round' as const,
  strokeLinejoin: 'round' as const,
};

const SHAPES: Record<IconName, ShapeFn> = {
  arrowRight: (color, sw) => (
    <g {...strokeProps} stroke={color} strokeWidth={sw}>
      <path d="M4 12h15M13 6l6 6-6 6" />
    </g>
  ),
  code: (color, sw) => (
    <g {...strokeProps} stroke={color} strokeWidth={sw}>
      <path d="M8 7L2.8 12 8 17M16 7l5.2 5L16 17M13.8 4.2l-3.6 15.6" />
    </g>
  ),
  pen: (color, sw) => (
    <g {...strokeProps} stroke={color} strokeWidth={sw}>
      <path d="M4 20l4.4-1L19.2 8.2 15.8 4.8 5 15.6z" />
      <path d="M14 6.8l3.2 3.2M12.5 19.5H20" />
    </g>
  ),
  briefcase: (color, sw) => (
    <g {...strokeProps} stroke={color} strokeWidth={sw}>
      <rect x="3" y="7.4" width="18" height="12.6" rx="2.6" />
      <path d="M9 7.4V6a2 2 0 0 1 2-2h2a2 2 0 0 1 2 2v1.4M3 12.4h18" />
    </g>
  ),
  shield: (color, sw) => (
    <g {...strokeProps} stroke={color} strokeWidth={sw}>
      <path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z" />
      <path d="M8.5 12.2l2.4 2.4 4.6-5" />
    </g>
  ),
  layers: (color, sw) => (
    <g {...strokeProps} stroke={color} strokeWidth={sw}>
      <path d="M12 3l9 5-9 5-9-5z" />
      <path d="M3 12l9 5 9-5M3 16l9 5 9-5" />
    </g>
  ),
  spark: (color) => (
    <g fill={color}>
      <path d="M11 2.5l1.9 5.9 5.9 1.9-5.9 1.9L11 18.1l-1.9-5.9-5.9-1.9 5.9-1.9z" />
      <path d="M19 15l.9 2.4L22 18.3l-2.1.9L19 21.6l-.9-2.4-2.1-.9 2.1-.9z" opacity={0.78} />
    </g>
  ),
  users: (color, sw) => (
    <g {...strokeProps} stroke={color} strokeWidth={sw}>
      <circle cx="9" cy="8" r="3.2" />
      <path d="M3 20c0-3.3 2.7-6 6-6s6 2.7 6 6" />
      <circle cx="17.2" cy="9.2" r="2.5" />
      <path d="M16 14.7c2.8.3 5 2.6 5 5.3" />
    </g>
  ),
  robot: (color, sw) => (
    <g {...strokeProps} stroke={color} strokeWidth={sw}>
      <rect x="5" y="7.2" width="14" height="11.2" rx="3.2" />
      <path d="M12 7.2V4.2M3 11.5v3.2M21 11.5v3.2M9.4 15.2h5.2" />
      <circle cx="9.3" cy="12.2" r="1.25" fill={color} stroke="none" />
      <circle cx="14.7" cy="12.2" r="1.25" fill={color} stroke="none" />
      <circle cx="12" cy="3.3" r="1.1" fill={color} stroke="none" />
    </g>
  ),
  doc: (color, sw) => (
    <g {...strokeProps} stroke={color} strokeWidth={sw}>
      <path d="M7 3h7l4 4v14H7z" />
      <path d="M14 3v4h4M10.2 12h5M10.2 16h5" />
    </g>
  ),
  globe: (color, sw) => (
    <g {...strokeProps} stroke={color} strokeWidth={sw}>
      <circle cx="12" cy="12" r="9" />
      <path d="M3.2 12h17.6M12 3c2.6 2.5 4 5.5 4 9s-1.4 6.5-4 9c-2.6-2.5-4-5.5-4-9s1.4-6.5 4-9z" />
    </g>
  ),
  check: (color, sw) => (
    <g {...strokeProps} stroke={color} strokeWidth={sw}>
      <path d="M4.5 12.5l5 5L19.5 6.5" />
    </g>
  ),
  chart: (color, sw) => (
    <g {...strokeProps} stroke={color} strokeWidth={sw}>
      <path d="M4 20V5M4 20h16" />
      <path d="M7.5 16l3.6-4.2 3 2.4L19 8.5" />
      <circle cx="19" cy="8.5" r="1.4" fill={color} stroke="none" />
    </g>
  ),
  play: (color, sw) => (
    <g {...strokeProps} stroke={color} strokeWidth={sw}>
      <circle cx="12" cy="12" r="9" />
      <path d="M10 8.4l6 3.6-6 3.6z" fill={color} />
    </g>
  ),
  bolt: (color, sw) => (
    <g {...strokeProps} stroke={color} strokeWidth={sw}>
      <path d="M13 2.5L5.5 13H11l-1 8.5L18.5 10H13z" />
    </g>
  ),
  star: (color, sw) => (
    <g {...strokeProps} stroke={color} strokeWidth={sw}>
      <path d="M12 3.2l2.7 5.6 6.1.8-4.5 4.3 1.1 6-5.4-3-5.4 3 1.1-6L3.2 9.6l6.1-.8z" />
    </g>
  ),
  target: (color, sw) => (
    <g {...strokeProps} stroke={color} strokeWidth={sw}>
      <circle cx="12" cy="12" r="8.5" />
      <circle cx="12" cy="12" r="4.6" />
      <circle cx="12" cy="12" r="1.2" fill={color} stroke="none" />
    </g>
  ),
  clock: (color, sw) => (
    <g {...strokeProps} stroke={color} strokeWidth={sw}>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 7v5.3l3.4 2" />
    </g>
  ),
  message: (color, sw) => (
    <g {...strokeProps} stroke={color} strokeWidth={sw}>
      <path d="M4 5.5h16v11H9l-4.5 3.5v-3.5H4z" />
      <path d="M8 10h8M8 13h5" />
    </g>
  ),
  rocket: (color, sw) => (
    <g {...strokeProps} stroke={color} strokeWidth={sw}>
      <path d="M14.5 4.2c2.8-.5 5.3.2 5.3.2s.7 2.5.2 5.3c-.5 2.6-2.5 4.8-5 6.1l-3.8-3.8c1.3-2.5 3.5-4.5 6.1-5" />
      <path d="M11.2 12.8l-2.7 2.7M7.8 9.4L4.5 10l2.8 2.8M14.6 16.2l-.6 3.3-2.8-2.8" />
      <circle cx="15.4" cy="8.6" r="1.3" fill={color} stroke="none" />
    </g>
  ),
};

export const ICON_NAMES = Object.keys(SHAPES) as IconName[];

export const Icon: React.FC<IconProps> = ({
  name = 'spark',
  size = 28,
  color = 'currentColor',
  strokeWidth = 2.3,
  style,
}) => {
  const shape = SHAPES[name] || SHAPES.spark;
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      style={{ display: 'inline-block', flexShrink: 0, verticalAlign: 'middle', ...style }}
      aria-hidden="true"
    >
      {shape(color, strokeWidth)}
    </svg>
  );
};