import { useCallback, useLayoutEffect, useRef, useState } from 'react';
import {
  PREVIEW_REST_WIDTH,
  PREVIEW_SLIDE_EASING,
  PREVIEW_SLIDE_MS,
} from '../artifacts/preview-width';

/**
 * 右侧栏宽度动效状态（R63：流式同步伸缩）。
 *
 * R62 曾把右栏改成绝对定位覆盖层、主对话用占位块撑住，靠两层 scaleX 做补间：
 * 右栏本身虽然不重排了，但主对话在动画期间不跟着变（展开时被右栏盖住、结束后
 * 突然变窄；收回时先突然变宽、右栏再缩回去），看起来就是两边各走各的、还会闪。
 *
 * 现在改成两边在同一次布局里一起变：
 * - 右栏始终留在 flex 流里，逐帧只改它自己的 width（rAF 直接写 DOM，不触发 React 重渲染）；
 * - 主对话是 `flex-1` 兄弟节点，右栏每窄 1px、主对话就在同一帧宽 1px，两者边界
 *   永远贴在一起，不存在覆盖、遮住或结束后再跳一下；
 * - 不再对右栏外框做 scaleX：外框就是真实宽度，圆角、边框、阴影都不会被横向压扁；
 * - 右栏里的顶栏、加载态、文档正文、仓库列表全部随外框逐帧流式重排，没有裁切、
 *   没有拉伸、也没有落位时的第二次跳动；
 * - 仍保留 `deferHeavyMs` 把 docx/xlsx 重解析推迟到展开动画之后，避免和展开抢主线程。
 */
export interface PanelSlide {
  /** 起始宽度（逻辑 px，用于首帧与连续打断时的接续） */
  startWidth: number;
  /** 目标宽度（逻辑 px） */
  endWidth: number;
  /** 递增序号：用于丢弃被新动画打断的旧回调 */
  seq: number;
}

function prefersReducedMotion(): boolean {
  return (
    typeof window !== 'undefined' &&
    typeof window.matchMedia === 'function' &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches
  );
}

/** 解析 cubic-bezier(x1,y1,x2,y2) 为 (t)=>eased；逐帧写宽度需要自己算缓动 */
function parseCubicBezier(value: string): (t: number) => number {
  const matched = value.match(/cubic-bezier\(([^)]+)\)/)?.[1];
  const points = matched ? matched.split(',').map((part) => Number.parseFloat(part.trim())) : [];
  if (points.length !== 4 || points.some((n) => !Number.isFinite(n))) return (t) => t;
  const x1 = points[0] as number;
  const y1 = points[1] as number;
  const x2 = points[2] as number;
  const y2 = points[3] as number;
  const cx = 3 * x1;
  const bx = 3 * (x2 - x1) - cx;
  const ax = 1 - cx - bx;
  const cy = 3 * y1;
  const by = 3 * (y2 - y1) - cy;
  const ay = 1 - cy - by;
  const sampleX = (t: number) => ((ax * t + bx) * t + cx) * t;
  const sampleY = (t: number) => ((ay * t + by) * t + cy) * t;
  const sampleDX = (t: number) => (3 * ax * t + 2 * bx) * t + cx;
  return (input) => {
    if (input <= 0) return 0;
    if (input >= 1) return 1;
    let t = input;
    for (let i = 0; i < 8; i += 1) {
      const delta = sampleX(t) - input;
      if (Math.abs(delta) < 1e-6) break;
      const slope = sampleDX(t);
      if (Math.abs(slope) < 1e-6) break;
      t -= delta / slope;
    }
    t = Math.min(1, Math.max(0, t));
    return sampleY(t);
  };
}

