/**
 * 二级页（PageShell）宽屏缩放：以 --page-design-width 为基准画布，视口更宽时整页等比放大。
 *
 * 为什么放在共享层：产物中心 / 知识库 / 审计用量 / 设置 / 插件与技能都挂在 PageShell 下，
 * 原来内容容器写死 max-w-[1880px]，屏幕再大也只是中间一小块、两侧和底部大片留白。
 * 这里与工作台 useWorkbenchScale 同一思路：内容先按 1/scale 布板、再整体 transform 缩回，
 * 视觉上铺满窗口；区别是基准宽度来自 CSS 变量（tokens.css 的 --page-design-width），
 * 组件里不写死数值——以后要调基准只改那一个变量。
 *
 * 只放大不缩小：≤ 基准宽的视口 scale 恒为 1，所有已验收过的 1920 及以下版式原样不动。
 */
import { useEffect, useState } from 'react';

/** 读不到 CSS 变量时的兜底基准（与 tokens.css 的 --page-design-width 默认值一致）。 */
const FALLBACK_DESIGN_WIDTH = 1920;

function readDesignWidth(): number {
  if (typeof window === 'undefined' || typeof getComputedStyle !== 'function') {
    return FALLBACK_DESIGN_WIDTH;
  }
  const raw = getComputedStyle(document.documentElement)
    .getPropertyValue('--page-design-width')
    .trim();
  const px = Number.parseFloat(raw);
  /* 0 / NaN / 明显不合理的值（<320px）都退回兜底，避免整页被缩成一条缝 */
  return Number.isFinite(px) && px >= 320 ? px : FALLBACK_DESIGN_WIDTH;
}

export function usePageCanvasScale(): number {
  const [scale, setScale] = useState(1);

  useEffect(() => {
    const update = () => {
      /* clientWidth 不含竖向滚动条：与页面实际可用宽度一致，避免出现 1px 级横向溢出 */
      const vw = document.documentElement.clientWidth || window.innerWidth;
      const design = readDesignWidth();
      const next = Math.max(1, Math.round((vw / design) * 1000) / 1000);
      setScale((prev) => (Math.abs(prev - next) < 0.0005 ? prev : next));
    };
    update();
    window.addEventListener('resize', update);
    return () => window.removeEventListener('resize', update);
  }, []);

  return scale;
}