/**
 * 左栏的纵向尺寸（R53：照搬 R52 主页面改后预览稿）。
 *
 * 预览稿按 1280×720 视觉 1:1 绘制；工作台布板逻辑画布是 1280×800
 * （整页 viewScale 0.9），所以布板值 = 稿值 × 10/9。窗口逻辑高度 ≥ 800 时
 * 就吃这一套固定值——窗口再高，viewScale 会同步放大，逻辑高度仍是 800；
 * 矮于 800 时整体按 height / 800 收紧（不低于 0.85），首屏不至于被裁掉。
 *
 * 各段稿值（1280×720 下的视觉 px）：
 *   品牌 46.7 · 新建 36 + 8 · 搜索 30 + 8 · 导航 5×30 + 4×2 ·
 *   分隔 9+1+7 · 项目行 21 · 间隔 2 · 会话标题行 21
 * 导航区总高 = 以上之和（347.7 稿值），会话区高度由视口高度反推。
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
  /** 项目区总高（含顶部分隔线与上内边距） */
  projectHeight: number;
  /** 项目标题行高 */
  projectRowHeight: number;
  /** “会话 N”标题行高（含与项目行的间隔） */
  headerHeight: number;
  /** 导航列表上间距 */
  navMarginTop: number;
  /** 项目区上间距 */
  projectMarginTop: number;
  /** 项目区上内边距 */
  projectPaddingTop: number;
}

/**
 * 侧栏扣除外边距、边框、内边距、身份行之后，留给「导航区 + 会话区」的高度：
 * 边框 2 + 上内边距 15.56 + 下内边距 11.11 + 身份行（上距 8.89 + 边线 1 + 内边距 11.11
 * + 按钮 37.03）+ 会话区上距 2.22 ≈ 88.9（布板值）
 */
export const RAIL_SCROLL_INSET = 88.9;

/**
 * 工作台外壳（.wb-shell）上下留白：calc(12px / 0.9) × 2。
 * 这段高度在 aside 之外，同样吃掉窗口高度；之前没扣，导致会话区比实际可用空间
 * 高 20 多像素，滚到最底时最后一条会话被底部身份行盖住，点不到。
 */
export const RAIL_SHELL_PAD_Y = (12 / 0.9) * 2;

/** 预览稿稿值（1280×720 视觉 px） */
const DRAFT = {
  brand: 46.7,
  newButton: 36,
  newGap: 8,
  search: 30,
  searchGap: 8,
  navRow: 30,
  navGap: 2,
  navCount: 5,
  dividerGap: 9,
  divider: 1,
  projectPadTop: 7,
  row: 21,
  rowsGap: 2,
};

/** 红框导航区总高（稿值） */
const NAV_DRAFT =
  DRAFT.brand +
  DRAFT.newButton +
  DRAFT.newGap +
  DRAFT.search +
  DRAFT.searchGap +
  (DRAFT.navCount * DRAFT.navRow + (DRAFT.navCount - 1) * DRAFT.navGap) +
  DRAFT.dividerGap +
  DRAFT.divider +
  DRAFT.projectPadTop +
  DRAFT.row +
  DRAFT.rowsGap +
  DRAFT.row;

function clamp(value: number, min: number, max: number) {
  return Math.min(max, Math.max(min, value));
}

export function railMetricsForHeight(viewportHeight: number): RailMetrics {
  const height = Number.isFinite(viewportHeight) && viewportHeight > 0 ? viewportHeight : 800;
  const tighten = clamp(height / 800, 0.85, 1);
  // 稿值 → 布板值：× 10/9（0.9 的整页缩放），矮窗口再乘 tighten
  const k = (10 / 9) * tighten;
  const r = (value: number) => Math.round(value * k * 100) / 100;
  const navHeight = Math.round(NAV_DRAFT * k);

  return {
    navHeight,
    sessionHeight: Math.max(0, Math.round(height - RAIL_SHELL_PAD_Y - RAIL_SCROLL_INSET * tighten - navHeight)),
    brandHeight: r(DRAFT.brand),
    newButtonHeight: r(DRAFT.newButton),
    searchHeight: r(DRAFT.search),
    navRowHeight: r(DRAFT.navRow),
    projectHeight: r(DRAFT.divider + DRAFT.projectPadTop + DRAFT.row),
    projectRowHeight: r(DRAFT.row),
    headerHeight: r(DRAFT.rowsGap + DRAFT.row),
    navMarginTop: 0,
    projectMarginTop: r(DRAFT.dividerGap),
    projectPaddingTop: r(DRAFT.projectPadTop),
  };
}