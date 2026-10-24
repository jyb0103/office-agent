/**
 * 主题与界面基准字号（浅色 / 深色、85%~100% 缩放）。
 *
 * 只改 `html` 上的一个 class 与一个 CSS 变量：颜色与字号全部由
 * `styles/tokens.css` 的令牌派生，组件不用感知当前主题。
 * 用 useSyncExternalStore 暴露给 React，多个入口（顶栏、设置页）天然同步。
 */

import { useSyncExternalStore } from 'react';

export type ThemeMode = 'light' | 'dark';

const THEME_KEY = 'oa:theme';
const SCALE_KEY = 'oa:ui-scale';

/** 界面缩放范围：与「整页 90% 基准」一脉相承，允许用户微调 */
export const UI_SCALE_MIN = 85;
export const UI_SCALE_MAX = 100;
export const UI_SCALE_DEFAULT = 90;

let theme: ThemeMode = 'light';
let scale = UI_SCALE_DEFAULT;
let initialized = false;

const listeners = new Set<() => void>();

function emit() {
  listeners.forEach((listener) => listener());
}

function clampScale(value: number): number {
  if (!Number.isFinite(value)) return UI_SCALE_DEFAULT;
  return Math.min(UI_SCALE_MAX, Math.max(UI_SCALE_MIN, Math.round(value)));
}

function readStorage(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

function writeStorage(key: string, value: string) {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    /* 隐私模式下写不进去也不影响本次会话 */
  }
}

function applyTheme(next: ThemeMode) {
  const root = document.documentElement;
  root.classList.toggle('dark', next === 'dark');
  root.dataset.theme = next;
}

function applyScale(next: number) {
  document.documentElement.style.setProperty('--ui-scale', `${next}%`);
}

/** 首屏渲染前调用（main.tsx）：避免先闪一下浅色再切深色。 */
export function initTheme() {
  if (initialized) return;
  initialized = true;
  const stored = readStorage(THEME_KEY);
  if (stored === 'light' || stored === 'dark') {
    theme = stored;
  } else if (typeof window !== 'undefined' && window.matchMedia) {
    theme = window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  }
  const storedScale = Number(readStorage(SCALE_KEY));
  scale = storedScale ? clampScale(storedScale) : UI_SCALE_DEFAULT;
  applyTheme(theme);
  applyScale(scale);
}

export function getTheme(): ThemeMode {
  return theme;
}

export function setTheme(next: ThemeMode) {
  theme = next;
  applyTheme(next);
  writeStorage(THEME_KEY, next);
  emit();
}

export function toggleTheme() {
  setTheme(theme === 'dark' ? 'light' : 'dark');
}

export function getUiScale(): number {
  return scale;
}

export function setUiScale(next: number) {
  scale = clampScale(next);
  applyScale(scale);
  writeStorage(SCALE_KEY, String(scale));
  emit();
}

export function resetUiScale() {
  setUiScale(UI_SCALE_DEFAULT);
}

export function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** 当前主题（组件内使用；与顶栏开关实时同步）。 */
export function useTheme(): ThemeMode {
  return useSyncExternalStore(subscribe, getTheme, () => 'light' as ThemeMode);
}

/** 当前界面缩放百分比。 */
export function useUiScale(): number {
  return useSyncExternalStore(subscribe, getUiScale, () => UI_SCALE_DEFAULT);
}
