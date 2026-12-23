/**
 * motion-kit/hero.tsx — 开场/收尾主视觉锁合组件
 *
 * R115 级别的宣传片靠三件套压住气场：巨型描边水印字、渐变主标题、分层副标/标语/赛道胶囊。
 * 这里把它抽成 props 驱动的 `Watermark` 与 `HeroLockup`，不绑定任何赛事/品牌文案；
 * 颜色、字号、标签、CTA 与备注全由调用方传入，文字只做一次性淡入上浮。
 */
import React from 'react';
import { useCurrentFrame } from 'remotion';
import { OrbitRings, Sweep } from './backdrop';
import { Icon, IconName } from './icons';
import { clamp01, easeOutExpo, mix, ramp } from './motion';
import { GradText, Reveal } from './primitives';
import { MotionTheme, resolveTheme, withAlpha } from './theme';

export type WatermarkProps = {
  theme: MotionTheme;
  text: string;
  size?: number;
  color?: string;
  opacity?: number;
  strokeWidth?: number;
  delay?: number;
  style?: React.CSSProperties;
};

/** 巨型描边水印字：放在主视觉背后，只做极轻缩放淡入，不参与文字动效抖动。 */
export const Watermark: React.FC<WatermarkProps> = ({
  theme,
  text,
  size = 570,
  color,
  opacity = 0.1,
  strokeWidth = 2,
  delay = 0,
  style,
}) => {
  const frame = useCurrentFrame();
  const T = resolveTheme(theme);
  const p = ramp(frame, delay, 28, easeOutExpo);
  return (
    <div
      aria-hidden
      style={{
        position: 'absolute',
        left: 0,
        right: 0,
        top: 0,
        textAlign: 'center',
        fontFamily: T.fontNum,
        fontSize: size,
        lineHeight: 1,
        fontWeight: 900,
        letterSpacing: -Math.max(2, Math.round(size * 0.02)),
        color: 'transparent',
        WebkitTextStroke: `${strokeWidth}px ${withAlpha(color || T.accent, opacity)}`,
        opacity: p,
        transform: `scale(${mix(1.08, 1, p).toFixed(4)})`,
        userSelect: 'none',
        pointerEvents: 'none',
        whiteSpace: 'nowrap',
        ...style,
      }}
    >
      {text}
    </div>
  );
};

export type HeroChip = {
  label: string;
  count?: string;
  unit?: string;
  accent?: string;
};

export type HeroLockupProps = {
  theme: MotionTheme;
  /** 顶部大字距小标，如品牌英文名 */
  eyebrow?: string;
  /** 胶囊标签，如“2026 · 第九届” */
  pill?: string;
  /** 主视觉大标题（2–5 个汉字最佳，过长请降 titleSize） */
  title: string;
  /** 标题下说明行 */
  subtitle?: string;
  /** 渐变标语 */
  slogan?: string;
  /** 标语渐变色，默认暖金→白→主题色 */
  sloganColors?: string[];
  /** 标题背后的巨型描边水印字 */
  watermark?: string;
  watermarkSize?: number;
  /** 底部赛道/分类胶囊；可带 count/unit 展示数量 */
  chips?: HeroChip[];
  /** 主行动按钮文字 */
  cta?: string;
  /** 按钮内的详情文字，如网址 */
  ctaDetail?: string;
  /** 按钮左侧图标 */
  ctaIcon?: IconName;
  /** 按钮下方补充说明 */
  note?: string;
  /** 更小的补充行 */
  notes?: string[];
  titleSize?: number;
  sloganSize?: number;
  subtitleSize?: number;
  showRings?: boolean;
  showSweep?: boolean;
  /** 紧凑模式：减少上下留白，适合放在非全屏区域 */
  compact?: boolean;
  delay?: number;
  style?: React.CSSProperties;
};

/** 标题过长时自动收缩：CJK 按 1em、ASCII 按 0.62em 估算，保证在 1920 画幅里不横向裁切。 */
const fitHeroTitleSize = (text: string, requested: number): number => {
  let units = 0;
  for (const ch of text) {
    if (/\s/.test(ch)) units += 0.36;
    else if (/[\u2E80-\u9FFF\uF900-\uFAFF\uFF00-\uFFEF]/.test(ch)) units += 1.06;
    else units += 0.62;
  }
  return Math.max(48, Math.min(requested, Math.floor(1800 / Math.max(1, units))));
};

