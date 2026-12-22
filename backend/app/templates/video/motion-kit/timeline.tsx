/**
 * motion-kit/timeline.tsx — 多场景时间线（R120）
 *
 * 解决两个实测问题：
 * 1. 相邻 <Sequence> 首尾不重叠时，各场自己淡出到 0 再淡入，转场会露出全黑空帧；
 * 2. 每场都要手算 from / duration / fade 很啰嗦，容易算错总帧数。
 *
 * SceneTrack 让相邻场景重叠 `fade` 帧：前一场尾部与后一场头部同时叠加透明度，
 * 形成真正的交叉淡化；总时长由 `sceneTrackDuration` 统一给出。
 * 只改变场景透明度，不对文字做位移/缩放，符合文字稳定硬规则。
 */
import React from 'react';
import { AbsoluteFill, Sequence, useCurrentFrame } from 'remotion';
import { clamp01 } from './motion';

export type SceneSlot = {
  /** 场景组件，内部用 useCurrentFrame 做自己的节拍动画 */
  Component: React.FC;
  /** 该场景独占 + 转场重叠的总帧数（含首尾转场段） */
  duration: number;
  /** 可选的场景 id，仅用于 React key 与调试 */
  id?: string;
};

export type SceneTrackProps = {
  scenes: SceneSlot[];
  /** 相邻场景重叠帧数，默认 10 帧（24fps≈0.42s，30fps≈0.33s） */
  fade?: number;
  /** 整片底色；场景 Backdrop 透明时避免转场露底 */
  background?: string;
  style?: React.CSSProperties;
};

const _roundDuration = (value: number): number => Math.max(2, Math.round(Number(value) || 0));

/** 把相邻场景重叠 `fade` 帧后的总时长（用于 <Composition durationInFrames>） */
export const sceneTrackDuration = (scenes: SceneSlot[], fade = 10): number => {
  const list = Array.isArray(scenes) ? scenes : [];
  if (!list.length) return 1;
  const overlap = Math.max(0, Math.round(fade));
  const durations = list.map((item) => _roundDuration(item.duration));
  const safeOverlap = Math.min(overlap, ...durations.map((d) => Math.max(0, Math.floor(d / 3))));
  return Math.max(1, durations.reduce((sum, d) => sum + d, 0) - safeOverlap * (list.length - 1));
};

const SceneLayer: React.FC<{
  duration: number;
  fade: number;
  isFirst: boolean;
  isLast: boolean;
  children: React.ReactNode;
}> = ({ duration, fade, isFirst, isLast, children }) => {
  const frame = useCurrentFrame();
  const f = Math.max(1, fade);
  const inP = isFirst ? 1 : clamp01(frame / f);
  const outP = isLast ? 1 : clamp01((duration - frame) / f);
  return <AbsoluteFill style={{ opacity: Math.min(inP, outP) }}>{children}</AbsoluteFill>;
};

export const SceneTrack: React.FC<SceneTrackProps> = ({
  scenes,
  fade = 10,
  background,
  style,
}) => {
  const list = Array.isArray(scenes) ? scenes : [];
  const overlap = Math.max(0, Math.round(fade));
  const durations = list.map((item) => _roundDuration(item.duration));
  const safeOverlap = list.length > 1
    ? Math.min(overlap, ...durations.map((d) => Math.max(0, Math.floor(d / 3))))
    : 0;

  let cursor = 0;
  const slots = list.map((item, index) => {
    const duration = durations[index];
    const from = index === 0 ? 0 : cursor - safeOverlap;
    cursor = from + duration;
    return { item, index, duration, from };
  });

  return (
    <AbsoluteFill style={{ background, ...style }}>
      {slots.map(({ item, index, duration, from }) => {
        const Comp = item.Component;
        return (
          <Sequence key={item.id || `scene-${index}`} from={from} durationInFrames={duration}>
            <SceneLayer
              duration={duration}
              fade={safeOverlap}
              isFirst={index === 0}
              isLast={index === list.length - 1}
            >
              <Comp />
            </SceneLayer>
          </Sequence>
        );
      })}
    </AbsoluteFill>
  );
};