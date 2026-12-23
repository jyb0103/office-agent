/**
 * motion-kit/layout.tsx — 场景安全区舞台（R121）
 *
 * 内置场景组件（StatBoard / StepFlow / FeatureGrid / ShowcaseColumns ...）都是
 * 「按内容自适应高度的流式块」，不会自己留页面边距。真实 Agent 首跑把它们直接
 * 堆在 0,0 上，结果标题贴顶、卡片左侧被裁、下半屏大面积空白。
 * SceneStage 给每个场景统一的 1920×1080 安全区：左右 120px、顶部 170px（给
 * ChapterHeader 与 TopChrome 让位）、底部 110px（给进度条让位），并默认垂直居中。
 * 只使用 flex / padding，不用 scale()，不会触发 Chromium 软光栅卡死。
 */
import React from 'react';
import { AbsoluteFill } from 'remotion';
import { MotionTheme, resolveTheme } from './theme';

export type SceneStageProps = {
  /** 与页面其它组件同一份主题；只用到 font / ink */
  theme?: Partial<MotionTheme>;
  children?: React.ReactNode;
  /** 顶部安全区，默认 170（TopChrome + ChapterHeader 不重叠） */
  paddingTop?: number;
  /** 底部安全区，默认 110（ProgressBar 留位） */
  paddingBottom?: number;
  /** 左右安全区，默认 120 */
  paddingX?: number;
  /** center=整组竖直居中（默认，适合 1 标题 + 1 主构图）；top=靠上（适合长列表） */
  align?: 'center' | 'top';
  /** 子元素纵向间距，默认 44 */
  gap?: number;
  style?: React.CSSProperties;
  className?: string;
};

export const SceneStage: React.FC<SceneStageProps> = ({
  theme,
  children,
  paddingTop = 170,
  paddingBottom = 110,
  paddingX = 120,
  align = 'center',
  gap = 44,
  style,
  className,
}) => {
  const T = resolveTheme(theme);
  return (
    <AbsoluteFill
      className={className}
      style={{
        boxSizing: 'border-box',
        width: '100%',
        height: '100%',
        padding: `${paddingTop}px ${paddingX}px ${paddingBottom}px`,
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'stretch',
        justifyContent: align === 'center' ? 'center' : 'flex-start',
        gap,
        fontFamily: T.font,
        color: T.ink,
        overflow: 'hidden',
        ...style,
      }}
    >
      {children}
    </AbsoluteFill>
  );
};