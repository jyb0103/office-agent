import { useLayoutEffect, useRef } from 'react';
import { PREVIEW_REST_WIDTH, PREVIEW_SLIDE_MS } from '../artifacts/preview-width';

/**
 * 右侧栏宽度动效（R71：纯 CSS width 过渡，内部内容随宽度实时重排）。
 *
 * 历史做法与本次调整：
 * - R62 的绝对定位覆盖层 + scaleX 会盖住主对话、结束时跳一下，已否决；
 * - R63/R66 用 rAF 逐帧写 width 并 setState，每帧触发 React 调度与整页重渲染，已否决；
 * - R67 改为 CSS `transition: width`，但在过渡期间把右栏内部按「旧/新较宽者」冻结宽度并
 *   贴右绝对定位。外框一变窄/变宽，冻结层比外框宽出的那一截被 `overflow-hidden` 裁掉，
 *   用户点三档比例时看到标题和正文先少一截、动画结束重排后才重新露出来；
 * - R71 取消内部冻结：`.wb-right-inner` 始终 100% 跟随外框，浏览器在 `transition: width`
 *   的每一帧直接按当前宽度重排文字，全程不裁切、不隐藏、不淡出，过渡结束也不需要再跳一次。
 *
 * 现在只保留一件事：视口/画布缩放变化或首次展开时直接落位，不播放补间，避免拖窗口时
 * 连续动画；三档比例切换本身交给 CSS transition 与浏览器布局完成，不写逐帧 JS。
 */
export function usePanelSlide({
  targetWidth,
  active,
  layoutKey,
}: {
  /** 右栏当前应处宽度：收起 288，预览态为 480/560/620（受主对话下限保护后的值） */
  targetWidth: number;
  /** 仅在桌面端且右栏已展开时启用；抽屉/隐藏时直接复位 */
  active: boolean;
  /** 视口/画布缩放变化时直接落位，不补间（避免拖窗口时连续动画） */
  layoutKey: string;
}) {
  const asideRef = useRef<HTMLElement | null>(null);
  const prevLayoutRef = useRef(layoutKey);
  const prevActiveRef = useRef(active);

  useLayoutEffect(() => {
    const el = asideRef.current;
    const layoutChanged = prevLayoutRef.current !== layoutKey;
    const wasActive = prevActiveRef.current;
    prevLayoutRef.current = layoutKey;
    prevActiveRef.current = active;

    if (!el || !active || (!layoutChanged && wasActive)) return;

    // 初次展开 / 拖窗口改变画布比例：关掉过渡直接落到目标宽度，再恢复 CSS 过渡供下一次操作使用。
    const prevTransition = el.style.transition;
    el.style.transition = 'none';
    el.style.width = `${targetWidth}px`;
    void el.offsetWidth;
    el.style.transition = prevTransition;
  }, [active, targetWidth, layoutKey]);

  return {
    asideRef,
    /** 过渡时长常量（逻辑上仍在滑动时段内），供外部需要判断状态时参考 */
    isSliding: false,
  };
}

// 保留导出，避免其他模块引用时失效
export const PANEL_SLIDE_DURATION_MS = PREVIEW_SLIDE_MS;
export const PANEL_REST_WIDTH = PREVIEW_REST_WIDTH;