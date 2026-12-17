import { useCallback, useEffect, useLayoutEffect, useRef } from 'react';
import {
  PREVIEW_REST_WIDTH,
  PREVIEW_SLIDE_MS,
  PREVIEW_SLIDE_SETTLE_MS,
} from '../artifacts/preview-width';

/**
 * 右侧栏宽度动效（R67：纯 CSS width 过渡 + 右栏内容冻结）。
 *
 * 前几轮踩过的坑：
 * - R62 用绝对定位覆盖层 + scaleX：右栏盖住主对话、结束时再跳一下，已否决；
 * - R63/R66 用 rAF 逐帧写 width 并 setState：每帧触发 React 调度、动画首尾各整页重渲染，
 *   同时右栏里的预览文档随宽度逐帧重排（几千字每帧重新折行/光栅化），
 *   在真实浏览器里就是"卡一下、闪一下才恢复"；
 * - R64 在抽拉时临时关掉左栏毛玻璃、去掉面板阴影：视觉上会突然变平/变糊，反而像闪屏。
 *
 * 现在改为：
 * 1. 宽度补间交给 CSS `transition: width`（见 tokens.css `.wb-panel-resizable`），
 *    不再每帧 JS 写样式、不再因为 slide 状态触发 WorkbenchPage 整页重渲染；
 * 2. 主对话是 flex-1 兄弟节点，右栏宽度每变 1px 都在同一次布局里带动主对话同帧伸缩，
 *    两者边界始终贴合，没有覆盖层、没有滞后补帧；
 * 3. 过渡期间只把右栏内部内容按「旧/新较宽者」冻结（`--wb-freeze-w`，右对齐），
 *    外框真实宽度在变，内部文档/列表不再逐帧重排；等宽度过渡结束后再按最终宽度重排一次；
 * 4. 不再临时修改毛玻璃/阴影/图层提升，动画前后视觉完全一致，没有亮度或清晰度跳变；
 * 5. 收尾以 `transitionend(width)` 为准（另有兜底定时器），右栏内部冻结解除和
 *    「关闭预览后切回仓库列表」都挂在同一个过渡结束事件上，避免多等半拍导致闪动。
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
  const prevTargetRef = useRef(targetWidth);
  const prevActiveRef = useRef(active);
  const prevLayoutRef = useRef(layoutKey);
  const settleTimerRef = useRef<number | null>(null);
  const transitionEndRef = useRef<((event: TransitionEvent) => void) | null>(null);
  const canvasRef = useRef<HTMLElement | null>(null);

  const clearSettle = useCallback(() => {
    if (settleTimerRef.current !== null) {
      window.clearTimeout(settleTimerRef.current);
      settleTimerRef.current = null;
    }
    const el = asideRef.current;
    if (el && transitionEndRef.current) {
      el.removeEventListener('transitionend', transitionEndRef.current);
    }
    transitionEndRef.current = null;
  }, []);

  const endSliding = useCallback(() => {
    clearSettle();
    const el = asideRef.current;
    if (el) el.style.removeProperty('--wb-freeze-w');
    canvasRef.current?.removeAttribute('data-panel-sliding');
  }, [clearSettle]);

  const prefersReducedMotion = () =>
    typeof window !== 'undefined' &&
    typeof window.matchMedia === 'function' &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  useLayoutEffect(() => {
    const el = asideRef.current;
    const prevTarget = prevTargetRef.current;
    const prevActive = prevActiveRef.current;
    const layoutChanged = prevLayoutRef.current !== layoutKey;
    prevTargetRef.current = targetWidth;
    prevActiveRef.current = active;
    prevLayoutRef.current = layoutKey;

    if (!el || !active) {
      endSliding();
      return;
    }

    canvasRef.current = el.closest('.wb-canvas') as HTMLElement | null;

    if (layoutChanged || !prevActive) {
      // 初次展开 / 拖窗口改变画布比例：直接落位，不播放补间
      endSliding();
      const prevTransition = el.style.transition;
      el.style.transition = 'none';
      el.style.width = `${targetWidth}px`;
      // 强制浏览器立刻按无过渡样式落位，再恢复 CSS 过渡供下一次操作使用
      void el.offsetWidth;
      el.style.transition = prevTransition;
      return;
    }

    if (Math.abs(targetWidth - prevTarget) < 0.5) return;
    if (prefersReducedMotion()) {
      endSliding();
      return;
    }

    // 连续快点切档：重置收尾监听与计时，从当前动画位置接续到新目标
    clearSettle();
    const freezeWidth = Math.max(prevTarget, targetWidth);
    el.style.setProperty('--wb-freeze-w', `${freezeWidth}px`);
    canvasRef.current?.setAttribute('data-panel-sliding', 'true');

    const onTransitionEnd = (event: TransitionEvent) => {
      if (event.target !== el || event.propertyName !== 'width') return;
      endSliding();
    };
    transitionEndRef.current = onTransitionEnd;
    el.addEventListener('transitionend', onTransitionEnd);
    settleTimerRef.current = window.setTimeout(() => {
      settleTimerRef.current = null;
      endSliding();
    }, PREVIEW_SLIDE_SETTLE_MS);
  }, [active, targetWidth, layoutKey, clearSettle, endSliding]);

  useEffect(
    () => () => {
      const el = asideRef.current;
      if (el) {
        el.style.removeProperty('--wb-freeze-w');
        if (transitionEndRef.current) {
          el.removeEventListener('transitionend', transitionEndRef.current);
        }
      }
      transitionEndRef.current = null;
      if (settleTimerRef.current !== null) {
        window.clearTimeout(settleTimerRef.current);
        settleTimerRef.current = null;
      }
      canvasRef.current?.removeAttribute('data-panel-sliding');
      canvasRef.current = null;
    },
    [],
  );

  return {
    asideRef,
    /** 过渡时长常量（逻辑上仍在滑动时段内），供外部需要判断状态时参考 */
    isSliding: false,
  };
}

// 保留导出，避免其他模块引用时失效
export const PANEL_SLIDE_DURATION_MS = PREVIEW_SLIDE_MS;
export const PANEL_REST_WIDTH = PREVIEW_REST_WIDTH;