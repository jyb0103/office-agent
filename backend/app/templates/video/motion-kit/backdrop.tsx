/**
 * motion-kit/backdrop.tsx — 全片统一背景与装饰层
 *
 * Backdrop 支持动态光球、透视网格、漂浮粒子，颜色/数量/速度全部由 props 驱动；
 * OrbitRings 与 Sweep 是可选的环形/旋转光束装饰，时长和配色不写死。
 */
import React from 'react';
import { AbsoluteFill, random, useCurrentFrame } from 'remotion';
import { MotionTheme, resolveTheme, withAlpha } from './theme';

export type BackdropOrb = {
  x: number;
  y: number;
  size: number;
  color?: string;
  alpha?: number;
  driftX?: number;
  driftY?: number;
  speed?: number;
};

export type BackdropProps = {
  theme: MotionTheme;
  particles?: number;
  grid?: boolean;
  glow?: 'split' | 'left' | 'right' | 'center' | 'none';
  orbs?: BackdropOrb[];
  perspectiveGrid?: boolean;
  particleSpeed?: number;
  vignette?: boolean;
};

const defaultOrbs = (theme: ReturnType<typeof resolveTheme>): BackdropOrb[] => [
  { x: 10, y: 8, size: 900, color: theme.accent2, alpha: 0.24, driftX: 55, driftY: 36, speed: 0.011 },
  { x: 92, y: 18, size: 780, color: theme.accent, alpha: 0.16, driftX: 46, driftY: 42, speed: 0.013 },
  { x: 62, y: 96, size: 980, color: theme.palette[2] || theme.accent2, alpha: 0.14, driftX: 64, driftY: 30, speed: 0.009 },
  { x: 20, y: 72, size: 620, color: theme.palette[1] || theme.accent, alpha: 0.11, driftX: 40, driftY: 50, speed: 0.015 },
];

