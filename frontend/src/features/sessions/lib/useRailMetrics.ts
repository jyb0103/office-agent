/**
 * 监听窗口高度，返回当前左栏尺寸。
 *
 * 尺寸按窗口高度插值，而不是由项目区/会话列表内容反推，保证：
 * - 1366×768：导航 280 / 会话 400
 * - 1366×960：导航 368 / 会话 504
 * - 1920×1080：导航 392 / 会话 600
 *
 * 以上是布板逻辑高度；工作台若启用整页 viewScale（当前 0.9），布板高度会先按
 * 1/viewScale 放大，所以这里也用 window.innerHeight / viewScale 取同一套逻辑高度，
 * 免得缩放后身份卡上方空出一截。只监听 resize，不改任何业务状态；render 时由
 * CSS 变量承载具体像素。
 */
import { useEffect, useState } from 'react';
import { railMetricsForHeight, type RailMetrics } from './railMetrics';

function readHeight(viewScale: number) {
  if (typeof window === 'undefined') return 960;
  // 工作台外层会按 viewScale 做视觉缩放，同时把内容布板宽高放大 1/viewScale。
  // 这里必须按放大后的逻辑高度算左栏三段，否则缩放后会在身份卡上方留下空白。
  const safeScale = viewScale > 0 ? viewScale : 1;
  return window.innerHeight / safeScale;
}

export function useRailMetrics(viewScale = 1): RailMetrics {
  const [viewportHeight, setViewportHeight] = useState(() => readHeight(viewScale));

  useEffect(() => {
    const safeScale = viewScale > 0 ? viewScale : 1;
    const onResize = () => setViewportHeight(window.innerHeight / safeScale);
    onResize();
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, [viewScale]);

  return railMetricsForHeight(viewportHeight);
}

/** 把尺寸转成 aside 上的一组 CSS 变量，子元素只引用变量。 */
export function railMetricVars(metrics: RailMetrics): Record<string, string> {
  return {
    '--rail-nav-h': `${metrics.navHeight}px`,
    '--rail-session-h': `${metrics.sessionHeight}px`,
    '--rail-brand-h': `${metrics.brandHeight}px`,
    '--rail-new-h': `${metrics.newButtonHeight}px`,
    '--rail-search-h': `${metrics.searchHeight}px`,
    '--rail-nav-row-h': `${metrics.navRowHeight}px`,
    '--rail-project-h': `${metrics.projectHeight}px`,
    '--rail-project-row-h': `${metrics.projectRowHeight}px`,
    '--rail-header-h': `${metrics.headerHeight}px`,
    '--rail-nav-mt': `${metrics.navMarginTop}px`,
    '--rail-project-mt': `${metrics.projectMarginTop}px`,
    '--rail-project-pt': `${metrics.projectPaddingTop}px`,
  };
}
