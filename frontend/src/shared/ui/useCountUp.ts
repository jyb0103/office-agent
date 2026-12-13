/**
 * 数字入场的「重算」效果：进入页面时 KPI 从 0 数到目标值。
 *
 * 为什么只在数字上做：技能页/审计页顶部的 42、0、3,980 是「这一屏的规模」，
 * 静止的数字读起来像贴图，滚一遍才知道它是实时算出来的——而且是免费的暗示：
 * 下面那一排卡片就是这些数字的来源。
 *
 * 三条约束：
 * - 只跑一次：目标值不变就不再重播，否则每次切 tab 都闪一遍；
 * - 目标值变了（切技能/插件、启停后重算）从当前值接着数，不回 0；
 * - `prefers-reduced-motion` 下直接给终值，不做任何动画。
 */
import { useEffect, useRef, useState } from 'react';

/** 720ms：短到不拖住阅读，长到能看出在「数」。 */
const DEFAULT_DURATION = 720;

export function useCountUp(target: number, duration = DEFAULT_DURATION): number {
  const [value, setValue] = useState(0);
  /** 动画中途被打断时，下一次从停下的地方接着数，不回 0。 */
  const latest = useRef(0);

  useEffect(() => {
    const safeTarget = Number.isFinite(target) ? target : 0;
    const reduce =
      typeof window !== 'undefined' &&
      window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;

    if (reduce) {
      latest.current = safeTarget;
      setValue(safeTarget);
      return;
    }

    const from = latest.current;
    const delta = safeTarget - from;
    if (delta === 0) {
      setValue(safeTarget);
      return;
    }

    const start = performance.now();
    let frame = 0;

    const tick = (now: number) => {
      const progress = Math.min(1, (now - start) / duration);
      // easeOutCubic：起手快、收尾稳，停在最终值上不弹
      const eased = 1 - Math.pow(1 - progress, 3);
      const next = from + delta * eased;
      latest.current = progress < 1 ? next : safeTarget;
      setValue(latest.current);
      if (progress < 1) frame = requestAnimationFrame(tick);
    };

    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [target, duration]);

  return value;
}
