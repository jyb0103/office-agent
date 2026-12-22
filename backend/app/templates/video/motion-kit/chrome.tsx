/**
 * motion-kit/chrome.tsx — 全片顶栏与进度条
 *
 * 顶栏只在内容场景出现；ProgressBar 放在 Root 顶层跨场景常驻。
 * 文案、页码、刻度位置全部由 props 传入，不绑定片名/时长。
 */
import React from 'react';
import { useCurrentFrame, useVideoConfig } from 'remotion';
import { Icon, IconName } from './icons';
import { clamp01, ramp } from './motion';
import { MotionTheme, resolveTheme, withAlpha } from './theme';

export type TopChromeProps = {
  theme: MotionTheme;
  label?: string;
  section?: string;
  index?: number;
  total?: number;
  safeX?: number;
  top?: number;
  icon?: IconName | React.ReactNode;
  showLine?: boolean;
  style?: React.CSSProperties;
};

/** 内容场景通用顶栏：左侧标识 + 右侧章节/页码 + 细线。开场与片尾主视觉不要放它。 */
export const TopChrome: React.FC<TopChromeProps> = ({
  theme,
  label = '',
  section = '',
  index,
  total,
  safeX = 96,
  top = 44,
  icon,
  showLine = true,
  style,
}) => {
  const frame = useCurrentFrame();
  const T = resolveTheme(theme);
  const p = ramp(frame, 0, 16);
  const hasPage = typeof index === 'number' && typeof total === 'number';
  const badge = typeof icon === 'string' ? <Icon name={icon as IconName} size={20} color={T.accent} /> : icon;
  return (
    <div
      style={{
        position: 'absolute',
        left: safeX,
        right: safeX,
        top,
        height: 56,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        fontFamily: T.font,
        color: T.ink,
        zIndex: 40,
        ...style,
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, opacity: p }}>
        {badge ? (
          <div
            style={{
              width: 34,
              height: 34,
              borderRadius: 10,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              background: `linear-gradient(140deg, ${withAlpha(T.accent, 0.22)}, ${withAlpha(T.accent2, 0.10)})`,
              border: `1px solid ${withAlpha(T.accent, 0.30)}`,
            }}
          >
            {badge}
          </div>
        ) : (
          <div
            style={{
              width: 10,
              height: 10,
              borderRadius: '50%',
              background: T.accent,
              boxShadow: `0 0 16px ${T.accent}`,
            }}
          />
        )}
        <div style={{ fontSize: 22, fontWeight: 700, letterSpacing: 1.6 }}>{label}</div>
      </div>
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 20,
          opacity: p,
          fontSize: 20,
          color: T.muted,
        }}
      >
        {section ? <span>{section}</span> : null}
        {hasPage ? (
          <span style={{ fontFamily: T.fontNum, fontVariantNumeric: 'tabular-nums', color: T.ink, fontWeight: 700 }}>
            {String(index).padStart(2, '0')} / {String(total).padStart(2, '0')}
          </span>
        ) : null}
      </div>
      {showLine ? (
        <div
          style={{
            position: 'absolute',
            left: 0,
            right: 0,
            top: 58,
            height: 1,
            background: `linear-gradient(90deg, ${withAlpha(T.ink, 0.3)}, ${withAlpha(T.ink, 0.04)})`,
            transform: `scaleX(${p})`,
            transformOrigin: 'left',
          }}
        />
      ) : null}
    </div>
  );
};

export type ProgressBarProps = {
  theme: MotionTheme;
  bottom?: number;
  height?: number;
  safeX?: number;
  /** 章节刻度位置（0–1 的归一化进度），如 [0.12, 0.34, 0.61] */
  marks?: number[];
  markColor?: string;
  showHead?: boolean;
  style?: React.CSSProperties;
};

/** 全片进度条：放在 Root 的顶层，不要放进场景 Sequence 里。 */
export const ProgressBar: React.FC<ProgressBarProps> = ({
  theme,
  bottom = 52,
  height = 5,
  safeX = 96,
  marks,
  markColor,
  showHead = true,
  style,
}) => {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  const T = resolveTheme(theme);
  const total = Math.max(1, durationInFrames);
  const p = clamp01(frame / Math.max(1, total - 1));
  return (
    <div
      style={{
        position: 'absolute',
        left: safeX,
        right: safeX,
        bottom,
        height,
        borderRadius: height,
        background: withAlpha(T.ink, 0.10),
        overflow: 'visible',
        zIndex: 60,
        ...style,
      }}
    >
      <div
        style={{
          position: 'absolute',
          left: 0,
          top: 0,
          bottom: 0,
          width: `${(p * 100).toFixed(2)}%`,
          borderRadius: height,
          background: `linear-gradient(90deg, ${T.accent}, ${T.accent2} 55%, ${T.palette[2] || T.accent2})`,
          boxShadow: `0 0 18px ${withAlpha(T.accent, 0.55)}`,
        }}
      />
      {showHead ? (
        <div
          style={{
            position: 'absolute',
            left: `calc(${(p * 100).toFixed(2)}% - 4px)`,
            top: -3,
            width: 10,
            height: 10,
            borderRadius: '50%',
            background: T.ink,
            boxShadow: `0 0 14px ${T.accent}, 0 0 4px ${T.accent}`,
          }}
        />
      ) : null}
      {(marks || []).map((mark, idx) => (
        <div
          key={idx}
          style={{
            position: 'absolute',
            left: `${(clamp01(mark) * 100).toFixed(2)}%`,
            top: -1,
            width: 2,
            height: height + 2,
            background: markColor || withAlpha(T.bg, 0.85),
          }}
        />
      ))}
    </div>
  );
};