import { useEffect, useMemo, useState } from "react";
import {
  AbsoluteFill,
  Audio,
  Composition,
  Easing,
  Img,
  OffthreadVideo,
  Sequence,
  interpolate,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";

type AnyRec = Record<string, any>;

type Spec = {
  id?: string;
  template?: string;
  title: string;
  subtitle?: string;
  brand?: string;
  width: number;
  height: number;
  fps: number;
  palette: {
    bg: string;
    bg2: string;
    fg: string;
    muted: string;
    accent: string;
    accent2: string;
    card: string;
    line: string;
    dark: boolean;
  };
  scenes: AnyRec[];
  audio?: string;
  transition?: string;
  style?: string;
  style_name?: string;
  style_font?: string;
  style_tokens?: AnyRec;
};

const SPEC: Spec = __SPEC__ as any;
const EASE_OUT = Easing.out(Easing.cubic);
const EASE_IN_OUT = Easing.inOut(Easing.cubic);
const TOKENS: AnyRec = SPEC.style_tokens || {};
const STYLE_ID = String(SPEC.style || "cinematic");

const TRANSITION_ALIASES: Record<string, string> = {
  fade: "fade",
  "淡入": "fade",
  "淡入淡出": "fade",
  zoom: "zoom",
  "缩放": "zoom",
  "推近": "zoom",
  punch: "zoom",
  "slide-left": "slide-left",
  "左滑": "slide-left",
  "slide-right": "slide-right",
  "右滑": "slide-right",
  "slide-up": "slide-up",
  "上滑": "slide-up",
  "slide-down": "slide-down",
  "下滑": "slide-down",
  "whip-left": "whip-left",
  "甩镜": "whip-left",
  "甩入": "whip-left",
  "whip-right": "whip-right",
  "wipe-left": "wipe-left",
  "擦除": "wipe-left",
  "wipe-up": "wipe-up",
  iris: "iris",
  "圆形": "iris",
  cut: "cut",
  "硬切": "cut",
  auto: "auto",
  flip: "flip",
  "翻转": "flip",
  "3d翻转": "flip",
  "page-turn": "flip",
  spin: "spin",
  "旋转": "spin",
  "旋转转场": "spin",
  "zoom-blur": "zoom-blur",
  "模糊穿越": "zoom-blur",
  "穿梭": "zoom-blur",
  warp: "zoom-blur",
  glitch: "glitch",
  "故障": "glitch",
  "故障闪切": "glitch",
  blinds: "blinds",
  "百叶窗": "blinds",
  flash: "flash",
  "闪白": "flash",
  "闪切": "flash",
  diagonal: "diagonal",
  "对角擦除": "diagonal",
  "斜切": "diagonal",
  "push-left": "push-left",
  "push-right": "push-right",
  "push-up": "push-up",
  "push-down": "push-down",
  "整屏左推": "push-left",
  "整屏右推": "push-right",
  "整屏上推": "push-up",
  "整屏下推": "push-down",
};

const COMPLEX_TRANSITIONS = new Set([
  "flip",
  "spin",
  "zoom-blur",
  "glitch",
  "blinds",
  "flash",
  "diagonal",
  "push-left",
  "push-right",
  "push-up",
  "push-down",
]);

const EXPRESSIVE_STYLES = new Set(["comic", "cyberpunk", "pixel", "motion"]);
const TEXT_HEAVY_TYPES = new Set(["point", "stat", "chart", "timeline", "compare", "quote"]);

function resolveTransition(scene: AnyRec, index: number, total: number): string {
  const raw = String(scene.transition || SPEC.transition || "auto").trim().toLowerCase();
  const mapped = TRANSITION_ALIASES[raw] || raw;
  if (mapped && mapped !== "auto" && mapped !== "random") return mapped;
  if (index === 0) return "fade";
  const type = String(scene.type || "point");
  const template = String(SPEC.template || "promo");
  const style = String(SPEC.style || "cinematic");
  // 默认转场走克制路线：淡入、轻推、轻滑、硬切为主。
  // 翻转/故障/模糊穿越等留给模型在情绪高潮处显式指定（由导演校验限量），
  // 不在默认池里循环炫技。
  if (template === "social") {
    if (type === "montage") return "cut";
    if (type === "cover" || type === "outro") return "fade";
    return index % 4 === 0 ? "zoom" : "slide-up";
  }
  if (template === "data") {
    if (type === "chart" || type === "stat") return "slide-up";
    if (type === "timeline") return "wipe-left";
    return "fade";
  }
  if (template === "story") {
    if (type === "image" || type === "video") return "zoom";
    return "fade";
  }
  if (template === "tutorial") return type === "quote" ? "fade" : "slide-left";
  // promo / 未知模板：按镜头语义给节奏，信息页稳定、画面页轻推、快剪用硬切/淡入
  if (type === "video" || type === "image") return "zoom";
  if (type === "montage") return EXPRESSIVE_STYLES.has(style) ? "slide-left" : "fade";
  if (type === "split") return "fade";
  if (type === "stat" || type === "chart" || type === "compare") return "slide-up";
  if (type === "point") return index % 2 === 0 ? "slide-up" : "fade";
  if (type === "quote") return "fade";
  return index >= total - 1 ? "fade" : "fade";
}

const FONT_STACKS: Record<string, string> = {
  sans: '"Microsoft YaHei", "PingFang SC", "Noto Sans SC", "Hiragino Sans GB", "Segoe UI", sans-serif',
  serif: '"Songti SC", "STSong", "Noto Serif SC", "SimSun", serif',
  kai: '"KaiTi", "STKaiti", "FangSong", "Kaiti SC", "SimSun", serif',
  mono: '"Consolas", "Courier New", "Microsoft YaHei", monospace',
  heavy: '"Microsoft YaHei", "PingFang SC", "Arial Black", "SimHei", sans-serif',
  rounded: '"Microsoft YaHei", "PingFang SC", "YouYuan", sans-serif',
};
const FONT = FONT_STACKS[String(SPEC.style_font || "sans")] || FONT_STACKS.sans;
const IS_ZH = /[\u4e00-\u9fff]/.test(String(SPEC.title || SPEC.subtitle || SPEC.brand || ""));
const MONTAGE_CROPS = ["50% 42%", "30% 36%", "72% 66%", "50% 76%", "34% 68%", "66% 32%"];

const CLAMP = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;

const SCENE_SECONDS: Record<string, number> = {
  cover: 4.2,
  point: 5.2,
  stat: 4.6,
  chart: 6.2,
  image: 4.8,
  video: 5.2,
  compare: 5.4,
  timeline: 6.4,
  quote: 4.8,
  montage: 8.4,
  split: 6.0,
  outro: 4.2,
};

const pad2 = (value: number) => String(value).padStart(2, "0");

const numOf = (value: any): number => {
  if (typeof value === "number" && Number.isFinite(value)) return value;
  const cleaned = String(value ?? "").replace(/[,\s，]/g, "");
  const match = cleaned.match(/-?\d+(\.\d+)?/);
  return match ? Number(match[0]) : 0;
};

const alpha = (hex: string, a: number): string => {
  const raw = String(hex || "#ffffff").replace("#", "").trim();
  const full =
    raw.length === 3
      ? raw
          .split("")
          .map((ch) => ch + ch)
          .join("")
      : raw.padEnd(6, "0").slice(0, 6);
  const r = parseInt(full.slice(0, 2), 16) || 0;
  const g = parseInt(full.slice(2, 4), 16) || 0;
  const b = parseInt(full.slice(4, 6), 16) || 0;
  return `rgba(${r}, ${g}, ${b}, ${Math.max(0, Math.min(1, a))})`;
};

function useEnter(fps: number, delay = 0) {
  const frame = useCurrentFrame();
  return spring({
    frame: Math.max(0, frame - delay),
    fps,
    config: { damping: 200, mass: 0.7, stiffness: 110 },
  });
}

function Rise({
  children,
  delay = 0,
  dy = 36,
  style,
}: {
  children: any;
  delay?: number;
  dy?: number;
  style?: any;
}) {
  const { fps } = useVideoConfig();
  const p = useEnter(fps, delay);
  return (
    <div
      style={{
        opacity: p,
        transform: `translateY(${(1 - p) * dy}px)`,
        ...style,
      }}
    >
      {children}
    </div>
  );
}

function SlideIn({
  children,
  delay = 0,
  dx = 0,
  dy = 0,
  fast = false,
  style,
}: {
  children: any;
  delay?: number;
  dx?: number;
  dy?: number;
  fast?: boolean;
  style?: any;
}) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const springP = useEnter(fps, delay);
  // fast：短片/时间紧张的双屏面板用 8 帧线性缓出进场，避免 0.6s 弹簧吃掉半个镜头
  const fastP = interpolate(frame, [delay, delay + 8], [0, 1], { ...CLAMP, easing: EASE_OUT });
  const p = fast ? Math.max(0, Math.min(1, fastP)) : springP;
  return (
    <div
      style={{
        opacity: p,
        transform: `translate(${(1 - p) * dx}px, ${(1 - p) * dy}px)`,
        ...style,
      }}
    >
      {children}
    </div>
  );
}

function Backdrop({ palette, index }: { palette: Spec["palette"]; index: number }) {
  const frame = useCurrentFrame();
  const { width, height } = useVideoConfig();
  const drift = Math.sin(frame / 55 + index) * 6;
  const u = width >= height ? width / 1920 : width / 1080;
  return (
    <AbsoluteFill
      style={{
        background: `linear-gradient(135deg, ${palette.bg} 0%, ${palette.bg2} 100%)`,
        overflow: "hidden",
      }}
    >
      <div
        style={{
          position: "absolute",
          width: 760 * u,
          height: 760 * u,
          borderRadius: "50%",
          left: -220 * u + drift * u,
          top: -260 * u,
          background: `radial-gradient(circle, ${alpha(palette.accent, palette.dark ? 0.32 : 0.18)} 0%, transparent 68%)`,
          filter: "blur(8px)",
        }}
      />
      <div
        style={{
          position: "absolute",
          width: 620 * u,
          height: 620 * u,
          borderRadius: "50%",
          right: -180 * u - drift * u,
          bottom: -230 * u,
          background: `radial-gradient(circle, ${alpha(palette.accent2, palette.dark ? 0.26 : 0.16)} 0%, transparent 68%)`,
          filter: "blur(8px)",
        }}
      />
      <div
        style={{
          position: "absolute",
          inset: 0,
          opacity: palette.dark ? 0.35 : 0.45,
          backgroundImage: `linear-gradient(${alpha(palette.fg, 0.055)} 1px, transparent 1px), linear-gradient(90deg, ${alpha(palette.fg, 0.055)} 1px, transparent 1px)`,
          backgroundSize: `${72 * u}px ${72 * u}px`,
          maskImage: "radial-gradient(circle at 50% 45%, black 0%, transparent 72%)",
        }}
      />
      <div
        style={{
          position: "absolute",
          width: 520 * u,
          height: 1400 * u,
          left: "58%",
          top: -160 * u,
          transform: `rotate(${24 + Math.sin(frame / 90 + index) * 2}deg)`,
          background: `linear-gradient(180deg, transparent, ${alpha(palette.accent, palette.dark ? 0.12 : 0.08)}, transparent)`,
          filter: "blur(28px)",
        }}
      />
      <div
        style={{
          position: "absolute",
          right: 90 * u,
          top: 120 * u,
          width: `calc(28% - ${drift * 0.6}px)`,
          aspectRatio: "1 / 1",
          borderRadius: "50%",
          border: `1px solid ${alpha(palette.accent, 0.16)}`,
          boxShadow: `0 0 0 ${18 * u}px ${alpha(palette.accent, 0.035)}`,
          opacity: 0.9,
        }}
      />
    </AbsoluteFill>
  );
}

const isVideoAsset = (asset: any) => /\.(mp4|mov|webm|m4v|mkv)$/i.test(String(asset || ""));
const assetSrc = (asset: any) => staticFile("assets/" + String(asset || ""));

/**
 * FitImg：完整显示图片，不裁切也不拉伸。
 *
 * 2026-12-18 用户反馈：带完整构图的素材图片在成片里被 cover 裁掉了一部分（人物 / 主体被切）。
 * 这里底层用同一张图放大 + 高斯模糊铺满（cover）当氛围底，上层用 contain 把完整原图
 * 居中显示——画幅和原图比例不一致时，两边是模糊的同色延伸，而不是硬黑边或裁切。
 * 原本写在 <Img> 上的运镜 transform 交给外层盒子，两层一起动，不会错位。
 */
function FitImg({
  src,
  style,
  position = "center",
  blur = 26,
}: {
  src: string;
  style?: AnyRec;
  position?: string;
  blur?: number;
}) {
  return (
    <div style={{ position: "absolute", inset: 0, overflow: "hidden", ...style }}>
      <Img
        src={src}
        style={{
          position: "absolute",
          inset: 0,
          width: "100%",
          height: "100%",
          objectFit: "cover",
          objectPosition: position,
          filter: `blur(${blur}px) brightness(0.7) saturate(1.08)`,
          transform: "scale(1.22)",
        }}
      />
      <Img
        src={src}
        style={{
          position: "absolute",
          inset: 0,
          width: "100%",
          height: "100%",
          objectFit: "contain",
          objectPosition: position,
        }}
      />
    </div>
  );
}

