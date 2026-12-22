/**
 * motion-kit/theme.ts — 主题类型、默认兜底与颜色工具
 *
 * 所有组件只读传入的 theme/props，不绑定任何具体题材、文案或配色；
 * DEFAULT_MOTION_THEME 只是没有传 theme 时的中性兜底，正式项目应按题材覆盖。
 */
export type MotionTheme = {
  bg: string;
  bg2: string;
  ink: string;
  muted: string;
  accent: string;
  accent2: string;
  font: string;
  surface?: string;
  surface2?: string;
  line?: string;
  fontMono?: string;
  fontNum?: string;
  palette?: string[];
  good?: string;
  warn?: string;
};

export type ResolvedMotionTheme = {
  bg: string;
  bg2: string;
  ink: string;
  muted: string;
  accent: string;
  accent2: string;
  font: string;
  surface: string;
  surface2: string;
  line: string;
  fontMono: string;
  fontNum: string;
  palette: string[];
  good: string;
  warn: string;
};

export const MOTION_KIT_VERSION = 'r120.0';

export const DEFAULT_MOTION_THEME: ResolvedMotionTheme = {
  bg: '#07101B',
  bg2: '#0D1B2B',
  ink: '#F4F8FF',
  muted: '#93A7BE',
  accent: '#56D6C9',
  accent2: '#86A9FF',
  font: '"Microsoft YaHei", "PingFang SC", "HarmonyOS Sans SC", sans-serif',
  surface: '#132235',
  surface2: '#0C1828',
  line: '#8FA7C4',
  fontMono: '"Cascadia Code", "Consolas", "SFMono-Regular", "Menlo", monospace',
  fontNum: '"Bahnschrift", "DIN Alternate", "Segoe UI", "Arial Narrow", sans-serif',
  palette: ['#56D6C9', '#86A9FF', '#A78BFA', '#FFC45C', '#FF7FBF', '#5EF0B0'],
  good: '#5EF0B0',
  warn: '#FFC45C',
};

export const resolveTheme = (theme?: Partial<MotionTheme> | null): ResolvedMotionTheme => {
  const merged = { ...DEFAULT_MOTION_THEME, ...(theme || {}) };
  return {
    ...merged,
    palette: theme && Array.isArray(theme.palette) && theme.palette.length ? theme.palette : DEFAULT_MOTION_THEME.palette,
  };
};

export const makeMotionTheme = (partial: Partial<MotionTheme>): ResolvedMotionTheme =>
  resolveTheme(partial);

export const withAlpha = (color: string, alpha: number): string => {
  const raw = (color || '').trim();
  const a = Math.max(0, Math.min(1, alpha));
  const hex = raw.replace('#', '');
  if (/^[0-9a-fA-F]{3}$/.test(hex)) {
    const r = parseInt(hex[0] + hex[0], 16);
    const g = parseInt(hex[1] + hex[1], 16);
    const b = parseInt(hex[2] + hex[2], 16);
    return `rgba(${r}, ${g}, ${b}, ${a})`;
  }
  if (/^[0-9a-fA-F]{6}$/.test(hex)) {
    const r = parseInt(hex.slice(0, 2), 16);
    const g = parseInt(hex.slice(2, 4), 16);
    const b = parseInt(hex.slice(4, 6), 16);
    return `rgba(${r}, ${g}, ${b}, ${a})`;
  }
  if (/^[0-9a-fA-F]{8}$/.test(hex)) {
    const r = parseInt(hex.slice(0, 2), 16);
    const g = parseInt(hex.slice(2, 4), 16);
    const b = parseInt(hex.slice(4, 6), 16);
    const base = parseInt(hex.slice(6, 8), 16) / 255;
    return `rgba(${r}, ${g}, ${b}, ${a * base})`;
  }
  return raw;
};

export const paletteAt = (theme: MotionTheme | ResolvedMotionTheme, index: number): string => {
  const T = resolveTheme(theme);
  const list = T.palette;
  if (!list.length) return T.accent;
  const n = ((index % list.length) + list.length) % list.length;
  return list[n] || T.accent;
};

export const toneColor = (theme: MotionTheme | ResolvedMotionTheme, tone?: string): string => {
  const T = resolveTheme(theme);
  if (!tone) return T.ink;
  const key = tone.trim().toLowerCase();
  if (key === 'text' || key === 'ink' || key === 'primary') return T.ink;
  if (key === 'muted' || key === 'soft' || key === 'secondary') return T.muted;
  if (key === 'accent' || key === 'cyan') return T.accent;
  if (key === 'accent2' || key === 'blue' || key === 'violet') return T.accent2;
  if (key === 'keyword' || key === 'purple') return T.palette[2] || T.accent2;
  if (key === 'warn' || key === 'amber' || key === 'orange') return T.warn;
  if (key === 'good' || key === 'green' || key === 'success') return T.good;
  if (key === 'danger' || key === 'pink' || key === 'red') return T.palette[4] || T.accent;
  if (/^(#|rgb|hsl)/i.test(tone)) return tone;
  return T.ink;
};