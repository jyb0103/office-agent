import { useEffect, useState } from 'react';

/**
 * 自播放演示的时间轴。
 *
 * 组件不自己管「第几步」，只把 0..duration 的毫秒数摊开，各段文案/进度都从它算出来。
 * `playing` 为 false（还没滚到眼前、或用户关掉了动效）时直接返回 `duration`：
 * 画面就停在「全部完成」那一帧，不会停在半路，也不会是一片空白。
 */
export function useCycle(duration: number, playing: boolean, step = 80): number {
  const [elapsed, setElapsed] = useState(0);

  useEffect(() => {
    if (!playing) {
      setElapsed(0);
      return;
    }
    const timer = window.setInterval(() => {
      setElapsed((value) => (value + step >= duration ? 0 : value + step));
    }, step);
    return () => window.clearInterval(timer);
  }, [duration, playing, step]);

  return playing ? Math.min(elapsed, duration) : duration;
}

/** 把 0..1 裁进边界内，省得每个组件都写一遍 clamp。 */
export function clamp01(value: number): number {
  return Math.min(1, Math.max(0, value));
}

/** 某一段在总时间轴里的进度：start 之前是 0，start+dur 之后是 1。 */
export function progressOf(t: number, start: number, dur: number): number {
  return clamp01((t - start) / dur);
}

/**
 * 只跑一次的 0..1 进度：滚到眼前时把数字数一遍，数完就停住。
 * 和 useCycle 分开，是因为账本上的金额不该循环重数——那会像在跳价。
 */
export function useRamp(playing: boolean, duration = 1300, step = 60): number {
  const [ramp, setRamp] = useState(0);

  useEffect(() => {
    if (!playing) {
      setRamp(1);
      return;
    }
    let elapsed = 0;
    setRamp(0);
    const timer = window.setInterval(() => {
      elapsed += step;
      const next = Math.min(1, elapsed / duration);
      setRamp(next);
      if (next >= 1) window.clearInterval(timer);
    }, step);
    return () => window.clearInterval(timer);
  }, [playing, duration, step]);

  return ramp;
}