function StyleAtmosphere() {
  const frame = useCurrentFrame();
  const { width, height } = useVideoConfig();
  const u = width >= height ? width / 1920 : width / 1080;
  const { palette } = SPEC;
  const grain = Number(TOKENS.grain || 0);
  const vignette = Number(TOKENS.vignette || 0);
  const scanlines = Number(TOKENS.scanlines || 0);
  const halftone = Number(TOKENS.halftone || 0);
  const paper = Number(TOKENS.paper || 0);
  const sepia = Number(TOKENS.sepia || 0);
  const neon = Number(TOKENS.neon || 0);
  const leak = Number(TOKENS.leak || 0);
  const soft = Number(TOKENS.soft || 0);
  const flicker = Number(TOKENS.flicker || 0);
  const pixel = Boolean(TOKENS.pixel);
  const noise =
    "url(\"data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='180' height='180'><filter id='n'><feTurbulence type='fractalNoise' baseFrequency='0.82' numOctaves='2' stitchTiles='stitch'/></filter><rect width='100%' height='100%' filter='url(%23n)' opacity='0.5'/></svg>\")";
  const leakX = 8 + 10 * Math.sin(frame / 48);
  const flick = flicker > 0 ? 1 - flicker + flicker * (0.5 + 0.5 * Math.sin(frame * 1.9)) : 1;
  const sealChar = String(SPEC.brand || SPEC.title || "印").trim().slice(0, 1) || "印";
  return (
    <AbsoluteFill style={{ pointerEvents: "none", overflow: "hidden", zIndex: 30 }}>
      {soft > 0 ? (
        <AbsoluteFill
          style={{
            background: `radial-gradient(circle at 50% 34%, rgba(255,255,255,${Math.min(0.42, soft * 0.9)}) 0%, transparent 62%)`,
            mixBlendMode: "screen",
          }}
        />
      ) : null}
      {leak > 0 ? (
        <div
          style={{
            position: "absolute",
            width: width * 0.62,
            height: height * 0.62,
            left: width * (leakX / 100),
            top: -height * 0.16,
            borderRadius: "50%",
            background: "radial-gradient(circle, rgba(255,166,92,0.8) 0%, transparent 68%)",
            filter: `blur(${64 * u}px)`,
            opacity: Math.min(0.5, leak * 1.15),
            mixBlendMode: "screen",
          }}
        />
      ) : null}
      {sepia > 0 ? (
        <AbsoluteFill style={{ background: `rgba(118,78,34,${Math.min(0.42, sepia * 0.55)})`, mixBlendMode: "multiply" }} />
      ) : null}
      {paper > 0 ? (
        <>
          <AbsoluteFill
            style={{
              opacity: Math.min(0.85, paper * 2.2),
              background:
                "radial-gradient(circle at 18% 22%, rgba(255,246,224,0.92) 0%, transparent 46%), radial-gradient(circle at 82% 78%, rgba(120,90,55,0.18) 0%, transparent 52%)",
              mixBlendMode: "multiply",
            }}
          />
          <AbsoluteFill
            style={{
              opacity: Math.min(0.4, paper * 1.1),
              backgroundImage: noise,
              backgroundSize: `${180 * u}px ${180 * u}px`,
              mixBlendMode: "multiply",
            }}
          />
        </>
      ) : null}
      {halftone > 0 ? (
        <AbsoluteFill
          style={{
            opacity: Math.min(0.2, halftone * 0.8),
            backgroundImage: "radial-gradient(rgba(12,12,20,0.85) 1.4px, transparent 1.7px)",
            backgroundSize: `${13 * u}px ${13 * u}px`,
            // 半调网点只在角落做局部点缀并缓慢漂移，不整屏常驻铺满
            maskImage: `radial-gradient(ellipse 34% 30% at ${18 + 7 * Math.sin(frame / 90)}% 16%, black 0%, transparent 72%), radial-gradient(ellipse 30% 26% at ${82 + 6 * Math.cos(frame / 110)}% 86%, black 0%, transparent 70%)`,
            WebkitMaskImage: `radial-gradient(ellipse 34% 30% at ${18 + 7 * Math.sin(frame / 90)}% 16%, black 0%, transparent 72%), radial-gradient(ellipse 30% 26% at ${82 + 6 * Math.cos(frame / 110)}% 86%, black 0%, transparent 70%)`,
            mixBlendMode: "multiply",
          }}
        />
      ) : null}
      {grain > 0 ? (
        <AbsoluteFill
          style={{
            opacity: Math.min(0.52, grain * (pixel ? 0.5 : 0.92) * (0.86 + 0.14 * Math.sin(frame * 0.9))),
            backgroundImage: noise,
            backgroundSize: `${180 * u}px ${180 * u}px`,
            mixBlendMode: "overlay",
            imageRendering: pixel ? "pixelated" : "auto",
          }}
        />
      ) : null}
      {scanlines > 0 ? (
        <AbsoluteFill
          style={{
            opacity: Math.min(0.4, scanlines),
            backgroundImage:
              "repeating-linear-gradient(0deg, rgba(0,0,0,0.55) 0px, rgba(0,0,0,0.55) 1px, transparent 1px, transparent 4px)",
          }}
        />
      ) : null}
      {vignette > 0 ? (
        <AbsoluteFill
          style={{
            background: `radial-gradient(ellipse at center, transparent 46%, rgba(0,0,0,${Math.min(0.62, vignette)}) 100%)`,
          }}
        />
      ) : null}
      {neon > 0 ? (
        <AbsoluteFill
          style={{
            boxShadow: `inset 0 0 ${160 * u}px ${alpha(palette.accent, Math.min(0.55, neon * 1.2))}, inset 0 0 ${44 * u}px ${alpha(palette.accent2, Math.min(0.45, neon))}`,
            background: `linear-gradient(180deg, ${alpha(palette.accent, neon * 0.16)} 0%, transparent 30%, transparent 70%, ${alpha(palette.accent2, neon * 0.16)} 100%)`,
          }}
        />
      ) : null}
      {pixel ? (
        <>
          <AbsoluteFill style={{ boxShadow: `inset 0 0 0 ${5 * u}px ${alpha(palette.accent, 0.55)}` }} />
          {[
            { left: 16, top: 16 },
            { right: 16, top: 16 },
            { left: 16, bottom: 16 },
            { right: 16, bottom: 16 },
          ].map((corner, i) => (
            <div
              key={i}
              style={{
                position: "absolute",
                ...corner,
                width: 26 * u,
                height: 26 * u,
                background: i % 2 === 0 ? palette.accent : palette.accent2,
                opacity: 0.75,
              }}
            />
          ))}
        </>
      ) : null}
      {STYLE_ID === "comic" ? (
        <AbsoluteFill style={{ boxShadow: `inset 0 0 0 ${9 * u}px #101015` }} />
      ) : null}
      {STYLE_ID === "ancient" ? (
        <div
          style={{
            position: "absolute",
            right: 48 * u,
            bottom: 46 * u,
            width: 64 * u,
            height: 64 * u,
            border: `${3 * u}px solid #9E2F24`,
            color: "#9E2F24",
            background: "rgba(255,248,236,0.32)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            fontFamily: FONT,
            fontSize: 30 * u,
            fontWeight: 800,
            transform: "rotate(-4deg)",
            opacity: 0.86,
            boxShadow: `inset 0 0 0 ${2 * u}px rgba(158,47,36,0.35)`,
          }}
        >
          {sealChar}
        </div>
      ) : null}
      {flicker > 0 ? (
        <AbsoluteFill style={{ background: "#000000", opacity: Math.max(0, (1 - flick) * 0.38) }} />
      ) : null}
    </AbsoluteFill>
  );
}

function Letterbox() {
  const { width, height } = useVideoConfig();
  const u = width >= height ? width / 1920 : width / 1080;
  if (!TOKENS.letterbox) return null;
  return (
    <>
      <div style={{ position: "absolute", left: 0, right: 0, top: 0, height: 38 * u, background: "#03050a", pointerEvents: "none" }} />
      <div style={{ position: "absolute", left: 0, right: 0, bottom: 0, height: 38 * u, background: "#03050a", pointerEvents: "none" }} />
    </>
  );
}

function cameraStyle(scene: AnyRec, index: number, progress: number, frame: number, u: number, width: number, height: number): string {
  const type = String(scene.type || "point");
  const rawMove = String(scene.camera || "").toLowerCase();
  // 默认不每镜轮换四种运镜：封面慢推，其余画面页轻推/轻摇交替，信息页保持静止。
  const fallbackMove = type === "cover" ? "push-in" : index % 2 === 0 ? "push-in" : "pan-right";
  const move = rawMove || (["cover", "image", "video"].includes(type) ? fallbackMove : "static");
  const shot = String(scene.shot || "").toLowerCase();
  // 运镜只做“轻推/轻移”：整页文字会跟着外层 transform 一起缩放，
  // 放大超过 ~6% 就会把竖屏左侧留白顶出画外、裁掉标题首字和底部副题。
  const shotScale =
    shot === "extreme-close" ? 1.05 : shot === "close-up" ? 1.03 : shot === "macro" ? 1.06 : 1;
  const safeScale = (value: number) => Math.min(1.06, Math.max(1, value * shotScale));
  // 幅度整体收小：让画面有呼吸感，而不是一眼看出“在运镜”。
  if (move === "push-in") return `scale(${safeScale(1.012 + progress * 0.028)})`;
  if (move === "pull-out") return `scale(${safeScale(1.04 - progress * 0.028)})`;
  if (move === "pan-left") return `translateX(${(0.5 - progress) * width * 0.014}px) scale(${safeScale(1.022)})`;
  if (move === "pan-right") return `translateX(${(progress - 0.5) * width * 0.014}px) scale(${safeScale(1.022)})`;
  if (move === "tilt-up") return `translateY(${(0.5 - progress) * height * 0.012}px) scale(${safeScale(1.018)})`;
  if (move === "tilt-down") return `translateY(${(progress - 0.5) * height * 0.012}px) scale(${safeScale(1.018)})`;
  if (move === "handheld")
    return `translate(${Math.sin(frame / 5.2) * 2.2 * u}px, ${Math.cos(frame / 6.4) * 1.6 * u}px) rotate(${Math.sin(frame / 7.5) * 0.18}deg) scale(${safeScale(1.012)})`;
  if (move === "orbit")
    return `scale(${safeScale(1.022)}) translateX(${Math.sin(progress * Math.PI) * width * 0.008}px) rotate(${(progress - 0.5) * 0.18}deg)`;
  if (move === "pulse") {
    // 卡点缩放：镜头切点落在拍点上，开头轻顶一下迅速回落，不整段呼吸。
    const kick = Math.max(0, 1 - frame / 9);
    return `scale(${safeScale(1.012 + 0.04 * kick * kick)})`;
  }
  return `scale(${safeScale(1)})`;
}

function MontageScene({ scene }: { scene: AnyRec }) {
  const frame = useCurrentFrame();
  const { width, height, fps } = useVideoConfig();
  const { palette } = SPEC;
  const u = width >= height ? width / 1920 : width / 1080;
  const vertical = height > width;
  const clips: AnyRec[] =
    Array.isArray(scene.clips) && scene.clips.length ? scene.clips : [{ title: scene.title || "MONTAGE" }];
  const dur = Math.max(1, (scene.duration || 8.4) * fps);
  const segLen = Math.max(1, Math.floor(dur / clips.length));
  const idx = Math.min(clips.length - 1, Math.max(0, Math.floor(frame / segLen)));
  const local = frame - idx * segLen;
  const clip: AnyRec = clips[idx] || {};
  const clipEnter = Math.min(1, local / Math.max(1, Math.min(11, segLen * 0.26)));
  const expressiveClipPool = ["slide-left", "zoom", "cut", "zoom", "slide-left", "cut"];
  const calmClipPool = ["fade", "zoom", "cut", "zoom", "fade", "cut"];
  const defaultClipPool = EXPRESSIVE_STYLES.has(String(SPEC.style || "cinematic")) ? expressiveClipPool : calmClipPool;
  // 快剪内部默认只在“淡入/轻推/硬切”里选，不默认轮换故障/闪白/模糊穿越等强刺激。
  const clipTransition = String(clip.transition || defaultClipPool[idx % defaultClipPool.length]);
  let transform = "none";
  let filter = "none";
  let clipPath = "none";
  let opacity = 1;
  if (idx > 0) {
    if (clipTransition === "slide-left" || clipTransition === "slide-right") {
      const dir = clipTransition === "slide-left" ? 1 : -1;
      transform = `translateX(${(1 - clipEnter) * width * 0.34 * dir}px)`;
    } else if (clipTransition === "whip-left" || clipTransition === "whip-right") {
      const dir = clipTransition === "whip-left" ? 1 : -1;
      transform = `translateX(${(1 - clipEnter) * width * 0.46 * dir}px)`;
      filter = `blur(${(1 - clipEnter) * 14}px)`;
    } else if (clipTransition === "zoom-blur" || clipTransition === "zoom") {
      transform = `scale(${1.19 - 0.19 * clipEnter})`;
      filter = `blur(${(1 - clipEnter) * 13}px)`;
      opacity = Math.min(1, clipEnter * 3);
    } else if (clipTransition === "flip") {
      transform = `perspective(1500px) rotateY(${(1 - clipEnter) * -84}deg) scale(${0.92 + 0.08 * clipEnter})`;
    } else if (clipTransition === "spin") {
      transform = `rotate(${(1 - clipEnter) * -12}deg) scale(${0.82 + 0.18 * clipEnter})`;
    } else if (clipTransition === "diagonal") {
      const q = clipEnter * 100;
      clipPath = `polygon(0 0, ${Math.min(100, q * 2)}% 0, ${Math.max(0, q * 2 - 100)}% 100%, 0 100%)`;
    } else if (clipTransition === "glitch") {
      opacity = clipEnter <= 0.001 ? 0 : 1;
      clipPath = `inset(${(1 - clipEnter) * (Math.floor(clipEnter * 9) % 2 ? 38 : 0)}% 0 ${(1 - clipEnter) * (Math.floor(clipEnter * 9) % 2 ? 0 : 42)}% 0)`;
      filter = "drop-shadow(7px 0 0 rgba(255,40,110,0.45)) drop-shadow(-7px 0 0 rgba(0,220,255,0.45))";
    } else if (clipTransition === "flash") {
      opacity = clipEnter <= 0.001 ? 0 : 1;
      transform = `scale(${1 + 0.05 * (1 - clipEnter)})`;
    } else if (clipTransition === "cut") {
      opacity = 1;
    } else {
      transform = `scale(${1.05 - 0.05 * clipEnter})`;
    }
  }
  const p = Math.max(0, Math.min(1, local / Math.max(1, segLen)));
  // 快剪内部也不每段换机位：前两段轻推/固定，之后轻摇，幅度收小，避免像在炫运镜。
  const camMode = String(scene.camera || ["push-in", "push-in", "pan-right", "pan-right"][idx % 4]);
  const camT =
    camMode === "push-in"
      ? `scale(${1.025 + p * 0.045})`
      : camMode === "pull-out"
        ? `scale(${1.07 - p * 0.045})`
        : camMode === "pan-right"
          ? `translateX(${(p - 0.5) * 3.4}%) scale(1.05)`
          : camMode === "pan-left"
            ? `translateX(${(0.5 - p) * 3.4}%) scale(1.05)`
            : camMode === "pulse"
              ? `scale(${1.035 + 0.055 * Math.max(0, 1 - p * 3.4) ** 2})`
              : `scale(${1.02 + p * 0.02})`;
  const fallbackAsset = String(
    (clips.find((item: AnyRec) => item.asset) || {}).asset || scene.asset || "",
  );
  const clipAsset = String(clip.asset || fallbackAsset || "");
  const hasAsset = Boolean(clipAsset);
  const videoClip = hasAsset && isVideoAsset(clipAsset);
  const repeatedAsset = hasAsset && clips.filter((item: AnyRec) => String(item.asset || fallbackAsset) === clipAsset).length > 1;
  const cropPos = MONTAGE_CROPS[idx % MONTAGE_CROPS.length];
  const cropZoom = repeatedAsset && idx > 0 ? 1.2 : 1;
  const padX = vertical ? 56 : 112;
  return (
    <AbsoluteFill style={{ backgroundColor: "#05070b", overflow: "hidden", fontFamily: FONT, color: "#ffffff" }}>
      <AbsoluteFill style={{ opacity, transform, filter, clipPath, overflow: "hidden" }}>
        {videoClip ? (
          <OffthreadVideo
            src={assetSrc(clipAsset)}
            muted
            style={{ width: "100%", height: "100%", objectFit: "cover", objectPosition: cropPos, transform: `${camT} scale(${cropZoom})` }}
          />
        ) : hasAsset ? (
          <FitImg
            src={assetSrc(clipAsset)}
            position={cropPos}
            style={{ transform: `${camT} scale(${cropZoom})` }}
          />
        ) : (
          <AbsoluteFill
            style={{
              background: `linear-gradient(${132 + idx * 34}deg, ${palette.bg} 0%, ${palette.bg2} 56%, ${alpha(palette.accent, 0.55)} 100%)`,
              transform: camT,
              overflow: "hidden",
            }}
          >
            <div style={{ position: "absolute", right: "-12%", top: "-16%", width: "72%", aspectRatio: "1", borderRadius: "50%", background: alpha(palette.accent2, 0.28) }} />
            <div style={{ position: "absolute", left: "-18%", bottom: "-22%", width: "86%", aspectRatio: "1", borderRadius: "50%", border: `${10 * u}px solid ${alpha(palette.fg, 0.14)}` }} />
            <div style={{ position: "absolute", right: "7%", bottom: "6%", fontSize: Math.min(width, height) * 0.36, fontWeight: 900, color: alpha(palette.fg, 0.13), lineHeight: 1 }}>
              {pad2(idx + 1)}
            </div>
          </AbsoluteFill>
        )}
        <AbsoluteFill
          style={{
            background: `linear-gradient(180deg, rgba(4,7,12,0.32) 0%, transparent 34%, rgba(4,7,12,0.88) 100%)`,
          }}
        />
      </AbsoluteFill>
      <div
        style={{
          position: "absolute",
          left: padX * u,
          top: vertical ? 132 * u : 92 * u,
          display: "flex",
          alignItems: "center",
          gap: 16 * u,
          padding: `${9 * u}px ${18 * u}px`,
          background: "rgba(5,8,14,0.6)",
          borderLeft: `${5 * u}px solid ${palette.accent}`,
          fontSize: 22 * u,
          letterSpacing: 2 * u,
          fontWeight: 800,
        }}
      >
        {scene.title || "MONTAGE"}
        <span style={{ color: alpha("#ffffff", 0.66), fontSize: 19 * u }}>
          {pad2(idx + 1)} / {pad2(clips.length)}
        </span>
      </div>
      <div
        style={{
          position: "absolute",
          left: padX * u,
          right: padX * u,
          bottom: vertical ? 164 * u : 112 * u,
        }}
      >
        <Rise key={idx} delay={2} dy={24}>
          {clip.title ? (
            <div style={{ fontSize: (vertical ? 50 : 62) * u, fontWeight: 900, lineHeight: 1.18, textShadow: "0 10px 34px rgba(0,0,0,0.45)" }}>
              {clip.title}
            </div>
          ) : null}
          {clip.caption ? (
            <div style={{ marginTop: 14 * u, fontSize: 28 * u, lineHeight: 1.5, color: "rgba(255,255,255,0.86)", maxWidth: 1180 * u }}>
              {clip.caption}
            </div>
          ) : null}
        </Rise>
      </div>
      <div
        style={{
          position: "absolute",
          left: padX * u,
          bottom: 58 * u,
          display: "flex",
          gap: 7 * u,
          alignItems: "center",
        }}
      >
        {clips.map((_, i) => (
          <div
            key={i}
            style={{
              width: (i === idx ? 44 : 18) * u,
              height: 5 * u,
              borderRadius: 99,
              background: i <= idx ? palette.accent : alpha(palette.fg, 0.24),
            }}
          />
        ))}
      </div>
      {idx > 0 && clipTransition === "flash" && clipEnter < 0.95 ? (
        <AbsoluteFill style={{ background: "#ffffff", opacity: Math.max(0, Math.sin(Math.min(1, clipEnter) * Math.PI)), pointerEvents: "none" }} />
      ) : null}
    </AbsoluteFill>
  );
}