const easeSlide = parseCubicBezier(PREVIEW_SLIDE_EASING);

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
  const rafRef = useRef<number | null>(null);
  const seqRef = useRef(0);
  const [slide, setSlide] = useState<PanelSlide | null>(null);
  const slideRef = useRef<PanelSlide | null>(null);
  const prevLayoutKeyRef = useRef(layoutKey);
  const liveWidthRef = useRef(PREVIEW_REST_WIDTH);
  slideRef.current = slide;

  const cancelFrame = useCallback(() => {
    if (rafRef.current !== null) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
  }, []);

  const finishSlide = useCallback((seq: number, endWidth: number) => {
    if (seqRef.current !== seq) return;
    const el = asideRef.current;
    if (el) el.style.width = `${endWidth}px`;
    liveWidthRef.current = endWidth;
    // 右栏落回普通 flex 宽度：与动画最后一帧的数值完全一致，收尾不会二次跳动
    setSlide(null);
  }, []);

  /** 目标宽度变化：从当前真实宽度出发，算出起点与终点 */
  useLayoutEffect(() => {
    if (!active) {
      seqRef.current += 1;
      cancelFrame();
      setSlide(null);
      liveWidthRef.current = PREVIEW_REST_WIDTH;
      prevLayoutKeyRef.current = layoutKey;
      return;
    }

    const layoutChanged = prevLayoutKeyRef.current !== layoutKey;
    prevLayoutKeyRef.current = layoutKey;
    const currentSlide = slideRef.current;

    if (layoutChanged || typeof window === 'undefined') {
      seqRef.current += 1;
      cancelFrame();
      setSlide(null);
      liveWidthRef.current = targetWidth;
      return;
    }

    if (!currentSlide && Math.abs(liveWidthRef.current - targetWidth) < 0.5) return;

    // 连续快点切档 / 展开途中按 Esc：从右栏当前真实宽度接续，不跳回起点
    let fromWidth = liveWidthRef.current;
    if (currentSlide) {
      const el = asideRef.current;
      const computed = el ? Number.parseFloat(getComputedStyle(el).width) : Number.NaN;
      fromWidth = Number.isFinite(computed) ? computed : currentSlide.endWidth;
      liveWidthRef.current = fromWidth;
    }

    if (Math.abs(targetWidth - fromWidth) < 0.5) {
      seqRef.current += 1;
      cancelFrame();
      const el = asideRef.current;
      if (el) el.style.width = `${targetWidth}px`;
      liveWidthRef.current = targetWidth;
      setSlide(null);
      return;
    }

    const seq = seqRef.current + 1;
    seqRef.current = seq;
    cancelFrame();

    setSlide({
      startWidth: fromWidth,
      endWidth: targetWidth,
      seq,
    });
  }, [active, targetWidth, layoutKey, cancelFrame]);

  /** 逐帧把右栏真实宽度从起点推到终点；主对话在同一帧随 flex 布局一起伸缩 */
  useLayoutEffect(() => {
    if (!slide) return;
    const el = asideRef.current;
    if (!el) {
      finishSlide(slide.seq, slide.endWidth);
      return;
    }
    const raf = typeof window !== 'undefined' ? window.requestAnimationFrame : undefined;
    if (prefersReducedMotion() || typeof raf !== 'function') {
      finishSlide(slide.seq, slide.endWidth);
      return;
    }

    let cancelled = false;
    let startedAt: number | null = null;
    const applyWidth = (width: number) => {
      el.style.width = `${width}px`;
      liveWidthRef.current = width;
    };
    applyWidth(slide.startWidth);

    const step = (now: number) => {
      if (cancelled) return;
      if (startedAt === null) startedAt = now;
      const progress = Math.min(1, Math.max(0, (now - startedAt) / PREVIEW_SLIDE_MS));
      const eased = easeSlide(progress);
      const width = slide.startWidth + (slide.endWidth - slide.startWidth) * eased;
      applyWidth(width);
      if (progress >= 1) {
        rafRef.current = null;
        finishSlide(slide.seq, slide.endWidth);
        return;
      }
      rafRef.current = raf(step);
    };
    rafRef.current = raf(step);

    return () => {
      cancelled = true;
      if (rafRef.current !== null) {
        cancelAnimationFrame(rafRef.current);
        rafRef.current = null;
      }
    };
  }, [slide, finishSlide]);

  useLayoutEffect(
    () => () => {
      seqRef.current += 1;
      cancelFrame();
    },
    [cancelFrame],
  );

  return { asideRef, slide, isSliding: slide !== null };
}