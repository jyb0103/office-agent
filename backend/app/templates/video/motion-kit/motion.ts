/**
 * motion-kit/motion.ts — 时间、缓动与场景时钟工具
 *
 * 只做数值计算与读取 Remotion 帧时钟；文字动画统一使用 clamp 的一次性缓动，
 * 不提供 spring/回弹类缓动，避免标题弹跳与持续抖动。
 */
import { useCurrentFrame, useVideoConfig } from 'remotion';

export const clamp01 = (v: number): number => Math.max(0, Math.min(1, v));

export const easeOutCubic = (v: number): number => 1 - Math.pow(1 - clamp01(v), 3);

export const easeOutExpo = (v: number): number => {
  const t = clamp01(v);
  return t >= 1 ? 1 : 1 - Math.pow(2, -10 * t);
};

export const easeInOutCubic = (v: number): number => {
  const t = clamp01(v);
  return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
};

export const easeOutQuad = (v: number): number => 1 - Math.pow(1 - clamp01(v), 2);

export const ramp = (
  frame: number,
  start: number,
  duration: number,
  ease: (v: number) => number = easeOutCubic,
): number => ease((frame - start) / Math.max(0.001, duration));

export const linRamp = (frame: number, start: number, duration: number): number =>
  clamp01((frame - start) / Math.max(0.001, duration));

export const mix = (a: number, b: number, t: number): number => a + (b - a) * clamp01(t);

export const wave = (frame: number, periodFrames: number, phase = 0): number =>
  0.5 + 0.5 * Math.sin((frame / Math.max(0.001, periodFrames) + phase) * Math.PI * 2);

export type SceneClock = {
  frame: number;
  fps: number;
  seconds: number;
  durationInFrames: number;
};

export const useSceneClock = (): SceneClock => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();
  return {
    frame,
    fps: Math.max(1, fps || 30),
    seconds: frame / Math.max(1, fps || 30),
    durationInFrames: Math.max(1, durationInFrames || 1),
  };
};