function SplitScene({ scene }: { scene: AnyRec }) {
  const frame = useCurrentFrame();
  const { width, height, fps } = useVideoConfig();
  const { palette } = SPEC;
  const u = width >= height ? width / 1920 : width / 1080;
  const vertical = height > width;
  const dur = Math.max(1, (scene.duration || 6) * fps);
  const p = Math.max(0, Math.min(1, frame / dur));
  const padX = vertical ? 56 : 110;
  const left = scene.left || {};
  const right = scene.right || {};
  const sceneAsset = String(scene.asset || left.asset || right.asset || "");
  const panelNode = (panel: AnyRec, side: number, accent: string, delay: number) => {
    const panelPos = side === 0 ? "28% 32%" : "72% 66%";
    const dir = side === 0 ? -1 : 1;
    const move = String(scene.camera || "auto");
    // 双屏默认只做很轻的呼吸式推近，不做左右大幅摇摆；两面板靠裁切位置区分。
    const baseCam =
      move === "push-in"
        ? `scale(${1.03 + p * 0.04})`
        : move === "pull-out"
          ? `scale(${1.06 - p * 0.04})`
          : move === "static"
            ? "none"
            : `scale(${1.012 + p * 0.022})`;
    const panelAsset = String(panel.asset || sceneAsset || "");
    const videoPanel = Boolean(panelAsset) && isVideoAsset(panelAsset);
    return (
      <SlideIn
        delay={delay}
        fast
        dx={vertical ? 0 : dir * 42}
        dy={vertical ? dir * 24 : 0}
        style={{ flex: 1, minWidth: 0, minHeight: 0 }}
      >
        <div
          style={{
            position: "relative",
            height: "100%",
            width: "100%",
            borderRadius: 24 * u,
            overflow: "hidden",
            background: `linear-gradient(135deg, ${palette.bg2} 0%, ${alpha(accent, 0.62)} 100%)`,
            border: `1px solid ${alpha(palette.fg, 0.14)}`,
            boxShadow: `0 ${18 * u}px ${44 * u}px ${alpha("#000000", 0.24)}`,
          }}
        >
          {videoPanel ? (
            <OffthreadVideo
              src={assetSrc(panelAsset)}
              muted
              style={{ position: "absolute", inset: 0, width: "100%", height: "100%", objectFit: "cover", objectPosition: panelPos, transform: baseCam }}
            />
          ) : panelAsset ? (
            <FitImg
              src={assetSrc(panelAsset)}
              position={panelPos}
              style={{ transform: baseCam }}
            />
          ) : (
            <>
              <div
                style={{
                  position: "absolute",
                  inset: 0,
                  backgroundImage: `repeating-linear-gradient(135deg, ${alpha("#ffffff", 0.08)} 0 ${18 * u}px, transparent ${18 * u}px ${42 * u}px)`,
                }}
              />
              <div
                style={{
                  position: "absolute",
                  right: 26 * u,
                  top: 18 * u,
                  fontSize: Math.min(width, height) * 0.26,
                  fontWeight: 900,
                  lineHeight: 1,
                  color: alpha(palette.fg, 0.14),
                }}
              >
                {side === 0 ? "A" : "B"}
              </div>
            </>
          )}
          <AbsoluteFill
            style={{
              background: "linear-gradient(180deg, rgba(4,7,12,0.06) 0%, rgba(4,7,12,0.16) 46%, rgba(4,7,12,0.84) 100%)",
            }}
          />
          <div style={{ position: "absolute", left: 26 * u, right: 26 * u, bottom: 24 * u, color: "#ffffff" }}>
            <div style={{ width: 48 * u, height: 5 * u, background: accent, borderRadius: 99, marginBottom: 14 * u }} />
            <div style={{ fontSize: (vertical ? 40 : 42) * u, fontWeight: 900, lineHeight: 1.18, textShadow: "0 8px 26px rgba(0,0,0,0.42)" }}>
              {panel.title || (side === 0 ? "A" : "B")}
            </div>
            {panel.caption ? (
              <div style={{ marginTop: 10 * u, fontSize: 25 * u, lineHeight: 1.45, color: "rgba(255,255,255,0.86)" }}>
                {panel.caption}
              </div>
            ) : null}
          </div>
        </div>
      </SlideIn>
    );
  };
  return (
    <AbsoluteFill
      style={{
        fontFamily: FONT,
        color: palette.fg,
        background: `linear-gradient(135deg, ${palette.bg} 0%, ${palette.bg2} 100%)`,
        overflow: "hidden",
      }}
    >
      {scene.title ? (
        <div style={{ position: "absolute", left: padX * u, right: padX * u, top: vertical ? 124 * u : 96 * u, fontSize: (vertical ? 42 : 46) * u, fontWeight: 900, lineHeight: 1.2 }}>
          {scene.title}
        </div>
      ) : null}
      <div
        style={{
          position: "absolute",
          left: padX * u,
          right: padX * u,
          top: scene.title ? (vertical ? 216 * u : 176 * u) : 86 * u,
          bottom: 92 * u,
          display: "flex",
          flexDirection: vertical ? "column" : "row",
          gap: 22 * u,
        }}
      >
        {panelNode(left, 0, palette.accent, 0)}
        {panelNode(right, 1, palette.accent2, vertical ? 2 : 3)}
      </div>
      <div style={{ position: "absolute", inset: 0, display: "flex", alignItems: "center", justifyContent: "center", pointerEvents: "none" }}>
        <div
          style={{
            marginTop: scene.title ? (vertical ? 44 * u : 30 * u) : 0,
            padding: `${10 * u}px ${20 * u}px`,
            borderRadius: 999,
            background: palette.accent,
            color: palette.dark ? "#070b12" : "#ffffff",
            fontSize: 22 * u,
            fontWeight: 900,
            letterSpacing: 2 * u,
            boxShadow: `0 ${10 * u}px ${28 * u}px ${alpha(palette.accent, 0.42)}`,
            border: `${4 * u}px solid ${palette.bg}`,
          }}
        >
          {scene.divider || "VS"}
        </div>
      </div>
    </AbsoluteFill>
  );
}

function GridItems({ items, color, size = 20 }: { items: string[]; color: string; size?: number }) {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: size * 0.65 }}>
      {items.map((item, i) => (
        <Rise key={i} delay={8 + i * 4} dy={18}>
          <div
            style={{
              display: "flex",
              alignItems: "flex-start",
              gap: size * 0.7,
              fontSize: size,
              lineHeight: 1.45,
              color,
            }}
          >
            <span
              style={{
                flex: "0 0 auto",
                width: size * 0.52,
                height: size * 0.52,
                borderRadius: "50%",
                background: color,
                marginTop: size * 0.4,
              }}
            />
            <span>{item}</span>
          </div>
        </Rise>
      ))}
    </div>
  );
}

function CoverScene({ scene }: { scene: AnyRec }) {
  const frame = useCurrentFrame();
  const { width, height, fps } = useVideoConfig();
  const { palette } = SPEC;
  const u = width >= height ? width / 1920 : width / 1080;
  const vertical = height > width;
  const p = useEnter(fps, 0);
  const p2 = useEnter(fps, 10);
  const p3 = useEnter(fps, 18);
  const zoom = 1.05 + frame / Math.max(1, (scene.duration || 4.2) * fps) * 0.075;
  const hasAsset = Boolean(scene.asset);
  const isVideoAsset = /\.(mp4|mov|webm|m4v|mkv)$/i.test(String(scene.asset || ""));
  // 有实拍/插画底图时统一用深色压暗 + 白字，避免浅色主题把整张图洗成奶白；
  // 无底图时才使用主题前景色绘制在 Backdrop 上。
  const onAsset = hasAsset;
  const drift = Math.sin(frame / 48) * 14;
  const coverKicker = scene.eyebrow || SPEC.brand || (IS_ZH ? "" : "PRESENTATION");
  return (
    <AbsoluteFill style={{ fontFamily: FONT, color: onAsset ? "#FFFFFF" : palette.fg, overflow: "hidden" }}>
      {!hasAsset ? <Backdrop palette={palette} index={scene._index || 0} /> : null}
      <div
        style={{
          position: "absolute",
          width: 620 * u,
          height: 620 * u,
          borderRadius: "50%",
          right: -120 * u + drift * u,
          top: -220 * u,
          background: `radial-gradient(circle, ${alpha(palette.accent2, palette.dark ? 0.26 : 0.14)} 0%, transparent 70%)`,
          filter: "blur(10px)",
        }}
      />
      <div
        style={{
          position: "absolute",
          right: vertical ? -180 * u : 120 * u,
          top: vertical ? 180 * u : 120 * u,
          width: vertical ? 520 * u : 620 * u,
          height: vertical ? 520 * u : 620 * u,
          borderRadius: "50%",
          border: `1.5px solid ${alpha(palette.accent, 0.22)}`,
          transform: `scale(${0.92 + p3 * 0.08}) rotate(${frame * 0.08}deg)`,
          opacity: p3 * 0.9,
        }}
      >
        <div style={{ position: "absolute", inset: 34 * u, borderRadius: "50%", border: `1px dashed ${alpha(palette.fg, 0.12)}` }} />
      </div>
      {hasAsset ? (
        <>
          {isVideoAsset ? (
            <OffthreadVideo
              src={staticFile("assets/" + scene.asset)}
              muted
              style={{
                position: "absolute",
                inset: 0,
                width: "100%",
                height: "100%",
                objectFit: "cover",
                transform: `scale(${zoom})`,
              }}
            />
          ) : (
            <FitImg
              src={staticFile("assets/" + scene.asset)}
              style={{ transform: `scale(${zoom})` }}
            />
          )}
          <AbsoluteFill
            style={{
              background: vertical
                ? "linear-gradient(180deg, rgba(6,9,16,0.14) 0%, rgba(6,9,16,0.30) 40%, rgba(6,9,16,0.86) 100%)"
                : "linear-gradient(90deg, rgba(6,9,16,0.86) 0%, rgba(6,9,16,0.60) 46%, rgba(6,9,16,0.16) 100%)",
            }}
          />
        </>
      ) : null}
      <div
        style={{
          position: "absolute",
          left: vertical ? 72 * u : 150 * u,
          right: vertical ? 72 * u : 150 * u,
          bottom: vertical ? 200 * u : 150 * u,
          display: "flex",
          flexDirection: "column",
          alignItems: "flex-start",
        }}
      >
        <div
          style={{
            opacity: p,
            transform: `translateY(${(1 - p) * 24}px)`,
            display: "flex",
            alignItems: "center",
            gap: 18 * u,
            marginBottom: coverKicker ? 34 * u : 18 * u,
            fontSize: 23 * u,
            letterSpacing: 4 * u,
            color: onAsset ? "#FFD8A8" : palette.accent,
            fontWeight: 700,
            minHeight: 5 * u,
          }}
        >
          <span style={{ width: 56 * u, height: 5 * u, background: onAsset ? "#FFD8A8" : palette.accent, borderRadius: 99 }} />
          {coverKicker ? <span>{coverKicker}</span> : null}
        </div>
        <div
          style={{
            fontSize: (vertical ? 88 : 112) * u,
            lineHeight: 1.08,
            fontWeight: 800,
            letterSpacing: 1 * u,
            maxWidth: vertical ? "100%" : 1380 * u,
            opacity: p,
            transform: `translateY(${(1 - p) * 52}px)`,
            textShadow: hasAsset ? "0 10px 40px rgba(0,0,0,0.45)" : "none",
          }}
        >
          {scene.title || SPEC.title}
        </div>
        <div
          style={{
            marginTop: 34 * u,
            height: 6 * u,
            width: interpolate(p2, [0, 1], [0, 140 * u], CLAMP),
            background: `linear-gradient(90deg, ${palette.accent}, ${palette.accent2})`,
            borderRadius: 99,
          }}
        />
        {scene.subtitle || SPEC.subtitle ? (
          <div
            style={{
              marginTop: 32 * u,
              fontSize: (vertical ? 32 : 34) * u,
              lineHeight: 1.55,
              color: onAsset ? "rgba(255,255,255,0.88)" : palette.muted,
              maxWidth: vertical ? "100%" : 1080 * u,
              opacity: p2,
              transform: `translateY(${(1 - p2) * 26}px)`,
            }}
          >
            {scene.subtitle || SPEC.subtitle}
          </div>
        ) : null}
      </div>
    </AbsoluteFill>
  );
}

