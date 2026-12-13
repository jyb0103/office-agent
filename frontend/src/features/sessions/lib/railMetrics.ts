/**
 * 左栏三段的纵向尺寸：用同一组锚点插值，避免在 768 / 960 / 1080 之间
 * 突然跳一档，也避免 280px 导航里塞不下原来的 323px 内容。
 *
 * 锚点来自已确认的预览：
 * 768  → 导航 280 / 会话 400 / 身份 64
 * 960  → 导航 368 / 会话 504 / 身份 64
 * 1080 → 导航 392 / 会话 600 / 身份 64
 *
 * 会话高度由「视口高度 - 侧栏固定占用」反推，所以三个锚点能精确落位；
 * 更高的窗口导航封顶 392，多出的高度继续给会话列表。
 */
export interface RailMetrics {
  /** 红框导航区总高 */
  navHeight: number;
  /** 蓝框会话区总高 */
  sessionHeight: number;
  /** 品牌区高 */
  brandHeight: number;
  /** 新建会话按钮高 */
  newButtonHeight: number;
  /** 搜索框高 */
  searchHeight: number;
  /** 单项导航行高 */
  navRowHeight: number;
  /** 项目区总高 */
  projectHeight: number;
  /** 项目标题行高 */
  projectRowHeight: number;
  /** “会话 N”标题行高 */
  headerHeight: number;
  /** 导航列表上间距 */
  navMarginTop: number;
  /** 项目区上间距 */
  projectMarginTop: number;
  /** 项目区上内边距 */
  projectPaddingTop: number;
}

/** 侧栏扣除 10px 外边距、边框和底部 64px 身份区后的滚动高度。 */
export const RAIL_SCROLL_INSET = 86;

function clamp(value: number, min: number, max: number) {
  return Math.min(max, Math.max(min, value));
}

function interpolate(height: number, at768: number, at960: number, at1080: number) {
  if (height <= 960) {
    const t = (clamp(height, 768, 960) - 768) / 192;
    return at768 + (at960 - at768) * t;
  }
  const t = (clamp(height, 960, 1080) - 960) / 120;
  return at960 + (at1080 - at960) * t;
}

function rounded(value: number) {
  return Math.round(value);
}

export function railMetricsForHeight(viewportHeight: number): RailMetrics {
  const height = Number.isFinite(viewportHeight) ? viewportHeight : 960;
  const navHeight = rounded(clamp(interpolate(height, 280, 368, 392), 280, 392));

  return {
    navHeight,
    // 682 - 280 - 2 = 400；874 - 368 - 2 = 504；994 - 392 - 2 = 600
    sessionHeight: Math.max(
      0,
      rounded(height - RAIL_SCROLL_INSET - 2 - navHeight),
    ),
    brandHeight: rounded(interpolate(height, 32, 42, 48)),
    newButtonHeight: rounded(interpolate(height, 30, 34, 40)),
    searchHeight: rounded(interpolate(height, 24, 30, 32)),
    navRowHeight: rounded(interpolate(height, 27, 30, 34)),
    projectHeight: rounded(interpolate(height, 26, 33, 30)),
    projectRowHeight: rounded(interpolate(height, 24, 30, 24)),
    headerHeight: rounded(interpolate(height, 25, 30, 28)),
    navMarginTop: rounded(interpolate(height, 0, 2, 2)),
    projectMarginTop: rounded(interpolate(height, 0, 2, 2)),
    projectPaddingTop: rounded(interpolate(height, 0, 2, 0)),
  };
}