/** 开场/片尾主视觉：水印 + 旋转轨道 + 光束 + 主标题 + 标语 + 胶囊/CTA 分层入场。 */
export const HeroLockup: React.FC<HeroLockupProps> = ({
  theme,
  eyebrow,
  pill,
  title,
  subtitle,
  slogan,
  sloganColors,
  watermark,
  watermarkSize = 570,
  chips,
  cta,
  ctaDetail,
  ctaIcon = 'globe',
  note,
  notes,
  titleSize = 286,
  sloganSize = 60,
  subtitleSize = 34,
  showRings = true,
  showSweep = true,
  compact = false,
  delay = 0,
  style,
}) => {
  const frame = useCurrentFrame();
  const T = resolveTheme(theme);
  const fittedTitleSize = fitHeroTitleSize(title, titleSize);
  const local = frame - delay;
  const titleP = ramp(local, 6, 22, easeOutExpo);
  const sloganP = ramp(local, 30, 16);
  const subtitleP = ramp(local, 38, 15);
  const ctaP = ramp(local, 46, 16, easeOutExpo);
  const noteP = ramp(local, 56, 14);
  const chipP = ramp(local, 60, 16);
  const pulse = 1 + 0.012 * Math.sin(frame * 0.12);
  const shine = ((local * 0.010) % 1.4) - 0.2;
  const titleGrad = `linear-gradient(112deg, #FFFFFF 6%, #E4F7FF 28%, ${T.accent} 56%, ${T.accent2} 82%, ${T.palette[2] || T.accent2} 100%)`;
  const sloganGrad = sloganColors && sloganColors.length ? sloganColors : ['#FFD36E', '#FFFFFF', '#7FE9FF'];
  const chipList = chips || [];
  const noteList = notes || [];
  const lineW = ramp(local, 32, 22) * 96;

  return (
    <div
      style={{
        position: 'relative',
        width: '100%',
        height: '100%',
        overflow: 'hidden',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
        textAlign: 'center',
        fontFamily: T.font,
        color: T.ink,
        boxSizing: 'border-box',
        padding: compact ? '24px 0' : '46px 0 38px',
        ...style,
      }}
    >
      {showSweep ? <Sweep theme={T} speed={0.85} opacity={0.82} /> : null}
      {showRings ? (
        <OrbitRings theme={T} size={Math.min(1260, Math.max(840, Math.round(fittedTitleSize * 3.4)))} style={{ top: '43%', opacity: 0.7 }} />
      ) : null}
      {watermark ? (
        <Watermark
          theme={T}
          text={watermark}
          size={watermarkSize}
          color={T.accent}
          opacity={0.1}
          delay={delay + 4}
          style={{ top: compact ? -8 : 2 }}
        />
      ) : null}
      <div
        aria-hidden
        style={{
          position: 'absolute',
          left: '20%',
          right: '20%',
          top: '22%',
          height: '48%',
          background: `radial-gradient(ellipse, ${withAlpha(T.accent, 0.18)} 0%, ${withAlpha(T.accent2, 0.08)} 44%, transparent 72%)`,
          pointerEvents: 'none',
        }}
      />

      <div style={{ position: 'relative', zIndex: 3, display: 'flex', flexDirection: 'column', alignItems: 'center', width: '100%' }}>
        {eyebrow ? (
          <div
            style={{
              opacity: ramp(local, 0, 12),
              fontFamily: T.fontNum,
              fontSize: compact ? 19 : 22,
              fontWeight: 700,
              letterSpacing: 9,
              color: withAlpha(T.accent, 0.64),
              textTransform: 'uppercase',
            }}
          >
            {eyebrow}
          </div>
        ) : null}

        {pill ? (
          <Reveal delay={delay + 4} rise={14} duration={12} style={{ marginTop: eyebrow ? 18 : 0 }}>
            <div
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 12,
                padding: compact ? '8px 20px' : '10px 24px',
                borderRadius: 999,
                border: `1px solid ${withAlpha(T.accent, 0.4)}`,
                background: withAlpha(T.surface2, 0.62),
                boxShadow: `0 0 34px ${withAlpha(T.accent, 0.13)}`,
                fontSize: compact ? 21 : 24,
                fontWeight: 700,
                letterSpacing: 2.4,
                color: T.ink,
              }}
            >
              <span style={{ width: 8, height: 8, borderRadius: '50%', background: T.accent, boxShadow: `0 0 12px ${T.accent}` }} />
              {pill}
            </div>
          </Reveal>
        ) : null}

        <div
          style={{
            marginTop: pill ? (compact ? 20 : 30) : eyebrow ? 24 : 0,
            fontSize: fittedTitleSize,
            lineHeight: 0.98,
            fontWeight: 900,
            letterSpacing: Math.max(2, Math.round(fittedTitleSize * 0.055)),
            paddingLeft: Math.max(2, Math.round(fittedTitleSize * 0.055)),
            opacity: titleP,
            transform: `translateY(${((1 - titleP) * 24).toFixed(2)}px) scale(${(mix(0.88, 1, titleP) * (1 + 0.003 * Math.sin(frame * 0.09))).toFixed(4)})`,
            whiteSpace: 'nowrap',
          }}
        >
          <span
            style={{
              display: 'inline-block',
              backgroundImage: titleGrad,
              WebkitBackgroundClip: 'text',
              backgroundClip: 'text',
              color: 'transparent',
              paddingRight: '0.05em',
              filter: `drop-shadow(0 0 34px ${withAlpha(T.accent, 0.18)})`,
            }}
          >
            {title}
          </span>
        </div>

        {slogan ? (
          <div
            style={{
              marginTop: Math.round(fittedTitleSize * 0.05),
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              gap: 24,
              opacity: sloganP,
              transform: `translateY(${((1 - sloganP) * 18).toFixed(2)}px)`,
            }}
          >
            <div style={{ width: lineW, height: 1.5, background: `linear-gradient(90deg, transparent, ${withAlpha(T.warn, 0.65)})` }} />
            <GradText
              theme={T}
              colors={sloganGrad}
              style={{ fontSize: sloganSize, fontWeight: 900, letterSpacing: Math.max(2, Math.round(sloganSize * 0.13)), lineHeight: 1.2, whiteSpace: 'nowrap' }}
            >
              {slogan}
            </GradText>
            <div style={{ width: lineW, height: 1.5, background: `linear-gradient(90deg, ${withAlpha(T.accent, 0.65)}, transparent)` }} />
          </div>
        ) : null}

        {subtitle ? (
          <div
            style={{
              marginTop: slogan ? 18 : 26,
              fontSize: subtitleSize,
              fontWeight: 600,
              letterSpacing: 3.5,
              color: T.ink,
              opacity: subtitleP,
              transform: `translateY(${((1 - subtitleP) * 16).toFixed(2)}px)`,
              whiteSpace: 'nowrap',
            }}
          >
            {subtitle}
          </div>
        ) : null}

        {cta ? (
          <div
            style={{
              marginTop: 44,
              opacity: ctaP,
              transform: `translateY(${((1 - ctaP) * 20).toFixed(2)}px) scale(${(mix(0.9, 1, ctaP) * pulse).toFixed(4)})`,
            }}
          >
            <div
              style={{
                position: 'relative',
                overflow: 'hidden',
                height: 94,
                padding: ctaDetail ? '0 26px 0 24px' : '0 30px 0 24px',
                borderRadius: 999,
                display: 'inline-flex',
                alignItems: 'center',
                gap: 18,
                background: `linear-gradient(120deg, ${T.accent} 0%, ${T.accent2} 58%, ${T.palette[2] || T.accent2} 100%)`,
                boxShadow: `0 22px 62px ${withAlpha(T.accent2, 0.36)}, 0 0 44px ${withAlpha(T.accent, 0.24)}, inset 0 1px 0 rgba(255, 255, 255, 0.45)`,
                color: T.bg,
                maxWidth: 1480,
              }}
            >
              <div
                style={{
                  width: 56,
                  height: 56,
                  borderRadius: '50%',
                  background: withAlpha(T.bg, 0.16),
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  flexShrink: 0,
                }}
              >
                <Icon name={ctaIcon} size={31} color={T.bg} strokeWidth={2.4} />
              </div>
              <span style={{ fontSize: 31, fontWeight: 800, letterSpacing: 1.4, opacity: 0.86, whiteSpace: 'nowrap' }}>{cta}</span>
              {ctaDetail ? (
                <>
                  <span style={{ width: 1.5, height: 30, background: withAlpha(T.bg, 0.28), flexShrink: 0 }} />
                  <span style={{ fontFamily: T.fontNum, fontSize: 36, fontWeight: 800, letterSpacing: 0.4, whiteSpace: 'nowrap' }}>{ctaDetail}</span>
                </>
              ) : null}
              <div
                style={{
                  width: 52,
                  height: 52,
                  borderRadius: '50%',
                  background: T.bg,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  flexShrink: 0,
                }}
              >
                <Icon name="arrowRight" size={26} color={T.accent} strokeWidth={2.7} />
              </div>
              <div
                aria-hidden
                style={{
                  position: 'absolute',
                  top: 0,
                  bottom: 0,
                  left: 0,
                  width: '34%',
                  transform: `translateX(${mix(-120, 300, clamp01(shine)).toFixed(2)}%) skewX(-18deg)`,
                  background: 'linear-gradient(90deg, transparent, rgba(255,255,255,0.36), transparent)',
                  pointerEvents: 'none',
                }}
              />
            </div>
          </div>
        ) : null}

        {note ? (
          <div
            style={{
              marginTop: 26,
              fontSize: 24,
              color: T.muted,
              letterSpacing: 1.6,
              opacity: noteP,
              transform: `translateY(${((1 - noteP) * 12).toFixed(2)}px)`,
            }}
          >
            {note}
          </div>
        ) : null}

        {chipList.length ? (
          <div
            style={{
              marginTop: note ? 34 : cta ? 36 : 40,
              display: 'flex',
              flexWrap: 'wrap',
              justifyContent: 'center',
              gap: 18,
              opacity: chipP,
              transform: `translateY(${((1 - chipP) * 14).toFixed(2)}px)`,
            }}
          >
            {chipList.map((chip, idx) => {
              const hot = chip.accent || T.palette[idx % T.palette.length] || T.accent;
              return (
                <div
                  key={idx}
                  style={{
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: 12,
                    padding: chips && chips.some((c) => c.count) ? '11px 22px' : '9px 20px',
                    borderRadius: 18,
                    background: `linear-gradient(160deg, ${withAlpha(T.surface, 0.86)}, ${withAlpha(T.surface2, 0.9)})`,
                    border: `1px solid ${withAlpha(hot, 0.34)}`,
                    boxShadow: `0 12px 32px rgba(0,0,0,0.22), 0 0 24px ${withAlpha(hot, 0.10)}`,
                    color: T.ink,
                    fontSize: 25,
                    fontWeight: 700,
                    letterSpacing: 1,
                    whiteSpace: 'nowrap',
                  }}
                >
                  <span style={{ width: 8, height: 8, borderRadius: '50%', background: hot, boxShadow: `0 0 11px ${hot}` }} />
                  <span>{chip.label}</span>
                  {chip.count ? (
                    <>
                      <span style={{ fontFamily: T.fontNum, fontSize: 24, fontWeight: 800, color: hot }}>{chip.count}</span>
                      {chip.unit ? <span style={{ fontSize: 18, color: T.muted, marginLeft: -4 }}>{chip.unit}</span> : null}
                    </>
                  ) : null}
                </div>
              );
            })}
          </div>
        ) : null}

        {noteList.length ? (
          <div
            style={{
              marginTop: 20,
              display: 'flex',
              flexDirection: 'column',
              alignItems: 'center',
              gap: 6,
              opacity: noteP,
              fontSize: 20,
              lineHeight: 1.45,
              color: withAlpha(T.muted, 0.88),
            }}
          >
            {noteList.map((line, idx) => (
              <div key={idx}>{line}</div>
            ))}
          </div>
        ) : null}
      </div>
    </div>
  );
};