/** 统一背景：渐变底 + 动态光球 + 细网格/透视地面 + 漂浮粒子 + 暗角。 */
export const Backdrop: React.FC<BackdropProps> = ({
  theme,
  particles = 18,
  grid = true,
  glow = 'split',
  orbs,
  perspectiveGrid = false,
  particleSpeed = 1,
  vignette = true,
}) => {
  const frame = useCurrentFrame();
  const T = resolveTheme(theme);
  const glows: string[] = [];
  if (glow === 'split' || glow === 'left') {
    glows.push(`radial-gradient(circle at 18% 22%, ${withAlpha(T.accent, 0.22)} 0%, transparent 38%)`);
  }
  if (glow === 'split' || glow === 'right') {
    glows.push(`radial-gradient(circle at 82% 78%, ${withAlpha(T.accent2, 0.20)} 0%, transparent 42%)`);
  }
  if (glow === 'center') {
    glows.push(`radial-gradient(circle at 50% 46%, ${withAlpha(T.accent, 0.20)} 0%, transparent 46%)`);
  }
  const orbList = orbs && orbs.length ? orbs : defaultOrbs(T);
  const dots = Array.from({ length: Math.max(0, Math.min(64, particles)) }, (_, i) => {
    const baseX = random(`mk-x-${i}`) * 100;
    const baseY = random(`mk-y-${i}`) * 100;
    const size = 1.6 + random(`mk-s-${i}`) * 3;
    const speed = (0.006 + random(`mk-v-${i}`) * 0.01) * particleSpeed;
    const phase = random(`mk-p-${i}`) * Math.PI * 2;
    const drift = ((frame * speed) % 100 + 100) % 100;
    const top = ((baseY - drift) % 100 + 100) % 100;
    const twinkle = 0.55 + 0.45 * Math.sin(frame * 0.045 + phase);
    const color = i % 7 === 0 ? T.warn : i % 5 === 0 ? T.palette[2] || T.accent2 : T.accent;
    return {
      left: `${baseX.toFixed(2)}%`,
      top: `${top.toFixed(2)}%`,
      size,
      alpha: (0.12 + random(`mk-a-${i}`) * 0.26) * twinkle,
      color,
    };
  });
  return (
    <AbsoluteFill
      style={{
        background: `linear-gradient(135deg, ${T.bg} 0%, ${T.bg2} 100%)`,
        fontFamily: T.font,
        overflow: 'hidden',
      }}
    >
      {glows.map((bg, idx) => (
        <AbsoluteFill key={`glow-${idx}`} style={{ backgroundImage: bg }} />
      ))}
      {orbList.map((orb, idx) => {
        const size = Math.max(120, orb.size);
        const dx = Math.sin(frame * (orb.speed || 0.01) + idx * 1.7) * (orb.driftX ?? 36);
        const dy = Math.cos(frame * (orb.speed || 0.01) * 0.8 + idx) * (orb.driftY ?? 28);
        const color = orb.color || (idx % 2 === 0 ? T.accent2 : T.accent);
        const alpha = orb.alpha ?? 0.16;
        return (
          <div
            key={`orb-${idx}`}
            style={{
              position: 'absolute',
              left: `${orb.x}%`,
              top: `${orb.y}%`,
              width: size,
              height: size,
              marginLeft: -size / 2,
              marginTop: -size / 2,
              transform: `translate(${dx.toFixed(2)}px, ${dy.toFixed(2)}px)`,
              background: `radial-gradient(circle, ${withAlpha(color, alpha)} 0%, ${withAlpha(color, alpha * 0.32)} 38%, transparent 70%)`,
              pointerEvents: 'none',
            }}
          />
        );
      })}
      {grid && !perspectiveGrid ? (
        <AbsoluteFill
          style={{
            backgroundImage: `radial-gradient(${withAlpha(T.ink, 0.12)} 1px, transparent 1.2px)`,
            backgroundSize: '46px 46px',
            opacity: 0.4,
          }}
        />
      ) : null}
      {perspectiveGrid ? (
        <div
          style={{
            position: 'absolute',
            left: '-25%',
            right: '-25%',
            bottom: '-42%',
            height: '92%',
            transform: 'perspective(900px) rotateX(64deg)',
            transformOrigin: '50% 100%',
            backgroundImage: `linear-gradient(${withAlpha(T.accent2, 0.17)} 1px, transparent 1px), linear-gradient(90deg, ${withAlpha(T.accent2, 0.17)} 1px, transparent 1px)`,
            backgroundSize: '86px 86px',
            backgroundPosition: `0px ${(frame * 0.5) % 86}px`,
            maskImage: 'linear-gradient(to top, rgba(0,0,0,0.95) 0%, rgba(0,0,0,0.25) 55%, rgba(0,0,0,0) 100%)',
            WebkitMaskImage: 'linear-gradient(to top, rgba(0,0,0,0.95) 0%, rgba(0,0,0,0.25) 55%, rgba(0,0,0,0) 100%)',
            opacity: 0.55,
          }}
        />
      ) : null}
      {dots.map((dot, idx) => (
        <div
          key={`dot-${idx}`}
          style={{
            position: 'absolute',
            left: dot.left,
            top: dot.top,
            width: dot.size,
            height: dot.size,
            borderRadius: '50%',
            background: dot.color,
            opacity: Math.min(0.82, dot.alpha),
            boxShadow: `0 0 ${dot.size * 4}px ${withAlpha(dot.color, 0.45)}`,
          }}
        />
      ))}
      {vignette ? (
        <AbsoluteFill
          style={{
            background: 'radial-gradient(ellipse at 50% 46%, transparent 46%, rgba(0, 0, 0, 0.48) 100%)',
          }}
        />
      ) : null}
    </AbsoluteFill>
  );
};

export type OrbitRingConfig = {
  radius: number;
  width?: number;
  dash?: string;
  opacity?: number;
  reverse?: boolean;
  accent?: boolean;
};

export type OrbitRingsProps = {
  theme: MotionTheme;
  size?: number;
  rings?: OrbitRingConfig[];
  speed?: number;
  style?: React.CSSProperties;
};