function PointScene({ scene }: { scene: AnyRec }) {
  const { width, height } = useVideoConfig();
  const { palette } = SPEC;
  const u = width >= height ? width / 1920 : width / 1080;
  const vertical = height > width;
  const bullets: string[] = (scene.bullets || scene.items || []).map((b: any) =>
    typeof b === "string" ? b : b.text || b.label || "",
  ).filter(Boolean);
  const n = Math.max(1, bullets.length);
  const rawVariant = String(scene.variant || "").toLowerCase();
  const hasLong = bullets.some((item) => item.length > 26);
  const grid = rawVariant === "grid" || (!rawVariant && !vertical && n >= 4);
  const cards = rawVariant === "cards" || (!rawVariant && !vertical && n === 3);
  const editorial = rawVariant === "editorial" || rawVariant === "spotlight" || (!rawVariant && !vertical && n <= 2);
  const cols = grid ? (n >= 6 && !vertical ? 3 : 2) : cards ? 3 : 1;
  const gap = (grid ? 26 : 28) * u;
  const bodyTop = vertical ? 60 * u : 62 * u;
  const pointKicker = scene.eyebrow || (IS_ZH ? `第 ${pad2(scene._index || 1)} 幕` : `SECTION ${pad2(scene._index || 1)}`);
  const pointAsset = String(scene.asset || "");
  // 竖屏要点页带图：不要用整屏浅色遮罩把图盖成一片空白，改成上半文字、下半整幅图的杂志式分栏。
  const verticalSplit = vertical && !!pointAsset && n <= 3;
  return (
    <AbsoluteFill style={{ fontFamily: FONT, color: palette.fg, isolation: "isolate", overflow: "hidden", padding: vertical ? `${150 * u}px ${72 * u}px ${150 * u}px` : `${128 * u}px ${140 * u}px ${130 * u}px` }}>
      {pointAsset ? (
        verticalSplit ? (
          <>
            <div style={{ position: "absolute", left: 0, right: 0, bottom: 0, height: "40%", zIndex: -2, overflow: "hidden" }}>
              <FitImg src={staticFile("assets/" + pointAsset)} position="center" style={{ transform: "scale(1.04)" }} />
            </div>
            <div
              style={{
                position: "absolute",
                left: 0,
                right: 0,
                bottom: "28%",
                height: "16%",
                zIndex: -1,
                background: `linear-gradient(180deg, ${palette.bg} 0%, ${alpha(palette.bg, 0.94)} 24%, ${alpha(palette.bg, 0.55)} 58%, ${alpha(palette.bg, 0)} 100%)`,
              }}
            />
            <div
              style={{
                position: "absolute",
                left: 0,
                right: 0,
                bottom: 0,
                height: "18%",
                zIndex: -1,
                background: `linear-gradient(0deg, ${alpha(palette.bg, 0.94)} 0%, ${alpha(palette.bg, 0.56)} 55%, ${alpha(palette.bg, 0)} 100%)`,
              }}
            />
          </>
        ) : (
          <>
            <FitImg
              src={staticFile("assets/" + pointAsset)}
              position="center"
              style={{
                zIndex: -2,
                opacity: palette.dark ? 0.34 : 0.2,
                transform: "scale(1.04)",
              }}
            />
            <div
              style={{
                position: "absolute",
                inset: 0,
                zIndex: -1,
                background: palette.dark
                  ? `linear-gradient(105deg, ${alpha(palette.bg, 0.96)} 0%, ${alpha(palette.bg, 0.84)} 52%, ${alpha(palette.bg, 0.58)} 100%)`
                  : `linear-gradient(105deg, ${alpha(palette.bg, 0.96)} 0%, ${alpha(palette.bg, 0.86)} 50%, ${alpha(palette.bg, 0.62)} 100%)`,
              }}
            />
          </>
        )
      ) : null}
      <div style={{ display: "flex", alignItems: "center", gap: 18 * u, marginBottom: 26 * u }}>
        <span style={{ width: 46 * u, height: 5 * u, background: palette.accent, borderRadius: 99 }} />
        <span style={{ fontSize: 22 * u, letterSpacing: 3 * u, color: palette.accent, fontWeight: 700 }}>
          {pointKicker}
        </span>
      </div>
      <Rise delay={0} dy={44}>
        <div style={{ fontSize: (vertical ? 62 : 76) * u, fontWeight: 800, lineHeight: 1.18, maxWidth: vertical ? "100%" : 1500 * u }}>
          {scene.title}
        </div>
      </Rise>
      {scene.subtitle ? (
        <Rise delay={5} dy={24}>
          <div style={{ marginTop: 22 * u, fontSize: 28 * u, lineHeight: 1.55, color: palette.muted, maxWidth: vertical ? "100%" : 1320 * u }}>
            {scene.subtitle}
          </div>
        </Rise>
      ) : null}
      <div
        style={{
          marginTop: verticalSplit ? 18 * u : bodyTop,
          display: "grid",
          gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))`,
          gap: verticalSplit ? 30 * u : gap,
          ...(verticalSplit ? { minHeight: 760 * u, alignContent: "center" } : {}),
        }}
      >
        {bullets.map((item: string, i: number) => {
          const accent = i % 2 === 0 ? palette.accent : palette.accent2;
          if (editorial) {
            return (
              <Rise key={i} delay={8 + i * 7} dy={34}>
                <div
                  style={{
                    position: "relative",
                    display: "flex",
                    alignItems: "center",
                    gap: 30 * u,
                    padding: `${30 * u}px ${38 * u}px`,
                    borderRadius: 24 * u,
                    overflow: "hidden",
                    background: `linear-gradient(110deg, ${alpha(palette.card, palette.dark ? 0.78 : 0.9)} 0%, ${alpha(palette.card, palette.dark ? 0.4 : 0.62)} 100%)`,
                    border: `1px solid ${alpha(palette.line, 0.85)}`,
                    boxShadow: `0 ${20 * u}px ${48 * u}px ${alpha("#000000", palette.dark ? 0.24 : 0.08)}`,
                  }}
                >
                  <div style={{ position: "absolute", left: 0, top: 0, bottom: 0, width: 7 * u, background: `linear-gradient(180deg, ${accent}, ${alpha(accent, 0.25)})` }} />
                  <div
                    style={{
                      flex: "0 0 auto",
                      fontSize: (i === 0 ? 96 : 68) * u,
                      lineHeight: 1,
                      fontWeight: 800,
                      letterSpacing: -2 * u,
                      color: alpha(accent, 0.9),
                      fontVariantNumeric: "tabular-nums",
                    }}
                  >
                    {String(i + 1).padStart(2, "0")}
                  </div>
                  <div style={{ fontSize: (hasLong ? 31 : 36) * u, lineHeight: 1.42, fontWeight: 650 }}>{item}</div>
                </div>
              </Rise>
            );
          }
          if (cards) {
            return (
              <Rise key={i} delay={8 + i * 6} dy={32}>
                <div
                  style={{
                    height: "100%",
                    boxSizing: "border-box",
                    position: "relative",
                    display: "flex",
                    flexDirection: "column",
                    gap: 22 * u,
                    padding: `${32 * u}px ${30 * u}px`,
                    borderRadius: 24 * u,
                    overflow: "hidden",
                    background: alpha(palette.card, palette.dark ? 0.7 : 0.82),
                    border: `1px solid ${alpha(palette.line, 0.85)}`,
                    boxShadow: `0 ${18 * u}px ${42 * u}px ${alpha("#000000", palette.dark ? 0.22 : 0.07)}`,
                  }}
                >
                  <div style={{ height: 5 * u, width: 48 * u, borderRadius: 99, background: accent }} />
                  <div
                    style={{
                      width: 56 * u,
                      height: 56 * u,
                      borderRadius: 18 * u,
                      background: alpha(accent, 0.14),
                      color: accent,
                      fontSize: 24 * u,
                      fontWeight: 800,
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "center",
                    }}
                  >
                    {pad2(i + 1)}
                  </div>
                  <div style={{ fontSize: (hasLong ? 26 : 30) * u, lineHeight: 1.45, fontWeight: 650 }}>{item}</div>
                  <div
                    style={{
                      position: "absolute",
                      right: 12 * u,
                      bottom: -18 * u,
                      fontSize: 110 * u,
                      lineHeight: 1,
                      fontWeight: 800,
                      color: alpha(palette.fg, 0.045),
                    }}
                  >
                    {pad2(i + 1)}
                  </div>
                </div>
              </Rise>
            );
          }
          if (grid) {
            const wideGrid = cols === 3 && !vertical;
            return (
              <Rise key={i} delay={8 + i * 5} dy={26}>
                <div
                  style={{
                    height: "100%",
                    boxSizing: "border-box",
                    display: "flex",
                    gap: wideGrid ? 18 * u : 22 * u,
                    alignItems: "flex-start",
                    padding: `${(wideGrid ? 22 : 26) * u}px ${(wideGrid ? 24 : 28) * u}px`,
                    borderRadius: 22 * u,
                    background: alpha(palette.card, palette.dark ? 0.72 : 0.8),
                    border: `1px solid ${alpha(palette.line, 0.85)}`,
                    boxShadow: `0 ${14 * u}px ${34 * u}px ${alpha("#000000", palette.dark ? 0.2 : 0.06)}`,
                  }}
                >
                  <div
                    style={{
                      flex: "0 0 auto",
                      width: 46 * u,
                      height: 46 * u,
                      borderRadius: 14 * u,
                      background: alpha(accent, 0.16),
                      color: accent,
                      fontSize: 20 * u,
                      fontWeight: 800,
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "center",
                    }}
                  >
                    {pad2(i + 1)}
                  </div>
                  <div style={{ fontSize: (wideGrid ? (hasLong ? 23 : 26) : hasLong ? 25 : 29) * u, lineHeight: 1.44, fontWeight: 600, paddingTop: 2 * u }}>{item}</div>
                </div>
              </Rise>
            );
          }
          return (
            <Rise key={i} delay={8 + i * 6} dy={26}>
              <div
                style={{
                  position: "relative",
                  display: "flex",
                  gap: 24 * u,
                  alignItems: "flex-start",
                  padding: verticalSplit ? `${38 * u}px ${38 * u}px` : `${26 * u}px ${30 * u}px`,
                  borderRadius: 22 * u,
                  overflow: "hidden",
                  background: alpha(palette.card, palette.dark ? 0.72 : 0.8),
                  border: `1px solid ${alpha(palette.line, 0.85)}`,
                  boxShadow: `0 ${14 * u}px ${38 * u}px ${alpha("#000000", palette.dark ? 0.22 : 0.07)}`,
                }}
              >
                <div style={{ position: "absolute", left: 0, top: 0, bottom: 0, width: 5 * u, background: accent }} />
                <div
                  style={{
                    flex: "0 0 auto",
                    fontSize: verticalSplit ? 44 * u : 38 * u,
                    lineHeight: 1,
                    fontWeight: 800,
                    color: alpha(accent, 0.9),
                    fontVariantNumeric: "tabular-nums",
                    minWidth: verticalSplit ? 64 * u : 58 * u,
                  }}
                >
                  {pad2(i + 1)}
                </div>
                <div style={{ fontSize: (verticalSplit ? 36 : vertical ? 30 : 33) * u, lineHeight: 1.42, fontWeight: 600, paddingTop: 2 * u }}>{item}</div>
              </div>
            </Rise>
          );
        })}
      </div>
    </AbsoluteFill>
  );
}

function StatScene({ scene }: { scene: AnyRec }) {
  const frame = useCurrentFrame();
  const { width, height, fps } = useVideoConfig();
  const { palette } = SPEC;
  const u = width >= height ? width / 1920 : width / 1080;
  const vertical = height > width;
  const rawValue = String(scene.stat ?? scene.value ?? (scene.items?.[0]?.value ?? ""));
  const label = scene.label || (scene.items?.[0]?.label ?? scene.title ?? "");
  const target = numOf(rawValue);
  const decimals = (rawValue.split(".")[1] || "").replace(/[^\d]/g, "").length;
  const prefixMatch = rawValue.match(/^[^\d\-+]*/);
  const suffixMatch = rawValue.match(/[^\d]*$/);
  const prefix = prefixMatch ? prefixMatch[0] : "";
  const suffix = suffixMatch ? suffixMatch[0] : "";
  const p = useEnter(fps, 0);
  const count = target * p;
  const shown = target
    ? prefix + (decimals ? count.toFixed(decimals) : Math.round(count).toLocaleString("en-US")) + suffix
    : rawValue;
  const allStatItems = scene.items || [];
  const firstStat = allStatItems[0];
  const mainStatValue = String(scene.stat ?? scene.value ?? "").trim();
  const firstIsMain = Boolean(
    firstStat &&
      mainStatValue &&
      String(firstStat.value ?? "").trim() === mainStatValue &&
      (!scene.label || String(firstStat.label ?? "").trim() === String(scene.label).trim()),
  );
  const extra = firstIsMain ? allStatItems.slice(1) : allStatItems;
  const variant = String(scene.variant || "").toLowerCase();
  const rawLen = Math.max(String(rawValue).length, 1);
  const statFont = Math.min(vertical ? 168 : 180, Math.floor((vertical ? 900 : 1560) / rawLen)) * u;
  const ringFont = (rawLen >= 5 ? 68 : rawLen === 4 ? 82 : 96) * u;
  const ring = !vertical && variant !== "plain" && String(rawValue).length <= 5 && extra.length <= 3;
  const ringProgress = target
    ? Math.max(0.02, Math.min(1, Math.abs(count / target)))
    : 0.72 * p;
  const circumference = 2 * Math.PI * 158;
  if (ring) {
    return (
      <AbsoluteFill style={{ fontFamily: FONT, color: palette.fg, padding: `${140 * u}px ${150 * u}px ${140 * u}px` }}>
        <div style={{ display: "flex", alignItems: "center", gap: 96 * u, height: "100%" }}>
          <div style={{ position: "relative", width: 470 * u, height: 470 * u, flex: "0 0 auto", opacity: p }}>
            <div style={{ position: "absolute", inset: 20 * u, borderRadius: "50%", background: `radial-gradient(circle, ${alpha(palette.accent, 0.16)} 0%, transparent 68%)`, filter: "blur(14px)" }} />
            <svg width={470 * u} height={470 * u} viewBox="0 0 420 420" style={{ transform: "rotate(-90deg)" }}>
              <circle cx="210" cy="210" r="158" fill="none" stroke={alpha(palette.fg, 0.09)} strokeWidth="16" />
              <circle
                cx="210"
                cy="210"
                r="158"
                fill="none"
                stroke={palette.accent}
                strokeWidth="16"
                strokeLinecap="round"
                strokeDasharray={circumference}
                strokeDashoffset={circumference * (1 - ringProgress)}
              />
            </svg>
            <div style={{ position: "absolute", inset: 0, display: "flex", alignItems: "center", justifyContent: "center" }}>
              <div
                style={{
                  fontSize: ringFont,
                  lineHeight: 1,
                  fontWeight: 800,
                  letterSpacing: -2 * u,
                  color: palette.fg,
                  fontVariantNumeric: "tabular-nums",
                  whiteSpace: "nowrap",
                }}
              >
                {shown}
              </div>
            </div>
          </div>
          <div style={{ flex: 1, minWidth: 0 }}>
            <Rise delay={2}>
              <div style={{ fontSize: 23 * u, letterSpacing: 3 * u, color: palette.accent, fontWeight: 700 }}>
                {scene.eyebrow || "KEY FIGURE"}
              </div>
            </Rise>
            <Rise delay={5} dy={34}>
              <div style={{ marginTop: 26 * u, fontSize: 66 * u, fontWeight: 800, lineHeight: 1.18 }}>{scene.title}</div>
            </Rise>
            {label && label !== scene.title ? (
              <Rise delay={9} dy={22}>
                <div style={{ marginTop: 20 * u, fontSize: 30 * u, lineHeight: 1.5, color: palette.muted }}>{label}</div>
              </Rise>
            ) : null}
            {extra.length ? (
              <div style={{ marginTop: 38 * u, display: "flex", flexDirection: "column", gap: 16 * u }}>
                {extra.slice(0, 3).map((item: AnyRec, i: number) => (
                  <Rise key={i} delay={12 + i * 5} dy={20}>
                    <div style={{ display: "flex", alignItems: "baseline", justifyContent: "space-between", gap: 18 * u, padding: `${16 * u}px ${22 * u}px`, borderRadius: 16 * u, background: alpha(palette.card, 0.62), border: `1px solid ${alpha(palette.line, 0.78)}` }}>
                      <span style={{ fontSize: 24 * u, color: palette.muted }}>{item.label ?? item.text ?? ""}</span>
                      <span style={{ fontSize: 32 * u, fontWeight: 800, color: i % 2 === 0 ? palette.accent : palette.accent2 }}>{item.value ?? item.label}</span>
                    </div>
                  </Rise>
                ))}
              </div>
            ) : null}
          </div>
        </div>
      </AbsoluteFill>
    );
  }
  return (
    <AbsoluteFill style={{ fontFamily: FONT, color: palette.fg, padding: vertical ? `${170 * u}px ${78 * u}px ${160 * u}px` : `${140 * u}px ${150 * u}px ${140 * u}px` }}>
      <div style={{ position: "absolute", left: vertical ? -180 * u : 120 * u, top: 80 * u, width: 560 * u, height: 560 * u, borderRadius: "50%", background: `radial-gradient(circle, ${alpha(palette.accent, 0.16)} 0%, transparent 68%)`, filter: "blur(18px)" }} />
      <Rise delay={0}>
        <div style={{ fontSize: 23 * u, letterSpacing: 3 * u, color: palette.accent, fontWeight: 700 }}>
          {scene.eyebrow || "KEY FIGURE"}
        </div>
      </Rise>
      <div style={{ marginTop: vertical ? 74 * u : 56 * u, opacity: p, transform: `translateY(${(1 - p) * 30}px)` }}>
        <div
          style={{
            fontSize: statFont,
            lineHeight: 1,
            fontWeight: 800,
            letterSpacing: -2 * u,
            color: palette.accent,
            fontVariantNumeric: "tabular-nums",
            whiteSpace: "nowrap",
          }}
        >
          {shown}
        </div>
        <div style={{ marginTop: 30 * u, fontSize: (vertical ? 44 : 48) * u, fontWeight: 700, maxWidth: vertical ? "100%" : 1300 * u }}>
          {scene.title}
        </div>
        {label && label !== scene.title ? (
          <div style={{ marginTop: 20 * u, fontSize: 32 * u, lineHeight: 1.5, color: palette.muted }}>{label}</div>
        ) : null}
      </div>
      {extra.length ? (
        <div style={{ marginTop: 52 * u, display: "flex", flexDirection: vertical ? "column" : "row", gap: 24 * u }}>
          {extra.slice(0, 3).map((item: AnyRec, i: number) => (
            <Rise key={i} delay={12 + i * 5} style={{ flex: 1 }}>
              <div
                style={{
                  background: alpha(palette.card, 0.72),
                  border: `1px solid ${alpha(palette.line, 0.85)}`,
                  borderRadius: 20 * u,
                  padding: `${24 * u}px ${28 * u}px`,
                }}
              >
                <div style={{ fontSize: 40 * u, fontWeight: 800, color: i % 2 === 0 ? palette.accent : palette.fg }}>{item.value ?? item.label}</div>
                <div style={{ marginTop: 8 * u, fontSize: 23 * u, color: palette.muted }}>{item.label ?? item.text ?? ""}</div>
              </div>
            </Rise>
          ))}
        </div>
      ) : null}
    </AbsoluteFill>
  );
}

function ChartScene({ scene }: { scene: AnyRec }) {
  const { width, height, fps } = useVideoConfig();
  const frame = useCurrentFrame();
  const { palette } = SPEC;
  const u = width >= height ? width / 1920 : width / 1080;
  const vertical = height > width;
  const dur = Math.max(1, (scene.duration || 6.2) * fps);
  const p = interpolate(frame, [0, dur * 0.72], [0, 1], CLAMP);
  const rawItems = (scene.items || []).map((item: any) =>
    typeof item === "string" ? { label: item, value: 0 } : item,
  );
  const values = rawItems.map((item: AnyRec) => numOf(item.value ?? item.stat ?? 0));
  const max = Math.max(1, ...values);
  const colors = [palette.accent, palette.accent2, alpha(palette.accent, 0.72), alpha(palette.accent2, 0.72), alpha(palette.fg, 0.5)];
  const chartMode = String(
    typeof scene.chart_type === "string" ? scene.chart_type : typeof scene.chart === "string" ? scene.chart : scene.variant || "bar",
  ).toLowerCase();
  const header = (
    <>
      <div style={{ display: "flex", alignItems: "center", gap: 18 * u, marginBottom: 22 * u }}>
        <span style={{ width: 46 * u, height: 5 * u, background: palette.accent, borderRadius: 99 }} />
        <span style={{ fontSize: 22 * u, letterSpacing: 3 * u, color: palette.accent, fontWeight: 700 }}>
          {scene.eyebrow || "DATA STORY"}
        </span>
      </div>
      <Rise delay={0} dy={36}>
        <div style={{ fontSize: (vertical ? 56 : 68) * u, fontWeight: 800, lineHeight: 1.2 }}>{scene.title}</div>
      </Rise>
      {scene.subtitle ? (
        <Rise delay={4} dy={20}>
          <div style={{ marginTop: 16 * u, fontSize: 27 * u, color: palette.muted }}>{scene.subtitle}</div>
        </Rise>
      ) : null}
    </>
  );
  if ((chartMode === "column" || chartMode === "columns" || chartMode === "柱状图") && rawItems.length) {
    const shownItems = rawItems.slice(0, 7);
    const plotH = vertical ? 760 * u : 500 * u;
    return (
      <AbsoluteFill style={{ fontFamily: FONT, color: palette.fg, padding: vertical ? `${140 * u}px ${72 * u}px ${150 * u}px` : `${120 * u}px ${140 * u}px ${120 * u}px` }}>
        {header}
        <div style={{ position: "relative", marginTop: vertical ? 54 * u : 46 * u, height: plotH }}>
          {[0, 0.25, 0.5, 0.75, 1].map((line) => (
            <div key={line} style={{ position: "absolute", left: 0, right: 0, bottom: `${line * 100}%`, height: 1, background: alpha(palette.fg, line === 0 ? 0.22 : 0.08) }} />
          ))}
          <div style={{ position: "absolute", inset: 0, display: "flex", alignItems: "flex-end", gap: vertical ? 16 * u : 26 * u }}>
            {shownItems.map((item: AnyRec, i: number) => {
              const ratio = values[i] > 0 ? values[i] / max : (shownItems.length - i) / shownItems.length;
              const localP = interpolate(frame, [i * 4, Math.max(24, dur * 0.7) + i * 4], [0, 1], { ...CLAMP, easing: EASE_OUT });
              const label = String(item.label ?? item.name ?? `项目 ${i + 1}`);
              const displayVal = item.value ?? item.stat ?? "";
              const color = colors[i % colors.length];
              return (
                <div key={i} style={{ flex: 1, height: "100%", display: "flex", flexDirection: "column", justifyContent: "flex-end", alignItems: "center", minWidth: 0 }}>
                  <div style={{ fontSize: (vertical ? 27 : 29) * u, fontWeight: 800, color, marginBottom: 10 * u, opacity: localP, fontVariantNumeric: "tabular-nums" }}>{displayVal}</div>
                  <div style={{ width: "76%", maxWidth: 120 * u, height: `${Math.max(3, ratio * 86 * localP)}%`, borderRadius: `${12 * u}px ${12 * u}px ${5 * u}px ${5 * u}px`, background: `linear-gradient(180deg, ${color} 0%, ${alpha(color, 0.4)} 100%)`, boxShadow: `0 0 ${26 * u}px ${alpha(color, 0.24)}` }} />
                  <div style={{ marginTop: 14 * u, height: 52 * u, fontSize: (vertical ? 22 : 24) * u, color: palette.muted, textAlign: "center", lineHeight: 1.25, overflow: "hidden" }}>{label}</div>
                </div>
              );
            })}
          </div>
        </div>
        {scene.footnote ? <div style={{ marginTop: 10 * u, fontSize: 20 * u, color: palette.muted }}>{scene.footnote}</div> : null}
      </AbsoluteFill>
    );
  }
  if ((chartMode === "donut" || chartMode === "pie" || chartMode === "环形图" || chartMode === "饼图") && rawItems.length) {
    const shownItems = rawItems.slice(0, 5);
    const total = Math.max(1, shownItems.reduce((sum: number, item: AnyRec, i: number) => sum + Math.max(0, values[i]), 0));
    const radius = 132;
    const circ = 2 * Math.PI * radius;
    let offset = 0;
    const prog = interpolate(frame, [6, Math.max(30, dur * 0.72)], [0, 1], { ...CLAMP, easing: EASE_OUT });
    return (
      <AbsoluteFill style={{ fontFamily: FONT, color: palette.fg, padding: vertical ? `${140 * u}px ${72 * u}px ${150 * u}px` : `${120 * u}px ${140 * u}px ${120 * u}px` }}>
        {header}
        <div style={{ marginTop: vertical ? 54 * u : 44 * u, display: "flex", flexDirection: vertical ? "column" : "row", alignItems: "center", gap: vertical ? 40 * u : 100 * u }}>
          <div style={{ position: "relative", width: 370 * u, height: 370 * u, flex: "0 0 auto" }}>
            <svg width={370 * u} height={370 * u} viewBox="0 0 340 340" style={{ transform: "rotate(-90deg)" }}>
              <circle cx="170" cy="170" r={radius} fill="none" stroke={alpha(palette.fg, 0.08)} strokeWidth="26" />
              {shownItems.map((item: AnyRec, i: number) => {
                const frac = Math.max(0, values[i]) / total;
                const dash = frac * circ * prog;
                const el = (
                  <circle
                    key={i}
                    cx="170"
                    cy="170"
                    r={radius}
                    fill="none"
                    stroke={colors[i % colors.length]}
                    strokeWidth="26"
                    strokeDasharray={`${dash} ${circ}`}
                    strokeDashoffset={-offset * circ * prog}
                    strokeLinecap="butt"
                  />
                );
                offset += frac;
                return el;
              })}
            </svg>
            <div style={{ position: "absolute", inset: 0, display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center" }}>
              <div style={{ fontSize: 58 * u, fontWeight: 800, lineHeight: 1, fontVariantNumeric: "tabular-nums" }}>{scene.total || Math.round(total * prog)}</div>
              <div style={{ marginTop: 8 * u, fontSize: 21 * u, color: palette.muted }}>{scene.unit || scene.center_label || "合计"}</div>
            </div>
          </div>
          <div style={{ flex: "0 0 auto", width: vertical ? "100%" : 600 * u, minWidth: 0, display: "flex", flexDirection: "column", gap: 20 * u }}>
            {shownItems.map((item: AnyRec, i: number) => {
              const pct = Math.round((Math.max(0, values[i]) / total) * 100);
              return (
                <Rise key={i} delay={8 + i * 4} dy={18}>
                  <div style={{ display: "flex", alignItems: "center", gap: 16 * u, paddingBottom: 16 * u, borderBottom: `1px solid ${alpha(palette.line, 0.55)}` }}>
                    <span style={{ width: 16 * u, height: 16 * u, borderRadius: 5 * u, background: colors[i % colors.length], flex: "0 0 auto" }} />
                    <span style={{ flex: 1, minWidth: 0, fontSize: 29 * u, fontWeight: 600, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{item.label ?? item.name ?? `项目 ${i + 1}`}</span>
                    <span style={{ fontSize: 29 * u, fontWeight: 800, color: colors[i % colors.length], fontVariantNumeric: "tabular-nums", whiteSpace: "nowrap" }}>{item.value ?? item.stat} · {pct}%</span>
                  </div>
                </Rise>
              );
            })}
          </div>
        </div>
        {scene.footnote ? <div style={{ marginTop: 20 * u, fontSize: 20 * u, color: palette.muted }}>{scene.footnote}</div> : null}
      </AbsoluteFill>
    );
  }
  return (
    <AbsoluteFill style={{ fontFamily: FONT, color: palette.fg, padding: vertical ? `${140 * u}px ${72 * u}px ${150 * u}px` : `${120 * u}px ${140 * u}px ${120 * u}px` }}>
      <div style={{ display: "flex", alignItems: "center", gap: 18 * u, marginBottom: 22 * u }}>
        <span style={{ width: 46 * u, height: 5 * u, background: palette.accent, borderRadius: 99 }} />
        <span style={{ fontSize: 22 * u, letterSpacing: 3 * u, color: palette.accent, fontWeight: 700 }}>
          {scene.eyebrow || "DATA STORY"}
        </span>
      </div>
      <Rise delay={0} dy={36}>
        <div style={{ fontSize: (vertical ? 56 : 68) * u, fontWeight: 800, lineHeight: 1.2 }}>{scene.title}</div>
      </Rise>
      {scene.subtitle ? (
        <Rise delay={4} dy={20}>
          <div style={{ marginTop: 16 * u, fontSize: 27 * u, color: palette.muted }}>{scene.subtitle}</div>
        </Rise>
      ) : null}
      <div style={{ marginTop: vertical ? 62 * u : 54 * u, display: "flex", flexDirection: "column", gap: (vertical ? 32 : 30) * u }}>
        {rawItems.slice(0, 6).map((item: AnyRec, i: number) => {
          const value = values[i];
          const ratio = value > 0 ? value / max : (rawItems.length - i) / rawItems.length;
          const grow = Math.max(0.04, ratio) * p;
          const label = String(item.label ?? item.name ?? `项目 ${i + 1}`);
          const displayVal = item.value ?? item.stat ?? "";
          return (
            <div key={i}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", marginBottom: 12 * u }}>
                <span style={{ fontSize: (vertical ? 30 : 31) * u, fontWeight: 600 }}>{label}</span>
                <span style={{ fontSize: (vertical ? 33 : 34) * u, fontWeight: 800, color: colors[i % colors.length], fontVariantNumeric: "tabular-nums" }}>
                  {displayVal}
                </span>
              </div>
              <div style={{ height: (vertical ? 34 : 30) * u, borderRadius: 99, background: alpha(palette.fg, 0.09), overflow: "hidden" }}>
                <div
                  style={{
                    height: "100%",
                    width: `${Math.min(100, grow * 100)}%`,
                    borderRadius: 99,
                    background: `linear-gradient(90deg, ${colors[i % colors.length]}, ${alpha(colors[(i + 1) % colors.length], 0.75)})`,
                  }}
                />
              </div>
            </div>
          );
        })}
      </div>
      {scene.footnote ? (
        <div style={{ position: "absolute", left: vertical ? 72 * u : 140 * u, bottom: vertical ? 120 * u : 96 * u, fontSize: 20 * u, color: palette.muted }}>
          {scene.footnote}
        </div>
      ) : null}
    </AbsoluteFill>
  );
}

function ImageScene({ scene }: { scene: AnyRec }) {
  const frame = useCurrentFrame();
  const { width, height, fps } = useVideoConfig();
  const { palette } = SPEC;
  const u = width >= height ? width / 1920 : width / 1080;
  const vertical = height > width;
  const dur = Math.max(1, (scene.duration || 4.8) * fps);
  const p = interpolate(frame, [0, dur], [0, 1], CLAMP);
  const enter = useEnter(fps, 0);
  const bullets: string[] = (scene.bullets || []).filter((b: any) => typeof b === "string");
  const variant = String(scene.variant || "").toLowerCase();
  const copyLen = String(scene.title || "").length + String(scene.subtitle || scene.caption || "").length;
  const split = !vertical && (variant === "split" || (!variant && bullets.length >= 2 && copyLen >= 12) || (!variant && bullets.length >= 3));
  const panDir = (scene._index || 1) % 2 === 0 ? 1 : -1;
  if (split) {
    return (
      <AbsoluteFill style={{ fontFamily: FONT, color: palette.fg, background: `linear-gradient(135deg, ${palette.bg} 0%, ${palette.bg2} 100%)`, overflow: "hidden" }}>
        <div style={{ position: "absolute", inset: 0, backgroundImage: `linear-gradient(${alpha(palette.fg, 0.04)} 1px, transparent 1px), linear-gradient(90deg, ${alpha(palette.fg, 0.04)} 1px, transparent 1px)`, backgroundSize: `${72 * u}px ${72 * u}px`, opacity: 0.7 }} />
        <div style={{ position: "absolute", right: 0, top: 46 * u, bottom: 46 * u, width: "55%", borderRadius: `${44 * u}px 0 0 ${44 * u}px`, overflow: "hidden", boxShadow: `-24px 0 ${70 * u}px ${alpha("#000000", 0.28)}`, opacity: enter }}>
          {scene.asset ? (
            <FitImg
              src={staticFile("assets/" + scene.asset)}
              style={{
                transform: `scale(${1.06 + p * 0.08}) translateX(${(p - 0.5) * 2.2 * panDir}%)`,
              }}
            />
          ) : (
            <Backdrop palette={palette} index={scene._index || 0} />
          )}
          <AbsoluteFill style={{ background: `linear-gradient(90deg, ${alpha(palette.bg, 0.62)} 0%, transparent 28%)` }} />
          <div style={{ position: "absolute", left: 34 * u, bottom: 30 * u, padding: `${9 * u}px ${18 * u}px`, borderRadius: 99, background: alpha("#05070b", 0.52), border: "1px solid rgba(255,255,255,0.18)", fontSize: 19 * u, letterSpacing: 2 * u, color: "#ffffff", fontWeight: 700 }}>
            {scene.caption || scene.eyebrow || "VISUAL"}
          </div>
        </div>
        <div style={{ position: "absolute", left: 130 * u, top: vertical ? 160 * u : 185 * u, bottom: 140 * u, width: "39%", display: "flex", flexDirection: "column", justifyContent: "center" }}>
          <div style={{ opacity: enter, display: "flex", alignItems: "center", gap: 16 * u, marginBottom: 26 * u, color: palette.accent, fontSize: 22 * u, fontWeight: 700, letterSpacing: 3 * u }}>
            <span style={{ width: 44 * u, height: 5 * u, borderRadius: 99, background: palette.accent }} />
            {scene.eyebrow || `IMAGE ${pad2(scene._index || 1)}`}
          </div>
          <div style={{ fontSize: (copyLen > 60 ? 58 : 68) * u, fontWeight: 800, lineHeight: 1.15, opacity: enter, transform: `translateY(${(1 - enter) * 34}px)` }}>
            {scene.title}
          </div>
          {scene.subtitle || scene.caption ? (
            <div style={{ marginTop: 24 * u, fontSize: 29 * u, lineHeight: 1.55, color: palette.muted, opacity: enter }}>
              {scene.subtitle || scene.caption}
            </div>
          ) : null}
          {bullets.length ? (
            <div style={{ marginTop: 32 * u, display: "flex", flexDirection: "column", gap: 16 * u }}>
              {bullets.slice(0, 4).map((item, i) => (
                <Rise key={i} delay={8 + i * 5} dy={18}>
                  <div style={{ display: "flex", alignItems: "center", gap: 14 * u, fontSize: 25 * u, lineHeight: 1.4 }}>
                    <span style={{ width: 9 * u, height: 9 * u, borderRadius: "50%", background: i % 2 === 0 ? palette.accent : palette.accent2, flex: "0 0 auto" }} />
                    {item}
                  </div>
                </Rise>
              ))}
            </div>
          ) : null}
          <div style={{ marginTop: 38 * u, height: 4 * u, width: `${Math.round(40 + p * 55)}%`, background: `linear-gradient(90deg, ${palette.accent}, transparent)`, borderRadius: 99 }} />
        </div>
      </AbsoluteFill>
    );
  }
  return (
    <AbsoluteFill style={{ fontFamily: FONT, color: "#ffffff", backgroundColor: "#05070b", overflow: "hidden" }}>
      {scene.asset ? (
        <>
          <FitImg
            src={staticFile("assets/" + scene.asset)}
            style={{
              transform: `scale(${1.04 + p * 0.1}) translateX(${(p - 0.5) * 2.4 * panDir}%)`,
            }}
          />
          <AbsoluteFill style={{ background: `radial-gradient(ellipse at 50% 42%, transparent 42%, rgba(4,7,12,0.42) 100%)` }} />
          <AbsoluteFill
            style={{
              background: `linear-gradient(0deg, rgba(4,7,12,0.9) 0%, rgba(4,7,12,0.34) 46%, rgba(4,7,12,0.1) 100%)`,
            }}
          />
        </>
      ) : (
        <Backdrop palette={palette} index={scene._index || 0} />
      )}
      <div style={{ position: "absolute", left: vertical ? 64 * u : 120 * u, top: vertical ? 150 * u : 112 * u, width: 46 * u, height: 46 * u, borderLeft: "2px solid rgba(255,255,255,0.5)", borderTop: "2px solid rgba(255,255,255,0.5)", opacity: 0.8 }} />
      <div
        style={{
          position: "absolute",
          left: vertical ? 64 * u : 120 * u,
          right: vertical ? 64 * u : 120 * u,
          bottom: vertical ? 150 * u : 110 * u,
          opacity: enter,
          transform: `translateY(${(1 - enter) * 32}px)`,
        }}
      >
        <div style={{ width: 62 * u, height: 5 * u, background: palette.accent, borderRadius: 99, marginBottom: 24 * u }} />
        <div style={{ fontSize: (vertical ? 56 : 68) * u, fontWeight: 800, lineHeight: 1.18, maxWidth: vertical ? "100%" : 1400 * u, textShadow: "0 10px 36px rgba(0,0,0,0.45)" }}>{scene.title}</div>
        {scene.subtitle || scene.caption ? (
          <div style={{ marginTop: 18 * u, fontSize: 30 * u, lineHeight: 1.5, color: "rgba(255,255,255,0.86)", maxWidth: vertical ? "100%" : 1120 * u }}>
            {scene.subtitle || scene.caption}
          </div>
        ) : null}
        {bullets.length ? (
          <div style={{ marginTop: 24 * u, display: "flex", flexWrap: "wrap", gap: 14 * u }}>
            {bullets.slice(0, 4).map((item, i) => (
              <span
                key={i}
                style={{
                  padding: `${10 * u}px ${20 * u}px`,
                  borderRadius: 99,
                  fontSize: 24 * u,
                  background: "rgba(12,18,28,0.58)",
                  border: "1px solid rgba(255,255,255,0.22)",
                  backdropFilter: "blur(8px)",
                }}
              >
                {item}
              </span>
            ))}
          </div>
        ) : null}
      </div>
    </AbsoluteFill>
  );
}

function VideoScene({ scene }: { scene: AnyRec }) {
  const frame = useCurrentFrame();
  const { width, height, fps } = useVideoConfig();
  const { palette } = SPEC;
  const u = width >= height ? width / 1920 : width / 1080;
  const vertical = height > width;
  const dur = Math.max(1, (scene.duration || 5.2) * fps);
  const p = interpolate(frame, [0, dur], [0, 1], CLAMP);
  const enter = useEnter(fps, 0);
  const bullets: string[] = (scene.bullets || []).filter((b: any) => typeof b === "string");
  const cinematic = !vertical && String(scene.cinematic ?? "true") !== "false";
  return (
    <AbsoluteFill style={{ fontFamily: FONT, color: "#ffffff", backgroundColor: "#05070b", overflow: "hidden" }}>
      {scene.asset ? (
        <OffthreadVideo
          src={staticFile("assets/" + scene.asset)}
          muted={scene.muted !== false}
          style={{
            position: "absolute",
            inset: 0,
            width: "100%",
            height: "100%",
            objectFit: "cover",
            transform: `scale(${1.03 + p * 0.045})`,
          }}
        />
      ) : (
        <Backdrop palette={palette} index={scene._index || 0} />
      )}
      <AbsoluteFill style={{ background: `linear-gradient(180deg, rgba(4,7,12,0.3) 0%, rgba(4,7,12,0.06) 40%, rgba(4,7,12,0.88) 100%)` }} />
      {cinematic ? (
        <>
          <div style={{ position: "absolute", left: 0, right: 0, top: 0, height: 42 * u, background: "#03050a" }} />
          <div style={{ position: "absolute", left: 0, right: 0, bottom: 0, height: 42 * u, background: "#03050a" }} />
        </>
      ) : null}
      <div style={{ position: "absolute", left: 54 * u, top: 76 * u, display: "flex", alignItems: "center", gap: 12 * u, padding: `${8 * u}px ${16 * u}px`, borderRadius: 99, background: "rgba(5,8,14,0.48)", border: "1px solid rgba(255,255,255,0.16)", fontSize: 19 * u, letterSpacing: 2 * u, fontWeight: 700, opacity: enter }}>
        <span style={{ width: 9 * u, height: 9 * u, borderRadius: "50%", background: palette.accent }} />
        {scene.eyebrow || "LIVE FOOTAGE"}
      </div>
      <div style={{ position: "absolute", left: 74 * u, right: 74 * u, bottom: vertical ? 150 * u : 112 * u, opacity: enter, transform: `translateY(${(1 - enter) * 24}px)` }}>
        <div style={{ width: 56 * u, height: 5 * u, background: palette.accent, borderRadius: 99, marginBottom: 20 * u }} />
        <div style={{ fontSize: (vertical ? 50 : 60) * u, fontWeight: 800, lineHeight: 1.2, textShadow: "0 8px 30px rgba(0,0,0,0.45)" }}>{scene.title}</div>
        {scene.subtitle || scene.caption ? (
          <div style={{ marginTop: 16 * u, fontSize: 29 * u, lineHeight: 1.5, color: "rgba(255,255,255,0.86)", maxWidth: vertical ? "100%" : 1180 * u }}>
            {scene.subtitle || scene.caption}
          </div>
        ) : null}
        {bullets.length ? (
          <div style={{ marginTop: 18 * u, display: "flex", flexWrap: "wrap", gap: 12 * u }}>
            {bullets.slice(0, 4).map((item, i) => (
              <span key={i} style={{ padding: `${9 * u}px ${18 * u}px`, borderRadius: 99, fontSize: 23 * u, background: "rgba(8,12,20,0.58)", border: "1px solid rgba(255,255,255,0.2)", backdropFilter: "blur(8px)" }}>
                {item}
              </span>
            ))}
          </div>
        ) : null}
      </div>
    </AbsoluteFill>
  );
}

function CompareScene({ scene }: { scene: AnyRec }) {
  const { width, height } = useVideoConfig();
  const { palette } = SPEC;
  const u = width >= height ? width / 1920 : width / 1080;
  const vertical = height > width;
  const left = scene.left || { title: "现状", items: [] };
  const right = scene.right || { title: "目标", items: [] };
  const toList = (value: any): string[] =>
    Array.isArray(value) ? value.map((v) => (typeof v === "string" ? v : v.label || v.text || "")).filter(Boolean) : [];
  const leftItems = toList(left.items || scene.items?.slice?.(0, 2) || []);
  const rightItems = toList(right.items || scene.items?.slice?.(2, 4) || []);
  const Panel = ({ side, accent, delay, fromLeft }: { side: AnyRec; accent: string; delay: number; fromLeft: boolean }) => (
    <SlideIn delay={delay} dx={vertical ? 0 : fromLeft ? -90 : 90} dy={vertical ? 34 : 0} style={{ flex: 1, minWidth: 0 }}>
      <div
        style={{
          height: "100%",
          boxSizing: "border-box",
          position: "relative",
          borderRadius: 26 * u,
          overflow: "hidden",
          background: alpha(palette.card, palette.dark ? 0.74 : 0.86),
          border: `1px solid ${alpha(palette.line, 0.9)}`,
          boxShadow: `0 ${18 * u}px ${44 * u}px ${alpha("#000000", palette.dark ? 0.22 : 0.07)}`,
          display: "flex",
          flexDirection: "column",
        }}
      >
        <div style={{ padding: `${20 * u}px ${32 * u}px`, background: `linear-gradient(90deg, ${alpha(accent, 0.2)}, transparent)`, borderBottom: `1px solid ${alpha(palette.line, 0.8)}`, display: "flex", alignItems: "center", gap: 16 * u }}>
          <span style={{ width: 5 * u, height: 32 * u, borderRadius: 99, background: accent }} />
          <span style={{ fontSize: 34 * u, fontWeight: 800, color: accent }}>{side.title || ""}</span>
        </div>
        <div style={{ flex: 1, display: "flex", flexDirection: "column", justifyContent: "center", padding: `${30 * u}px ${34 * u}px ${36 * u}px` }}>
          <div style={{ display: "flex", flexDirection: "column", gap: 26 * u }}>
            {(Array.isArray(side.items) && side.items.length ? side.items.map((v: any) => (typeof v === "string" ? v : v.label || v.text || "")) : []).filter(Boolean).map((item: string, i: number) => (
              <Rise key={i} delay={delay + 6 + i * 4} dy={16}>
                <div style={{ display: "flex", alignItems: "flex-start", gap: 16 * u, fontSize: (vertical ? 30 : item.length <= 8 ? 36 : 30) * u, lineHeight: 1.4, fontWeight: 600 }}>
                  <span style={{ flex: "0 0 auto", width: 10 * u, height: 10 * u, borderRadius: 99, background: accent, marginTop: 17 * u }} />
                  <span>{item}</span>
                </div>
              </Rise>
            ))}
          </div>
        </div>
      </div>
    </SlideIn>
  );
  return (
    <AbsoluteFill style={{ fontFamily: FONT, color: palette.fg, padding: vertical ? `${145 * u}px ${64 * u}px ${150 * u}px` : `${124 * u}px ${132 * u}px ${124 * u}px` }}>
      <div style={{ fontSize: 23 * u, letterSpacing: 3 * u, color: palette.accent, fontWeight: 700, marginBottom: 20 * u }}>
        {scene.eyebrow || "COMPARE"}
      </div>
      <Rise delay={0} dy={36}>
        <div style={{ fontSize: (vertical ? 56 : 68) * u, fontWeight: 800, lineHeight: 1.2 }}>{scene.title}</div>
      </Rise>
      {scene.subtitle ? <div style={{ marginTop: 16 * u, fontSize: 27 * u, color: palette.muted }}>{scene.subtitle}</div> : null}
      <div style={{ position: "relative", marginTop: 48 * u, display: "flex", flexDirection: vertical ? "column" : "row", gap: vertical ? 26 * u : 86 * u, flex: 1 }}>
        <Panel side={{ ...left, items: leftItems }} accent={palette.muted} delay={2} fromLeft={true} />
        <Panel side={{ ...right, items: rightItems }} accent={palette.accent} delay={4} fromLeft={false} />
        {!vertical ? (
          <div style={{ position: "absolute", left: "50%", top: "50%", transform: "translate(-50%, -50%)", zIndex: 3 }}>
            <Rise delay={6} dy={18}>
              <div style={{ width: 96 * u, height: 96 * u, borderRadius: "50%", background: `linear-gradient(135deg, ${palette.accent}, ${palette.accent2})`, color: palette.dark ? "#081018" : "#ffffff", display: "flex", alignItems: "center", justifyContent: "center", fontSize: 32 * u, fontWeight: 800, letterSpacing: 1 * u, boxShadow: `0 ${12 * u}px ${32 * u}px ${alpha(palette.accent, 0.42)}`, border: `${6 * u}px solid ${palette.bg}`, boxSizing: "border-box" }}>VS</div>
            </Rise>
          </div>
        ) : null}
      </div>
    </AbsoluteFill>
  );
}

function TimelineScene({ scene }: { scene: AnyRec }) {
  const frame = useCurrentFrame();
  const { width, height, fps } = useVideoConfig();
  const { palette } = SPEC;
  const u = width >= height ? width / 1920 : width / 1080;
  const vertical = height > width;
  const dur = Math.max(1, (scene.duration || 6.4) * fps);
  const p = interpolate(frame, [8, Math.max(24, dur * 0.78)], [0, 1], CLAMP);
  const rawItems = (scene.items || scene.steps || []).map((item: any, i: number) =>
    typeof item === "string" ? { title: item, desc: "" } : item,
  ).slice(0, 5);
  if (vertical) {
    return (
      <AbsoluteFill style={{ fontFamily: FONT, color: palette.fg, padding: `${140 * u}px ${72 * u}px ${150 * u}px` }}>
        <div style={{ fontSize: 23 * u, letterSpacing: 3 * u, color: palette.accent, fontWeight: 700, marginBottom: 20 * u }}>{scene.eyebrow || "ROADMAP"}</div>
        <Rise delay={0} dy={34}><div style={{ fontSize: 56 * u, fontWeight: 800, lineHeight: 1.2 }}>{scene.title}</div></Rise>
        <div style={{ marginTop: 54 * u, display: "flex", flexDirection: "column", gap: 26 * u }}>
          {rawItems.map((item: AnyRec, i: number) => (
            <Rise key={i} delay={8 + i * 6} dy={22}>
              <div style={{ display: "flex", gap: 24 * u }}>
                <div style={{ flex: "0 0 auto", width: 54 * u, height: 54 * u, borderRadius: "50%", background: `linear-gradient(135deg, ${palette.accent}, ${palette.accent2})`, color: palette.dark ? "#081018" : "#ffffff", display: "flex", alignItems: "center", justifyContent: "center", fontWeight: 800, fontSize: 24 * u, boxShadow: `0 ${8 * u}px ${22 * u}px ${alpha(palette.accent, 0.26)}` }}>{i + 1}</div>
                <div style={{ flex: 1, borderBottom: `1px solid ${alpha(palette.line, 0.8)}`, paddingBottom: 18 * u }}>
                  <div style={{ display: "flex", justifyContent: "space-between", gap: 16 * u, alignItems: "baseline" }}>
                    <span style={{ fontSize: 31 * u, fontWeight: 700 }}>{item.title || item.label}</span>
                    {item.time || item.date ? <span style={{ fontSize: 22 * u, color: palette.accent, fontWeight: 700 }}>{item.time || item.date}</span> : null}
                  </div>
                  {item.desc || item.text ? <div style={{ marginTop: 8 * u, fontSize: 23 * u, lineHeight: 1.45, color: palette.muted }}>{item.desc || item.text}</div> : null}
                </div>
              </div>
            </Rise>
          ))}
        </div>
      </AbsoluteFill>
    );
  }
  const gap = 26 * u;
  const totalW = width - 280 * u;
  const stepW = (totalW - gap * Math.max(0, rawItems.length - 1)) / Math.max(1, rawItems.length);
  return (
    <AbsoluteFill style={{ fontFamily: FONT, color: palette.fg, padding: `${132 * u}px ${140 * u}px ${130 * u}px` }}>
      <div style={{ fontSize: 23 * u, letterSpacing: 3 * u, color: palette.accent, fontWeight: 700, marginBottom: 20 * u }}>{scene.eyebrow || "ROADMAP"}</div>
      <Rise delay={0} dy={34}><div style={{ fontSize: 68 * u, fontWeight: 800, lineHeight: 1.2 }}>{scene.title}</div></Rise>
      {scene.subtitle ? <div style={{ marginTop: 16 * u, fontSize: 27 * u, color: palette.muted }}>{scene.subtitle}</div> : null}
      <div style={{ position: "relative", marginTop: 100 * u }}>
        <div style={{ position: "absolute", left: 20 * u, right: 20 * u, top: 27 * u, height: 4 * u, background: alpha(palette.fg, 0.12), borderRadius: 99 }} />
        <div style={{ position: "absolute", left: 20 * u, top: 27 * u, height: 4 * u, width: `calc(${p * 100}% - ${40 * u * p}px)`, background: `linear-gradient(90deg, ${palette.accent}, ${palette.accent2})`, borderRadius: 99 }} />
        <div style={{ display: "flex", gap, position: "relative" }}>
          {rawItems.map((item: AnyRec, i: number) => {
            const local = Math.max(0, Math.min(1, p * rawItems.length - i));
            return (
              <div key={i} style={{ width: stepW, opacity: 0.25 + local * 0.75, transform: `translateY(${(1 - local) * 18}px)` }}>
                <div style={{ width: 58 * u, height: 58 * u, borderRadius: "50%", background: local > 0.25 ? `linear-gradient(135deg, ${palette.accent}, ${palette.accent2})` : alpha(palette.fg, 0.18), color: palette.dark ? "#081018" : "#ffffff", display: "flex", alignItems: "center", justifyContent: "center", fontWeight: 800, fontSize: 25 * u, transform: `scale(${0.92 + local * 0.08})`, boxShadow: local > 0.25 ? `0 0 0 ${8 * u}px ${alpha(palette.accent, 0.16)}, 0 ${8 * u}px ${22 * u}px ${alpha(palette.accent, 0.28)}` : "none" }}>{i + 1}</div>
                <div style={{ marginTop: 28 * u, minHeight: 232 * u, position: "relative", overflow: "hidden", background: alpha(palette.card, 0.68), border: `1px solid ${alpha(palette.line, 0.85)}`, borderRadius: 20 * u, padding: `${26 * u}px ${24 * u}px` }}>
                  <div style={{ position: "absolute", left: 0, top: 0, right: 0, height: 4 * u, background: local > 0.25 ? `linear-gradient(90deg, ${palette.accent}, ${palette.accent2})` : "transparent" }} />
                  {item.time || item.date ? <div style={{ display: "inline-block", fontSize: 19 * u, fontWeight: 700, color: palette.accent, marginBottom: 10 * u, padding: `${4 * u}px ${12 * u}px`, borderRadius: 99, background: alpha(palette.accent, 0.12) }}>{item.time || item.date}</div> : null}
                  <div style={{ fontSize: 27 * u, fontWeight: 700, lineHeight: 1.35 }}>{item.title || item.label}</div>
                  {item.desc || item.text ? <div style={{ marginTop: 12 * u, fontSize: 21 * u, lineHeight: 1.5, color: palette.muted }}>{item.desc || item.text}</div> : null}
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </AbsoluteFill>
  );
}

function QuoteScene({ scene }: { scene: AnyRec }) {
  const frame = useCurrentFrame();
  const { width, height, fps } = useVideoConfig();
  const { palette } = SPEC;
  const u = width >= height ? width / 1920 : width / 1080;
  const vertical = height > width;
  const p = useEnter(fps, 0);
  const mark = useEnter(fps, 2);
  const drift = Math.sin(frame / 40) * 10;
  return (
    <AbsoluteFill style={{ fontFamily: FONT, color: palette.fg, padding: vertical ? `${190 * u}px ${72 * u}px ${170 * u}px` : `${150 * u}px ${210 * u}px ${140 * u}px`, justifyContent: "center", overflow: "hidden" }}>
      {scene.asset ? (
        <>
          <FitImg
            src={staticFile("assets/" + scene.asset)}
            style={{
              opacity: 0.28,
              transform: `scale(${1.06 + frame / Math.max(1, (scene.duration || 4.8) * fps) * 0.06})`,
            }}
          />
          <AbsoluteFill style={{ background: `linear-gradient(180deg, ${alpha(palette.bg, 0.74)} 0%, ${alpha(palette.bg, 0.88)} 100%)` }} />
        </>
      ) : (
        <div style={{ position: "absolute", width: vertical ? 640 * u : 820 * u, height: vertical ? 640 * u : 820 * u, left: vertical ? "18%" : "12%", top: "12%", borderRadius: "50%", background: `radial-gradient(circle, ${alpha(palette.accent, palette.dark ? 0.2 : 0.14)} 0%, transparent 68%)`, filter: "blur(22px)", transform: `translate(${drift}px, ${-drift * 0.5}px)` }} />
      )}
      <div style={{ position: "relative" }}>
        <div style={{ fontSize: 160 * u, lineHeight: 0.7, color: alpha(palette.accent, 0.5), fontWeight: 800, opacity: mark, transform: `scale(${0.86 + mark * 0.14})`, transformOrigin: "left bottom" }}>“</div>
        <div style={{ marginTop: 22 * u, fontSize: (vertical ? 52 : 66) * u, lineHeight: 1.4, fontWeight: 700, opacity: p, transform: `translateY(${(1 - p) * 26}px)`, maxWidth: vertical ? "100%" : 1360 * u }}>
          {scene.quote || scene.title}
        </div>
        {scene.author || scene.subtitle ? (
          <div style={{ marginTop: 42 * u, fontSize: 28 * u, color: palette.muted, display: "flex", alignItems: "center", gap: 18 * u, opacity: p }}>
            <span style={{ width: 44 * u, height: 3 * u, background: `linear-gradient(90deg, ${palette.accent}, ${palette.accent2})` }} />
            {scene.author || scene.subtitle}
          </div>
        ) : null}
      </div>
    </AbsoluteFill>
  );
}

function OutroScene({ scene }: { scene: AnyRec }) {
  const frame = useCurrentFrame();
  const { width, height, fps } = useVideoConfig();
  const { palette } = SPEC;
  const u = width >= height ? width / 1920 : width / 1080;
  const p = useEnter(fps, 0);
  const p2 = useEnter(fps, 8);
  // 退场/进场透明度交给 SceneSlot 的转场统一控制，片尾内部不再整层淡入，
  // 否则在故障/推挤转场重叠窗口会透出上一镜，出现双层重影。
  const subline = scene.subtitle || SPEC.subtitle || "";
  const brandText = String(SPEC.brand || "").toUpperCase();
  // 不再兜底「完 / THANK YOU」：那一帧是用户明确要求去掉的固定环节（2026-12-18）。
  // 没写 eyebrow、也没有品牌名时，这一行整块不渲染，片尾就只剩标题与副标题。
  const bottomMark = brandText && brandText !== String(subline).trim().toUpperCase()
    ? brandText
    : String(scene.eyebrow || "");
  const ringScale = 1 + Math.sin(frame / 22) * 0.025;
  const outroAsset = String(scene.asset || "");
  return (
    <AbsoluteFill style={{ fontFamily: FONT, color: palette.fg, padding: height > width ? `${200 * u}px ${72 * u}px ${180 * u}px` : `${170 * u}px ${180 * u}px ${150 * u}px`, justifyContent: "center", overflow: "hidden" }}>
      {outroAsset ? (
        <>
          <FitImg
            src={staticFile("assets/" + outroAsset)}
            position="center"
            style={{
              opacity: palette.dark ? 0.3 : 0.18,
              transform: `scale(${1.04 + Math.sin(frame / 80) * 0.015})`,
            }}
          />
          <div
            style={{
              position: "absolute",
              inset: 0,
              background: `linear-gradient(100deg, ${alpha(palette.bg, 0.96)} 0%, ${alpha(palette.bg, 0.8)} 55%, ${alpha(palette.bg, 0.5)} 100%)`,
            }}
          />
        </>
      ) : null}
      <div style={{ position: "absolute", right: height > width ? -170 * u : 80 * u, top: height > width ? 260 * u : -180 * u, width: height > width ? 520 * u : 720 * u, height: height > width ? 520 * u : 720 * u, borderRadius: "50%", border: `1px solid ${alpha(palette.accent, 0.18)}`, transform: `scale(${ringScale})` }}>
        <div style={{ position: "absolute", inset: 36 * u, borderRadius: "50%", border: `1px dashed ${alpha(palette.fg, 0.1)}` }} />
      </div>
      <div style={{ position: "absolute", left: height > width ? -140 * u : 120 * u, bottom: height > width ? 160 * u : -220 * u, width: 560 * u, height: 560 * u, borderRadius: "50%", background: `radial-gradient(circle, ${alpha(palette.accent, palette.dark ? 0.2 : 0.13)} 0%, transparent 68%)`, filter: "blur(18px)" }} />
      <div style={{ position: "relative" }}>
        <div style={{ width: 64 * u, height: 6 * u, background: `linear-gradient(90deg, ${palette.accent}, ${palette.accent2})`, borderRadius: 99, marginBottom: 30 * u, transform: `scaleX(${p})`, transformOrigin: "left center" }} />
        <div style={{ fontSize: (height > width ? 74 : 96) * u, fontWeight: 800, lineHeight: 1.14, opacity: p, transform: `translateY(${(1 - p) * 40}px)` }}>
          {scene.title || ""}
        </div>
        {subline ? (
          <div style={{ marginTop: 26 * u, fontSize: 31 * u, lineHeight: 1.55, color: palette.muted, maxWidth: 1180 * u, opacity: p2, transform: `translateY(${(1 - p2) * 18}px)` }}>
            {subline}
          </div>
        ) : null}
        <div style={{ marginTop: 46 * u, display: "flex", alignItems: "center", gap: 14 * u, opacity: p2 }}>
          {scene.cta ? (
            <span style={{ padding: `${14 * u}px ${30 * u}px`, borderRadius: 99, background: palette.accent, color: palette.dark ? "#081018" : "#ffffff", fontSize: 24 * u, fontWeight: 800, letterSpacing: 1 * u, boxShadow: `0 ${12 * u}px ${30 * u}px ${alpha(palette.accent, 0.3)}` }}>{scene.cta}</span>
          ) : null}
          {bottomMark ? (
            <span style={{ display: "flex", alignItems: "center", gap: 14 * u, fontSize: 22 * u, letterSpacing: 2 * u, color: palette.accent, fontWeight: 700 }}>
              <span style={{ width: 34 * u, height: 3 * u, background: palette.accent }} />
              {bottomMark}
            </span>
          ) : null}
        </div>
      </div>
    </AbsoluteFill>
  );
}

function SceneBody({ scene }: { scene: AnyRec }) {
  const type = String(scene.type || "point");
  if (type === "cover") return <CoverScene scene={scene} />;
  if (type === "stat") return <StatScene scene={scene} />;
  if (type === "chart") return <ChartScene scene={scene} />;
  if (type === "image") return <ImageScene scene={scene} />;
  if (type === "video") return <VideoScene scene={scene} />;
  if (type === "compare") return <CompareScene scene={scene} />;
  if (type === "timeline") return <TimelineScene scene={scene} />;
  if (type === "quote") return <QuoteScene scene={scene} />;
  if (type === "montage") return <MontageScene scene={scene} />;
  if (type === "split") return <SplitScene scene={scene} />;
  if (type === "outro") return <OutroScene scene={scene} />;
  return <PointScene scene={scene} />;
}

function SceneSlot({
  scene,
  index,
  total,
  framesTotal,
  activeStart,
  totalFrames,
  leadBefore,
  leadAfter,
  kind,
  nextKind,
}: {
  scene: AnyRec;
  index: number;
  total: number;
  framesTotal: number;
  activeStart: number;
  totalFrames: number;
  leadBefore: number;
  leadAfter: number;
  kind: string;
  nextKind: string;
}) {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const u = width >= height ? width / 1920 : width / 1080;
  const { palette } = SPEC;
  const dur = Math.max(1, Math.round((scene.duration || SCENE_SECONDS[scene.type] || 4.5) * fps));
  const enter = leadBefore > 0
    ? interpolate(frame, [0, Math.max(1, leadBefore)], [0, 1], { ...CLAMP, easing: EASE_OUT })
    : 1;
  const nextPush = ["push-left", "push-right", "push-up", "push-down"].includes(nextKind);
  const exit = kind === "fade" && leadAfter > 0 && !nextPush
    ? interpolate(frame, [Math.max(0, framesTotal - leadAfter), framesTotal], [1, 0], { ...CLAMP, easing: EASE_IN_OUT })
    : 1;
  const out = nextPush && leadAfter > 0
    ? interpolate(frame, [Math.max(0, framesTotal - leadAfter), framesTotal], [0, 1], { ...CLAMP, easing: EASE_IN_OUT })
    : 0;
  let outTransform = "none";
  if (nextPush && out > 0) {
    if (nextKind === "push-left") outTransform = `translateX(${-out * width}px)`;
    else if (nextKind === "push-right") outTransform = `translateX(${out * width}px)`;
    else if (nextKind === "push-up") outTransform = `translateY(${-out * height}px)`;
    else if (nextKind === "push-down") outTransform = `translateY(${out * height}px)`;
  }
  // 只有真正的淡入淡出才做双向透明；滑入/擦除/缩放/甩镜/复杂转场一律用不透明画面直接覆盖上一镜，
  // 否则两镜同时半透明会在转场重叠帧出现文字重影。
  let opacity = kind === "fade" ? Math.max(0, Math.min(1, enter * exit)) : 1;
  let transform = "none";
  let clipPath = "none";
  let filter = "none";
  let maskStyle: AnyRec = {};
  let flashOverlay = 0;
  if (kind === "zoom") {
    transform = `scale(${1 + (1 - enter) * 0.085 + (1 - exit) * 0.035})`;
  } else if (kind === "slide-left") {
    transform = `translateX(${(1 - enter) * width * 0.16 - (1 - exit) * width * 0.05}px)`;
  } else if (kind === "slide-right") {
    transform = `translateX(${-(1 - enter) * width * 0.16 + (1 - exit) * width * 0.05}px)`;
  } else if (kind === "slide-up") {
    transform = `translateY(${(1 - enter) * height * 0.12 - (1 - exit) * height * 0.04}px)`;
  } else if (kind === "slide-down") {
    transform = `translateY(${-(1 - enter) * height * 0.12 + (1 - exit) * height * 0.04}px)`;
  } else if (kind === "whip-left") {
    opacity = Math.max(0, exit);
    transform = `translateX(${(1 - enter) * width * 0.42}px)`;
    filter = `blur(${(1 - enter) * 16}px)`;
  } else if (kind === "whip-right") {
    opacity = Math.max(0, exit);
    transform = `translateX(${-(1 - enter) * width * 0.42}px)`;
    filter = `blur(${(1 - enter) * 16}px)`;
  } else if (kind === "wipe-left") {
    opacity = Math.max(0, exit);
    clipPath = `inset(0 0 0 ${Math.round((1 - enter) * 100)}%)`;
  } else if (kind === "wipe-up") {
    opacity = Math.max(0, exit);
    clipPath = `inset(${Math.round((1 - enter) * 100)}% 0 0 0)`;
  } else if (kind === "iris") {
    opacity = Math.max(0, exit);
    clipPath = `circle(${Math.max(0.5, enter * 78)}% at 50% 50%)`;
  } else if (kind === "cut") {
    opacity = 1;
  } else if (kind === "flip") {
    transform = `perspective(1600px) rotateY(${(1 - enter) * -88}deg) scale(${0.9 + 0.1 * enter})`;
    opacity = enter <= 0.001 ? 0 : 1;
  } else if (kind === "spin") {
    transform = `rotate(${(1 - enter) * -13}deg) scale(${0.78 + 0.22 * enter})`;
    opacity = enter <= 0.001 ? 0 : 1;
  } else if (kind === "zoom-blur") {
    transform = `scale(${1.28 - 0.28 * enter})`;
    filter = `blur(${(1 - enter) * 19}px)`;
    opacity = Math.min(1, enter * 2.8);
  } else if (kind === "glitch") {
    opacity = enter <= 0.001 ? 0 : 1;
    const band = (1 - enter) * 16;
    const odd = Math.floor(enter * 8) % 2 === 1;
    clipPath = `inset(${odd ? band : 0}% 0 ${odd ? 0 : band}% 0)`;
    transform = `translateX(${(1 - enter) * (odd ? 10 : -8)}px) scale(${1 + 0.015 * (1 - enter)})`;
    filter = "drop-shadow(5px 0 0 rgba(255,40,110,0.3)) drop-shadow(-5px 0 0 rgba(0,220,255,0.3))";
  } else if (kind === "blinds") {
    opacity = 1;
    const mask = "repeating-linear-gradient(90deg, #000 0 17%, transparent 17% 22%)";
    maskStyle = {
      maskImage: mask,
      WebkitMaskImage: mask,
      maskSize: `${Math.max(0, Math.round(enter * 100))}% 100%`,
      WebkitMaskSize: `${Math.max(0, Math.round(enter * 100))}% 100%`,
      maskRepeat: "no-repeat",
      WebkitMaskRepeat: "no-repeat",
    };
  } else if (kind === "flash") {
    opacity = enter <= 0.001 ? 0 : 1;
    transform = `scale(${1 + 0.025 * (1 - enter)})`;
    // 闪白做成短促的相机闪光而非半秒白屏：峰值 0.55、快速起落
    flashOverlay = Math.max(0, Math.pow(Math.sin(Math.min(1, enter) * Math.PI), 2) * 0.55);
  } else if (kind === "diagonal") {
    opacity = Math.max(0, exit);
    const q = enter * 100;
    clipPath = `polygon(0 0, ${Math.min(100, q * 2)}% 0, ${Math.max(0, q * 2 - 100)}% 100%, 0 100%)`;
  } else if (kind === "push-left") {
    transform = `translateX(${(1 - enter) * width}px)`;
  } else if (kind === "push-right") {
    transform = `translateX(${-(1 - enter) * width}px)`;
  } else if (kind === "push-up") {
    transform = `translateY(${(1 - enter) * height}px)`;
  } else if (kind === "push-down") {
    transform = `translateY(${-(1 - enter) * height}px)`;
  } else {
    transform = `scale(${1 + (1 - enter) * 0.025}) translateY(${(1 - enter) * 14}px)`;
  }
  const sceneType = String(scene.type);
  const isMedia = ["cover", "image", "video", "stat", "chart", "quote", "outro", "montage", "split"].includes(sceneType);
  const showChrome = !isMedia || sceneType === "cover";
  // 场景从名义起点（active）开始，不再把转场提前到 active - leadBefore：
  // 否则画面和场内动画会比分镜起点早 0.23–0.30 秒，配音按分镜起点 at 混入时
  // 听起来就是“音画稍微不同步”。转场改成在当前场景尾部向外延伸 leadAfter，
  // 与下一镜的前 leadBefore 重叠，总时长仍是各镜 duration 之和。
  const localActive = Math.max(0, Math.min(dur, frame));
  const progress = Math.max(0, Math.min(1, (activeStart + localActive) / Math.max(1, totalFrames)));
  const camProgress = Math.max(0, Math.min(1, localActive / Math.max(1, dur)));
  const rawCamera = String(scene.camera || "").toLowerCase();
  const textStrongCamera =
    TEXT_HEAVY_TYPES.has(sceneType) &&
    ["orbit", "handheld", "pulse", "pan-left", "pan-right", "tilt-up", "tilt-down"].includes(rawCamera);
  // R89：外层运镜会整层缩放/晃动，文字跟着亚像素抖动；统一关闭外层运镜，
  // 只保留 SceneBody 内部的图片层缓慢推拉（文字层不再被 transform）。
  const camTransform = "none";
  return (
    <AbsoluteFill style={{ transform: outTransform, overflow: "hidden" }}>
      <AbsoluteFill
        style={{
          opacity,
          transform,
          clipPath,
          filter,
          willChange: "transform, opacity, clip-path, filter",
          ...maskStyle,
        }}
      >
        <div style={{ position: "absolute", inset: 0, transform: camTransform, transformOrigin: "50% 50%" }}>
          {sceneType !== "cover" ? <Backdrop palette={palette} index={index} /> : null}
          <SceneBody scene={{ ...scene, _index: index + 1 }} />
        </div>
        <Letterbox />
        {showChrome ? (
          <>
            <div style={{ position: "absolute", left: width >= height ? 140 * u : 72 * u, top: 54 * u, fontFamily: FONT, fontSize: 19 * u, letterSpacing: 3 * u, fontWeight: 700, color: alpha(palette.fg, 0.55) }}>
              {SPEC.brand || SPEC.title}
            </div>
            <div style={{ position: "absolute", right: width >= height ? 140 * u : 72 * u, top: 54 * u, fontFamily: FONT, fontSize: 19 * u, letterSpacing: 2 * u, fontWeight: 700, color: alpha(palette.fg, 0.5) }}>
              {pad2(index + 1)} / {pad2(total)}
            </div>
          </>
        ) : null}
        <div style={{ position: "absolute", left: 0, right: 0, bottom: 0, height: 5 * u, background: alpha(palette.fg, 0.08) }}>
          <div style={{ height: "100%", width: `${progress * 100}%`, background: `linear-gradient(90deg, ${palette.accent}, ${palette.accent2})` }} />
        </div>
        {flashOverlay > 0 ? (
          <AbsoluteFill style={{ background: "#ffffff", opacity: flashOverlay, pointerEvents: "none" }} />
        ) : null}
      </AbsoluteFill>
    </AbsoluteFill>
  );
}

const FPS = SPEC.fps || 30;

function frameList() {
  const scenes = SPEC.scenes || [];
  const kinds = scenes.map((scene, i) => resolveTransition(scene, i, scenes.length));
  const leads = scenes.map((_, i) => {
    if (i === 0 || kinds[i] === "cut") return 0;
    // 转场时长克制：复杂转场 0.3s、基础转场 0.27-0.3s，不再用半秒长特效盖住内容
    const base = COMPLEX_TRANSITIONS.has(kinds[i]) ? Math.round(FPS * 0.3) : Math.round(FPS * 0.28);
    return Math.min(12, Math.max(7, base));
  });
  let active = 0;
  return scenes.map((scene, i) => {
    const dur = Math.max(FPS, Math.round((scene.duration || SCENE_SECONDS[scene.type] || 4.5) * FPS));
    const leadBefore = leads[i];
    const leadAfter = i < scenes.length - 1 ? leads[i + 1] : 0;
    const from = active;
    // 名义起点就是真实出现时间：声音按分镜起点落入时画面也开始进场。
    // 本镜在 active + dur 之后继续多留 leadAfter 帧做退场/被推走，与下一镜进场重叠。
    const frames = Math.max(1, dur + leadAfter);
    const item = { scene, from, frames, dur, activeStart: active, leadBefore, leadAfter, kind: kinds[i], nextKind: kinds[i + 1] || "" };
    active += dur;
    return item;
  });
}

function Deck() {
  const timeline = useMemo(() => frameList(), []);
  const totalFrames = useMemo(() => timeline.reduce((max, item) => Math.max(max, item.from + item.frames), 0), [timeline]);
  // 配乐不硬起硬落：0.6s 淡入、末尾 1s 淡出，给剪辑留呼吸，也避免收尾突然截断。
  const audioVolume = (f: number) => {
    const fadeIn = Math.min(1, f / Math.max(1, FPS * 0.6));
    const fadeOut = Math.min(1, (totalFrames - f) / Math.max(1, FPS * 1.0));
    return 0.32 * Math.max(0, Math.min(fadeIn, fadeOut));
  };
  return (
    <AbsoluteFill style={{ backgroundColor: SPEC.palette.bg, fontFamily: FONT }}>
      <Backdrop palette={SPEC.palette} index={0} />
      {timeline.map((item, i) => (
        <Sequence key={i} from={item.from} durationInFrames={item.frames}>
          <SceneSlot
            scene={item.scene}
            index={i}
            total={timeline.length}
            framesTotal={item.frames}
            activeStart={item.activeStart}
            totalFrames={totalFrames}
            leadBefore={item.leadBefore}
            leadAfter={item.leadAfter}
            kind={item.kind}
            nextKind={item.nextKind}
          />
        </Sequence>
      ))}
      <StyleAtmosphere />
      {SPEC.audio ? <Audio src={staticFile("assets/" + SPEC.audio)} volume={audioVolume} /> : null}
    </AbsoluteFill>
  );
}

const TOTAL_FRAMES = frameList().reduce((max, item) => Math.max(max, item.from + item.frames), 0);

export const RemotionRoot = () => {
  return (
    <Composition
      id="main"
      component={Deck}
      durationInFrames={TOTAL_FRAMES}
      fps={FPS}
      width={SPEC.width}
      height={SPEC.height}
    />
  );
};