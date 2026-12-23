import React from "react";
import {
  AbsoluteFill,
  Audio,
  Composition,
  Img,
  OffthreadVideo,
  Sequence,
  interpolate,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";

const SPEC = __SPEC__ as any;
const FPS = Number(SPEC.fps || 30);
const W = Number(SPEC.width || 1920);
const H = Number(SPEC.height || 1080);

// 学术杂志视觉语言：米白纸张、墨色正文、朱砂强调、细分隔线。
// 所有文字只做透明度淡入，不做位移/缩放/运镜——彻底消除讲解视频的字幕抖动。
const DARK = !!SPEC.dark;
// 同一套杂志版式支持纸感浅色与深色科技两套主题：宣传片走深色，知识讲解走米白。
const C = DARK
  ? {
      paper: "#0D1117",
      paper2: "#161C25",
      ink: "#F2F0EA",
      soft: "#B7C0CC",
      muted: "#7D8896",
      red: "#FF5A36",
      teal: "#3FB8A8",
      blue: "#6699FF",
      line: "#28313D",
      white: "#FFFFFF",
    }
  : {
      paper: "#F4EFE6",
      paper2: "#EAE2D3",
      ink: "#1A222C",
      soft: "#4E5863",
      muted: "#7A828C",
      red: "#B4432D",
      teal: "#2A6B66",
      blue: "#2F5C8A",
      line: "#D3C9B8",
      white: "#FFFFFF",
    };
const SERIF = "'Noto Serif SC','Source Han Serif SC','SimSun',serif";
const SANS = "'Microsoft YaHei','PingFang SC','Noto Sans SC',sans-serif";
const CLAMP = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;

const fadeIn = (f: number, len = 10) => interpolate(f, [0, len], [0, 1], CLAMP);
const rise = (f: number, delay = 0, len = 10) => interpolate(f, [delay, delay + len], [0, 1], CLAMP);
const sceneOpacity = (f: number, total: number, edge = 7) =>
  Math.min(interpolate(f, [0, edge], [0, 1], CLAMP), interpolate(f, [total - edge, total], [1, 0], CLAMP));

const assetSrc = (asset?: string) => {
  if (!asset) return "";
  if (/^https?:\/\//i.test(asset) || asset.startsWith("/")) return asset;
  return staticFile("assets/" + asset);
};

const isVideo = (asset?: string) => !!asset && /\.(mp4|mov|webm|m4v)$/i.test(asset);

const Media: React.FC<{ asset?: string; fit?: "cover" | "contain"; style?: React.CSSProperties }> = ({ asset, fit = "cover", style }) => {
  const src = assetSrc(asset);
  if (!src) return null;
  if (isVideo(asset)) {
    return <OffthreadVideo src={src} muted style={{ width: "100%", height: "100%", objectFit: fit, ...style }} />;
  }
  return <Img src={src} style={{ width: "100%", height: "100%", objectFit: fit, display: "block", ...style }} />;
};

const Eyebrow: React.FC<{ children: React.ReactNode; color?: string }> = ({ children, color = C.red }) => (
  <div style={{ fontFamily: SANS, fontSize: 19, letterSpacing: "0.22em", color, fontWeight: 700, textTransform: "uppercase" }}>
    {children}
  </div>
);

const Rule: React.FC<{ width?: number | string; color?: string; height?: number }> = ({ width = 96, color = C.red, height = 5 }) => (
  <div style={{ width, height, background: color, marginTop: 24, marginBottom: 28 }} />
);

const PageMark: React.FC<{ index: number; total: number; light?: boolean }> = ({ index, total, light }) => (
  <div
    style={{
      position: "absolute",
      right: 64,
      bottom: 40,
      fontFamily: SANS,
      fontSize: 18,
      letterSpacing: "0.14em",
      color: light ? "rgba(255,255,255,0.72)" : C.muted,
    }}
  >
    {String(index + 1).padStart(2, "0")} / {String(total).padStart(2, "0")}
  </div>
);

// ---------------------------------------------------------------------------
// 二阶系统阶跃响应曲线（解析解，非贴图）
// ---------------------------------------------------------------------------

function stepPoints(zeta: number, xMax: number, n = 180): [number, number][] {
  const pts: [number, number][] = [];
  for (let i = 0; i <= n; i++) {
    const t = (i / n) * xMax;
    let y = 1;
    if (zeta <= 0.001) {
      y = 1 - Math.cos(t);
    } else if (zeta < 0.999) {
      const wd = Math.sqrt(1 - zeta * zeta);
      y = 1 - (Math.exp(-zeta * t) / wd) * Math.sin(wd * t + Math.acos(zeta));
    } else if (Math.abs(zeta - 1) < 0.01) {
      y = 1 - Math.exp(-t) * (1 + t);
    } else {
      const s = Math.sqrt(zeta * zeta - 1);
      const r1 = -zeta + s;
      const r2 = -zeta - s;
      y = 1 + (r2 * Math.exp(r1 * t) - r1 * Math.exp(r2 * t)) / (r1 - r2);
    }
    pts.push([t, y]);
  }
  return pts;
}

function polyline(points: [number, number][], xMax: number, yMax: number, w: number, h: number, pad = 18): string {
  return points
    .map(([x, y], i) => {
      const px = pad + (x / xMax) * (w - pad * 2);
      const py = h - pad - (Math.max(0, Math.min(yMax, y)) / yMax) * (h - pad * 2);
      return `${i === 0 ? "M" : "L"}${px.toFixed(2)},${py.toFixed(2)}`;
    })
    .join(" ");
}

function zetaName(z: number): string {
  if (z <= 0.02) return "无阻尼";
  if (z < 0.995) return "欠阻尼";
  if (Math.abs(z - 1) < 0.02) return "临界阻尼";
  return "过阻尼";
}

const PlotChart: React.FC<{ plot: any; progress: number }> = ({ plot, progress }) => {
  const w = 1080;
  const h = 760;
  const xMax = Number(plot.x_max || 20);
  const series: any[] = plot.series || [];
  const computed = series.map((s) => {
    const zeta = Number(s.zeta ?? 0.3);
    const pts = Array.isArray(s.points) && s.points.length > 1 ? (s.points as [number, number][]) : stepPoints(zeta, xMax);
    return { ...s, zeta, pts };
  });
  const maxY = Math.max(1.1, ...computed.map((s) => Math.max(...s.pts.map((p) => p[1])))) * 1.06;
  const yTicks = maxY > 1.8 ? [0, 0.5, 1, 1.5, 2] : [0, 0.5, 1, 1.5];
  const colors = [C.red, C.blue, C.teal, "#8B6B2E", C.ink];
  const padX = 76;
  const padY = 34;
  const px = (x: number) => padX + (x / xMax) * (w - padX - 26);
  const py = (y: number) => h - padY - (Math.max(0, y) / maxY) * (h - padY - 26);
  return (
    <div style={{ width: w, height: h, position: "relative" }}>
      <svg width={w} height={h} viewBox={`0 0 ${w} ${h}`}>
        <rect x={0} y={0} width={w} height={h} fill="#FBF7EF" stroke={C.line} strokeWidth={1.5} />
        {[0, 4, 8, 12, 16, 20].filter((t) => t <= xMax).map((t) => (
          <g key={`gx-${t}`}>
            <line x1={px(t)} y1={padY} x2={px(t)} y2={h - padY} stroke={C.line} strokeWidth={1} strokeDasharray="3 5" />
            <text x={px(t)} y={h - 10} fontFamily={SANS} fontSize={17} fill={C.muted} textAnchor="middle">
              {t}
            </text>
          </g>
        ))}
        {yTicks.filter((t) => t <= maxY).map((t) => (
          <g key={`gy-${t}`}>
            <line x1={padX} y1={py(t)} x2={w - 26} y2={py(t)} stroke={C.line} strokeWidth={1} strokeDasharray="3 5" />
            <text x={padX - 12} y={py(t) + 6} fontFamily={SANS} fontSize={17} fill={C.muted} textAnchor="end">
              {t}
            </text>
          </g>
        ))}
        <line x1={padX} y1={h - padY} x2={w - 26} y2={h - padY} stroke={C.ink} strokeWidth={2} />
        <line x1={padX} y1={padY} x2={padX} y2={h - padY} stroke={C.ink} strokeWidth={2} />
        <text x={w / 2} y={h - 10} fontFamily={SANS} fontSize={17} fill={C.soft} textAnchor="middle" dx={36}>
          {String(plot.x_label || "时间 t (s)")}
        </text>
        <text
          x={18}
          y={h / 2}
          fontFamily={SANS}
          fontSize={17}
          fill={C.soft}
          textAnchor="middle"
          transform={`rotate(-90 18 ${h / 2})`}
        >
          {String(plot.y_label || "输出 y(t)")}
        </text>
        {/* 目标值 y=1 参考线 */}
        <line x1={padX} y1={py(1)} x2={w - 26} y2={py(1)} stroke={C.ink} strokeWidth={1.2} strokeDasharray="8 6" opacity={0.45} />
        {computed.map((s, i) => {
          const d = polyline(s.pts, xMax, maxY, w, h, 0);
          return (
            <path
              key={i}
              d={d}
              fill="none"
              stroke={s.color || colors[i % colors.length]}
              strokeWidth={s.width || 4.5}
              strokeLinecap="round"
              pathLength={1}
              strokeDasharray={1}
              strokeDashoffset={1 - progress}
            />
          );
        })}
      </svg>
      <div style={{ position: "absolute", right: 22, top: 18, display: "flex", flexDirection: "column", gap: 9, background: "rgba(251,247,239,0.92)", padding: "12px 16px", border: `1px solid ${C.line}` }}>
        {computed.map((s, i) => (
          <div key={i} style={{ display: "flex", alignItems: "center", gap: 10, fontFamily: SANS, fontSize: 19, color: C.ink }}>
            <span style={{ width: 28, height: 5, background: s.color || colors[i % colors.length], display: "inline-block" }} />
            <span>{String(s.label || `ζ=${s.zeta} ${zetaName(s.zeta)}`)}</span>
          </div>
        ))}
      </div>
    </div>
  );
};

// ---------------------------------------------------------------------------
// Scenes
// ---------------------------------------------------------------------------

const Cover: React.FC<{ s: any; f: number; idx: number; total: number }> = ({ s, f, idx, total }) => {
  const showImage = !!s.asset;
  return (
    <AbsoluteFill style={{ background: C.paper }}>
      <div style={{ position: "absolute", left: 0, top: 0, width: 16, height: H, background: C.red }} />
      <div style={{ position: "absolute", left: 108, top: 124, width: showImage ? 980 : 1320 }}>
        <div style={{ opacity: fadeIn(f, 12) }}>
          <Eyebrow>{s.eyebrow || "知识讲解"}</Eyebrow>
        </div>
        <div style={{ opacity: rise(f, 3, 14), marginTop: 34 }}>
          <div style={{ fontFamily: SERIF, fontWeight: 700, color: C.ink, fontSize: s.title && s.title.length > 14 ? 88 : 108, lineHeight: 1.12 }}>
            {s.title}
          </div>
        </div>
        <div style={{ opacity: rise(f, 12, 12) }}>
          <Rule width={132} />
        </div>
        {s.subtitle ? (
          <div style={{ opacity: rise(f, 18, 12), fontFamily: SANS, fontSize: 32, lineHeight: 1.5, color: C.soft, maxWidth: 900 }}>
            {s.subtitle}
          </div>
        ) : null}
      </div>
      {showImage ? (
        <div style={{ position: "absolute", right: 76, top: 118, width: 640, height: 760, overflow: "hidden", border: `1px solid ${C.line}`, background: C.paper2 }}>
          <Media asset={s.asset} />
        </div>
      ) : (
        <div style={{ position: "absolute", right: 80, top: 310, opacity: 0.9 }}>
          <svg width="560" height="360" viewBox="0 0 560 360">
            {[0.2, 0.5, 1.5].map((z, i) => (
              <path
                key={z}
                d={polyline(stepPoints(z, 20), 20, 2.15, 560, 360, 22)}
                fill="none"
                stroke={[C.red, C.blue, C.ink][i]}
                strokeWidth={i === 0 ? 4 : 2.5}
                opacity={0.82}
              />
            ))}
            <line x1={22} y1={338} x2={540} y2={338} stroke={C.line} strokeWidth={2} />
            <line x1={22} y1={20} x2={22} y2={338} stroke={C.line} strokeWidth={2} />
          </svg>
        </div>
      )}
      <PageMark index={idx} total={total} />
    </AbsoluteFill>
  );
};

const Chapter: React.FC<{ s: any; f: number; idx: number; total: number }> = ({ s, f, idx, total }) => {
  const num = s.number || String(idx).padStart(2, "0");
  return (
    <AbsoluteFill style={{ background: C.paper }}>
      <div style={{ position: "absolute", left: 110, top: 230, display: "flex", alignItems: "flex-end", gap: 42 }}>
        <div style={{ fontFamily: SERIF, fontSize: 230, lineHeight: 0.9, color: C.red, opacity: 0.92 }}>{num}</div>
        <div style={{ paddingBottom: 22, opacity: fadeIn(f, 10) }}>
          <div style={{ fontFamily: SERIF, fontSize: 76, fontWeight: 700, color: C.ink }}>{s.title}</div>
          {s.subtitle ? <div style={{ fontFamily: SANS, fontSize: 28, color: C.soft, marginTop: 20 }}>{s.subtitle}</div> : null}
        </div>
      </div>
      <div style={{ position: "absolute", left: 110, right: 110, bottom: 150, height: 1.5, background: C.line }} />
      <PageMark index={idx} total={total} />
    </AbsoluteFill>
  );
};

const Statement: React.FC<{ s: any; f: number; idx: number; total: number }> = ({ s, f, idx, total }) => {
  const bullets: string[] = s.bullets || [];
  return (
    <AbsoluteFill style={{ background: C.paper }}>
      <div style={{ position: "absolute", left: 108, top: 108 }}>
        <Eyebrow>{s.eyebrow || "要点"}</Eyebrow>
      </div>
      <div style={{ position: "absolute", left: 108, right: 108, top: 196, bottom: 120, display: "flex", gap: 60 }}>
        <div style={{ flex: 1, display: "flex", flexDirection: "column", justifyContent: "center" }}>
          <div style={{ opacity: fadeIn(f, 12), fontFamily: SERIF, fontWeight: 700, fontSize: s.title && s.title.length > 20 ? 58 : 72, lineHeight: 1.28, color: C.ink }}>
            {s.title}
          </div>
          <div style={{ opacity: rise(f, 8, 12) }}>
            <Rule width={110} />
          </div>
          {s.subtitle ? (
            <div style={{ opacity: rise(f, 12, 12), fontFamily: SANS, fontSize: 30, lineHeight: 1.55, color: C.soft, maxWidth: 1050 }}>{s.subtitle}</div>
          ) : null}
        </div>
      </div>
      {bullets.length > 0 ? (
        <div style={{ position: "absolute", left: 108, right: 108, bottom: 96, display: "flex", gap: 38 }}>
          {bullets.slice(0, 4).map((b, i) => (
            <div key={i} style={{ opacity: rise(f, 14 + i * 5, 10), flex: 1, borderTop: `2px solid ${i === 0 ? C.red : C.line}`, paddingTop: 16 }}>
              <div style={{ fontFamily: SANS, fontSize: 20, color: C.muted, fontWeight: 700 }}>{String(i + 1).padStart(2, "0")}</div>
              <div style={{ fontFamily: SANS, fontSize: 24, lineHeight: 1.42, color: C.ink, marginTop: 8 }}>{b}</div>
            </div>
          ))}
        </div>
      ) : null}
      <PageMark index={idx} total={total} />
    </AbsoluteFill>
  );
};

const Point: React.FC<{ s: any; f: number; idx: number; total: number }> = ({ s, f, idx, total }) => {
  const bullets: string[] = s.bullets || [];
  const hasImage = !!s.asset;
  return (
    <AbsoluteFill style={{ background: C.paper }}>
      <div style={{ position: "absolute", left: 108, top: 100, width: hasImage ? 980 : 1680 }}>
        <div style={{ opacity: fadeIn(f, 10) }}>
          <Eyebrow>{s.eyebrow || "解析"}</Eyebrow>
        </div>
        <div style={{ opacity: fadeIn(f, 11), fontFamily: SERIF, fontWeight: 700, fontSize: 64, lineHeight: 1.18, color: C.ink, marginTop: 16 }}>
          {s.title}
        </div>
        {s.subtitle ? (
          <div style={{ opacity: rise(f, 7, 10), fontFamily: SANS, fontSize: 28, lineHeight: 1.5, color: C.soft, marginTop: 14 }}>{s.subtitle}</div>
        ) : null}
      </div>
      <div style={{ position: "absolute", left: 108, top: 336, width: hasImage ? 930 : 1130 }}>
        {bullets.slice(0, 5).map((b, i) => (
          <div
            key={i}
            style={{
              opacity: rise(f, 12 + i * 6, 10),
              display: "flex",
              gap: 24,
              alignItems: "flex-start",
              padding: "28px 0",
              borderTop: i === 0 ? `2px solid ${C.red}` : `1px solid ${C.line}`,
            }}
          >
            <div style={{ fontFamily: SERIF, fontSize: 36, color: C.red, minWidth: 58 }}>{String(i + 1).padStart(2, "0")}</div>
            <div style={{ fontFamily: SANS, fontSize: 34, lineHeight: 1.45, color: C.ink }}>{b}</div>
          </div>
        ))}
      </div>
      {hasImage ? (
        <div style={{ position: "absolute", right: 76, top: 104, width: 650, height: 770, overflow: "hidden", border: `1px solid ${C.line}` }}>
          <Media asset={s.asset} style={{ transform: `scale(${interpolate(f, [0, 240], [1.035, 1], CLAMP)})` }} />
        </div>
      ) : null}
      {hasImage && s.subtitle ? (
        <div style={{ position: "absolute", right: 76, top: 892, width: 650, fontFamily: SANS, fontSize: 20, color: C.muted, lineHeight: 1.4 }}>
          {s.subtitle}
        </div>
      ) : null}
      {!hasImage ? (
        <div style={{ position: "absolute", right: 88, top: 330, width: 560, textAlign: "right" }}>
          <div style={{ fontFamily: SERIF, fontSize: 330, lineHeight: 1, color: "transparent", WebkitTextStroke: `2px ${C.line}`, opacity: 0.9 }}>
            {String(idx + 1).padStart(2, "0")}
          </div>
          <div style={{ width: 200, height: 6, background: C.red, marginLeft: "auto", marginTop: 26 }} />
          <div style={{ fontFamily: SANS, fontSize: 20, letterSpacing: "0.32em", color: C.muted, marginTop: 18 }}>
            KEY POINT · {String(idx + 1).padStart(2, "0")}
          </div>
        </div>
      ) : null}
      <PageMark index={idx} total={total} />
    </AbsoluteFill>
  );
};

const ImageScene: React.FC<{ s: any; f: number; idx: number; total: number }> = ({ s, f, idx, total }) => {
  const bullets: string[] = s.bullets || [];
  const right = idx % 2 === 0;
  const imgStyle: React.CSSProperties = {
    position: "absolute",
    top: 0,
    width: "55%",
    height: "100%",
    overflow: "hidden",
    background: C.paper2,
    [right ? "right" : "left"]: 0,
  } as React.CSSProperties;
  const textStyle: React.CSSProperties = {
    position: "absolute",
    top: 112,
    width: "37%",
    [right ? "left" : "right"]: 76,
  } as React.CSSProperties;
  return (
    <AbsoluteFill style={{ background: C.paper }}>
      <div style={imgStyle}>
        <Media asset={s.asset} style={{ transform: `scale(${interpolate(f, [0, 240], [1.04, 1], CLAMP)})` }} />
      </div>
      <div style={textStyle}>
        <Eyebrow>{s.eyebrow || "图解"}</Eyebrow>
        <div style={{ fontFamily: SERIF, fontSize: 56, fontWeight: 700, lineHeight: 1.22, color: C.ink, marginTop: 18 }}>{s.title}</div>
        <Rule width={90} />
        {s.subtitle ? <div style={{ fontFamily: SANS, fontSize: 26, lineHeight: 1.5, color: C.soft }}>{s.subtitle}</div> : null}
        <div style={{ marginTop: 30 }}>
          {bullets.slice(0, 4).map((b, i) => (
            <div key={i} style={{ opacity: rise(f, 12 + i * 6, 10), fontFamily: SANS, fontSize: 26, lineHeight: 1.45, color: C.ink, padding: "14px 0", borderTop: i === 0 ? `2px solid ${C.red}` : `1px solid ${C.line}` }}>
              {b}
            </div>
          ))}
        </div>
      </div>
      <PageMark index={idx} total={total} />
    </AbsoluteFill>
  );
};

const PlotScene: React.FC<{ s: any; f: number; idx: number; total: number }> = ({ s, f, idx, total }) => {
  const bullets: string[] = s.bullets || [];
  const progress = interpolate(f, [8, 80], [0, 1], CLAMP);
  return (
    <AbsoluteFill style={{ background: C.paper }}>
      <div style={{ position: "absolute", left: 76, top: 74 }}>
        <Eyebrow>{s.eyebrow || "响应曲线"}</Eyebrow>
      </div>
      <div style={{ position: "absolute", left: 76, top: 124, width: 1080 }}>
        <PlotChart plot={s.plot || {}} progress={progress} />
      </div>
      <div style={{ position: "absolute", right: 76, top: 128, width: 620 }}>
        <div style={{ fontFamily: SERIF, fontWeight: 700, fontSize: 58, lineHeight: 1.22, color: C.ink }}>{s.title}</div>
        <Rule width={92} />
        {s.subtitle ? <div style={{ fontFamily: SANS, fontSize: 27, lineHeight: 1.55, color: C.soft }}>{s.subtitle}</div> : null}
        <div style={{ marginTop: 26 }}>
          {bullets.slice(0, 4).map((b, i) => (
            <div key={i} style={{ opacity: rise(f, 16 + i * 7, 10), display: "flex", gap: 16, padding: "14px 0", borderTop: i === 0 ? `2px solid ${C.red}` : `1px solid ${C.line}` }}>
              <div style={{ width: 8, height: 8, background: C.red, marginTop: 13, flex: "0 0 auto" }} />
              <div style={{ fontFamily: SANS, fontSize: 25, lineHeight: 1.48, color: C.ink }}>{b}</div>
            </div>
          ))}
        </div>
      </div>
      <div style={{ position: "absolute", left: 76, bottom: 40, fontFamily: SANS, fontSize: 19, color: C.muted }}>
        {String((s.plot && s.plot.note) || "二阶系统单位阶跃响应 · 解析求解")}
      </div>
      <PageMark index={idx} total={total} />
    </AbsoluteFill>
  );
};

const CompareScene: React.FC<{ s: any; f: number; idx: number; total: number }> = ({ s, f, idx, total }) => {
  const left = s.left || { title: "A", items: [] };
  const right = s.right || { title: "B", items: [] };
  return (
    <AbsoluteFill style={{ background: C.paper }}>
      <div style={{ position: "absolute", left: 108, top: 94, right: 108 }}>
        <Eyebrow>{s.eyebrow || "对照"}</Eyebrow>
        <div style={{ fontFamily: SERIF, fontWeight: 700, fontSize: 60, color: C.ink, marginTop: 14 }}>{s.title}</div>
      </div>
      <div style={{ position: "absolute", left: 108, right: 108, top: 282, bottom: 110, display: "flex", gap: 56 }}>
        {[left, right].map((panel, side) => (
          <div key={side} style={{ flex: 1, borderTop: `5px solid ${side === 0 ? C.red : C.teal}`, paddingTop: 24 }}>
            <div style={{ fontFamily: SERIF, fontSize: 42, fontWeight: 700, color: side === 0 ? C.red : C.teal }}>{panel.title}</div>
            <div style={{ marginTop: 20 }}>
              {(panel.items || []).slice(0, 4).map((it: string, i: number) => (
                <div key={i} style={{ opacity: rise(f, 12 + i * 6, 9), fontFamily: SANS, fontSize: 28, lineHeight: 1.5, color: C.ink, padding: "16px 0", borderBottom: `1px solid ${C.line}` }}>
                  {it}
                </div>
              ))}
            </div>
          </div>
        ))}
      </div>
      <div style={{ position: "absolute", left: "50%", top: 300, bottom: 140, width: 1.5, background: C.line }} />
      <PageMark index={idx} total={total} />
    </AbsoluteFill>
  );
};

const ChartScene: React.FC<{ s: any; f: number; idx: number; total: number }> = ({ s, f, idx, total }) => {
  const items: any[] = s.items || [];
  const nums = items.map((it) => parseFloat(String(it.value ?? it.stat ?? "0").replace(/[^0-9.\-]/g, "")) || 0);
  const max = Math.max(1, ...nums);
  return (
    <AbsoluteFill style={{ background: C.paper }}>
      <div style={{ position: "absolute", left: 108, top: 96, right: 108 }}>
        <Eyebrow>{s.eyebrow || "数据"}</Eyebrow>
        <div style={{ fontFamily: SERIF, fontWeight: 700, fontSize: 60, color: C.ink, marginTop: 14 }}>{s.title}</div>
        {s.subtitle ? <div style={{ fontFamily: SANS, fontSize: 27, color: C.soft, marginTop: 12 }}>{s.subtitle}</div> : null}
      </div>
      <div style={{ position: "absolute", left: 108, right: 108, top: 300, bottom: 120, display: "flex", flexDirection: "column", justifyContent: "center", gap: 28 }}>
        {items.slice(0, 6).map((it, i) => {
          const label = String(it.label || it.title || it.text || "");
          const val = nums[i] || 0;
          const w = interpolate(f, [10 + i * 5, 55 + i * 5], [0, Math.max(4, (val / max) * 100)], CLAMP);
          return (
            <div key={i} style={{ display: "flex", alignItems: "center", gap: 28 }}>
              <div style={{ width: 390, fontFamily: SANS, fontSize: 27, color: C.ink, textAlign: "right" }}>{label}</div>
              <div style={{ flex: 1, height: 42, background: C.paper2, position: "relative" }}>
                <div style={{ position: "absolute", left: 0, top: 0, height: 42, width: `${w}%`, background: i === 0 ? C.red : C.teal }} />
              </div>
              <div style={{ width: 200, fontFamily: SERIF, fontSize: 32, color: C.ink, fontWeight: 700 }}>{String(it.value ?? it.stat ?? "")}</div>
            </div>
          );
        })}
      </div>
      <PageMark index={idx} total={total} />
    </AbsoluteFill>
  );
};

const TimelineScene: React.FC<{ s: any; f: number; idx: number; total: number }> = ({ s, f, idx, total }) => {
  const items: any[] = s.items || [];
  return (
    <AbsoluteFill style={{ background: C.paper }}>
      <div style={{ position: "absolute", left: 108, top: 96, right: 108 }}>
        <Eyebrow>{s.eyebrow || "步骤"}</Eyebrow>
        <div style={{ fontFamily: SERIF, fontWeight: 700, fontSize: 60, color: C.ink, marginTop: 14 }}>{s.title}</div>
      </div>
      <div style={{ position: "absolute", left: 108, right: 108, top: 300, bottom: 140, display: "flex", gap: 30 }}>
        {items.slice(0, 5).map((it, i) => (
          <div key={i} style={{ opacity: rise(f, 10 + i * 7, 10), flex: 1, borderTop: `3px solid ${i === 0 ? C.red : C.ink}`, paddingTop: 22, position: "relative" }}>
            <div style={{ fontFamily: SERIF, fontSize: 40, fontWeight: 700, color: i === 0 ? C.red : C.ink }}>{it.label || it.time || String(i + 1)}</div>
            <div style={{ fontFamily: SANS, fontSize: 28, fontWeight: 700, color: C.ink, marginTop: 14 }}>{it.title || ""}</div>
            {it.desc || it.text ? <div style={{ fontFamily: SANS, fontSize: 23, lineHeight: 1.48, color: C.soft, marginTop: 12 }}>{it.desc || it.text}</div> : null}
          </div>
        ))}
      </div>
      <PageMark index={idx} total={total} />
    </AbsoluteFill>
  );
};

const QuoteScene: React.FC<{ s: any; f: number; idx: number; total: number }> = ({ s, f, idx, total }) => (
  <AbsoluteFill style={{ background: C.paper }}>
    <div style={{ position: "absolute", left: 130, right: 130, top: 230, textAlign: "center", opacity: fadeIn(f, 12) }}>
      <div style={{ fontFamily: SERIF, fontSize: 120, color: C.red, lineHeight: 0.8 }}>“</div>
      <div style={{ fontFamily: SERIF, fontWeight: 700, fontSize: 62, lineHeight: 1.42, color: C.ink }}>{s.quote || s.title}</div>
      {s.author ? <div style={{ fontFamily: SANS, fontSize: 25, color: C.muted, marginTop: 30 }}>— {s.author}</div> : null}
    </div>
    <PageMark index={idx} total={total} />
  </AbsoluteFill>
);

const Closing: React.FC<{ s: any; f: number; idx: number; total: number }> = ({ s, f, idx, total }) => (
  <AbsoluteFill style={{ background: DARK ? C.paper2 : C.ink }}>
    <div style={{ position: "absolute", left: 108, top: 0, bottom: 0, width: 16, background: C.red }} />
    <div style={{ position: "absolute", left: 120, right: 120, top: "50%", transform: "translateY(-50%)", opacity: fadeIn(f, 12) }}>
      <div style={{ fontFamily: SERIF, fontWeight: 700, fontSize: s.title && s.title.length > 18 ? 66 : 86, lineHeight: 1.28, color: DARK ? C.ink : C.white }}>{s.title}</div>
      <Rule width={126} color={C.red} />
      {s.subtitle ? <div style={{ fontFamily: SANS, fontSize: 30, lineHeight: 1.5, color: DARK ? C.soft : "rgba(255,255,255,0.78)" }}>{s.subtitle}</div> : null}
    </div>
    <PageMark index={idx} total={total} light={!DARK} />
  </AbsoluteFill>
);

const SceneBody: React.FC<{ s: any; f: number; idx: number; total: number }> = ({ s, f, idx, total }) => {
  switch (s.type) {
    case "cover":
      return <Cover s={s} f={f} idx={idx} total={total} />;
    case "chapter":
      return <Chapter s={s} f={f} idx={idx} total={total} />;
    case "plot":
      return <PlotScene s={s} f={f} idx={idx} total={total} />;
    case "image":
      return <ImageScene s={s} f={f} idx={idx} total={total} />;
    case "compare":
      return <CompareScene s={s} f={f} idx={idx} total={total} />;
    case "chart":
      return <ChartScene s={s} f={f} idx={idx} total={total} />;
    case "timeline":
      return <TimelineScene s={s} f={f} idx={idx} total={total} />;
    case "quote":
      return <QuoteScene s={s} f={f} idx={idx} total={total} />;
    case "outro":
    case "closing":
      return <Closing s={s} f={f} idx={idx} total={total} />;
    case "statement":
      return <Statement s={s} f={f} idx={idx} total={total} />;
    case "point":
    default:
      return <Point s={s} f={f} idx={idx} total={total} />;
  }
};

const Timeline: React.FC<{ s: any; f: number; dur: number; idx: number; total: number }> = ({ s, f, dur, idx, total }) => {
  const opacity = sceneOpacity(f, dur, 7);
  return (
    <AbsoluteFill style={{ opacity }}>
      <SceneBody s={s} f={f} idx={idx} total={total} />
    </AbsoluteFill>
  );
};

const ProgressBar: React.FC<{ totalFrames: number }> = ({ totalFrames }) => {
  const frame = useCurrentFrame();
  const p = Math.max(0, Math.min(1, frame / Math.max(1, totalFrames - 1)));
  return (
    <div style={{ position: "absolute", left: 0, right: 0, bottom: 0, height: 5, background: "rgba(26,34,44,0.08)" }}>
      <div style={{ height: 5, width: `${p * 100}%`, background: C.red }} />
    </div>
  );
};

const framesOf = (scenes: any[]) =>
  scenes.map((s) => Math.max(1, Math.round(Number(s.duration || 4.5) * FPS)));

// Each Sequence's child needs its own local frame clock.
const SceneSlot: React.FC<{ s: any; dur: number; idx: number; total: number }> = ({ s, dur, idx, total }) => {
  const frame = useCurrentFrame();
  return <Timeline s={s} f={frame} dur={dur} idx={idx} total={total} />;
};

const RootDeck: React.FC = () => {
  const scenes: any[] = SPEC.scenes || [];
  const frames = framesOf(scenes);
  const starts: number[] = [];
  let acc = 0;
  for (const n of frames) {
    starts.push(acc);
    acc += n;
  }
  const total = Math.max(1, acc);
  return (
    <AbsoluteFill style={{ background: C.paper }}>
      {scenes.map((s, i) => (
        <Sequence key={i} from={starts[i]} durationInFrames={frames[i]}>
          <SceneSlot s={s} dur={frames[i]} idx={i} total={scenes.length} />
        </Sequence>
      ))}
      <ProgressBar totalFrames={total} />
      {SPEC.audio ? <Audio src={staticFile("assets/" + SPEC.audio)} volume={0.95} /> : null}
    </AbsoluteFill>
  );
};

export const RemotionRoot = () => {
  const scenes: any[] = SPEC.scenes || [];
  const total = Math.max(1, framesOf(scenes).reduce((a, b) => a + b, 0));
  return (
    <Composition
      id="main"
      component={RootDeck}
      durationInFrames={total}
      fps={FPS}
      width={W}
      height={H}
    />
  );
};