/** 旋转装饰环（可用于片尾/主视觉背景）：环数量、虚线、速度均由 props 配置。 */
export const OrbitRings: React.FC<OrbitRingsProps> = ({
  theme,
  size = 900,
  rings,
  speed = 1,
  style,
}) => {
  const frame = useCurrentFrame();
  const T = resolveTheme(theme);
  const list: OrbitRingConfig[] =
    rings && rings.length
      ? rings
      : [
          { radius: 0.48, dash: '310 110 70 220', width: 3, opacity: 0.75, accent: true },
          { radius: 0.6, dash: '6 15', width: 1.4, opacity: 0.35, reverse: true },
          { radius: 0.72, dash: '150 90', width: 1.6, opacity: 0.26, reverse: true },
        ];
  // radius <= 1 视为相对 size 的比例；> 1 视为绝对像素
  const px = (r: number): number => (r <= 2 ? (r * size) / 2 : r);
  const rotate = frame * 0.18 * speed;
  return (
    <div
      style={{
        position: 'absolute',
        left: '50%',
        top: '50%',
        width: size,
        height: size,
        marginLeft: -size / 2,
        marginTop: -size / 2,
        pointerEvents: 'none',
        ...style,
      }}
    >
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} style={{ width: '100%', height: '100%', overflow: 'visible' }}>
        {list.map((ring, idx) => {
          const radius = px(ring.radius);
          const colorA = ring.accent ? T.accent : T.accent2;
          const dir = ring.reverse ? -1 : 1;
          const angle = rotate * dir * (1 + idx * 0.15);
          return (
            <g key={idx} transform={`rotate(${angle.toFixed(2)} ${size / 2} ${size / 2})`}>
              <circle
                cx={size / 2}
                cy={size / 2}
                r={radius}
                fill="none"
                stroke={ring.accent ? colorA : withAlpha(T.accent2, ring.opacity ?? 0.3)}
                strokeWidth={ring.width ?? 2}
                strokeDasharray={ring.dash}
                strokeLinecap="round"
                opacity={ring.opacity ?? 0.7}
              />
              {ring.accent ? (
                <>
                  <circle cx={size / 2 + radius} cy={size / 2} r={5} fill={T.accent} />
                  <circle cx={size / 2 - radius} cy={size / 2} r={3.5} fill={T.palette[2] || T.accent2} />
                </>
              ) : null}
            </g>
          );
        })}
      </svg>
    </div>
  );
};

export type SweepProps = {
  theme: MotionTheme;
  speed?: number;
  opacity?: number;
  style?: React.CSSProperties;
};

/** 旋转光束：用于开场/片尾主视觉背景，速度与透明度可调。 */
export const Sweep: React.FC<SweepProps> = ({ theme, speed = 1, opacity = 1, style }) => {
  const frame = useCurrentFrame();
  const T = resolveTheme(theme);
  const angle = (frame * 0.22 * speed) % 360;
  return (
    <AbsoluteFill style={{ overflow: 'hidden', pointerEvents: 'none', opacity, ...style }}>
      <div
        style={{
          position: 'absolute',
          left: '-16%',
          top: '-22%',
          width: '132%',
          height: '144%',
          background: `conic-gradient(from ${angle.toFixed(2)}deg at 50% 50%, transparent 0deg, ${withAlpha(T.accent, 0.12)} 22deg, transparent 42deg, transparent 96deg, ${withAlpha(T.accent2, 0.10)} 126deg, transparent 148deg, transparent 214deg, ${withAlpha(T.warn, 0.07)} 242deg, transparent 268deg, transparent 318deg, ${withAlpha(T.accent2, 0.11)} 342deg, transparent 358deg)`,
          maskImage: 'radial-gradient(circle at 50% 50%, transparent 6%, rgba(0,0,0,0.92) 34%, transparent 72%)',
          WebkitMaskImage: 'radial-gradient(circle at 50% 50%, transparent 6%, rgba(0,0,0,0.92) 34%, transparent 72%)',
        }}
      />
    </AbsoluteFill>
  );
};