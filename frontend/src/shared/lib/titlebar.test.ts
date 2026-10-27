/**
 * 标题栏让位：算高度要稳（量不到就 0），写变量要能跟着窗口变化刷新。
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { applyTitlebarInset, titlebarInset } from './titlebar';
import type { WindowControlsOverlayLike } from './titlebar';

function overlay(visible: boolean, height: number): WindowControlsOverlayLike {
  return Object.assign(new EventTarget(), {
    visible,
    getTitlebarAreaRect: () => ({ height }),
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
  document.documentElement.removeAttribute('data-titlebar');
  document.documentElement.style.removeProperty('--titlebar-h');
});

describe('titlebarInset', () => {
  it('没有 overlay 能力 / 没激活时都是 0', () => {
    expect(titlebarInset(undefined)).toBe(0);
    expect(titlebarInset(null)).toBe(0);
    expect(titlebarInset(overlay(false, 32))).toBe(0);
  });

  it('量到的整数高度直接用', () => {
    expect(titlebarInset(overlay(true, 32))).toBe(32);
  });

  it('量不到或数值异常时退回 0，不会让内容凭空下移', () => {
    expect(titlebarInset(overlay(true, 0))).toBe(0);
    expect(titlebarInset(overlay(true, -8))).toBe(0);
    expect(titlebarInset(overlay(true, Number.NaN))).toBe(0);
    expect(titlebarInset(Object.assign(new EventTarget(), { visible: true }))).toBe(0);
  });

  it('异常大的高度封顶，双屏切换时不把内容顶出屏幕', () => {
    expect(titlebarInset(overlay(true, 400))).toBe(80);
  });
});

describe('applyTitlebarInset', () => {
  it('把高度写进 --titlebar-h，并跟着 geometrychange 更新', () => {
    const fake = overlay(true, 34);
    vi.stubGlobal('navigator', { ...navigator, windowControlsOverlay: fake });

    const dispose = applyTitlebarInset();
    const root = document.documentElement;
    expect(root.style.getPropertyValue('--titlebar-h')).toBe('34px');
    expect(root.dataset.titlebar).toBe('overlay');

    // 用户把窗口拖到另一块屏：高度变成 0（退出 overlay）
    Object.defineProperty(fake, 'visible', { value: false, configurable: true });
    fake.dispatchEvent(new Event('geometrychange'));
    expect(root.style.getPropertyValue('--titlebar-h')).toBe('0px');
    expect(root.dataset.titlebar).toBe('browser');

    dispose();
  });

  it('浏览器没有这个能力时不写内联变量（留给 CSS 的 env() 兜底）', () => {
    vi.stubGlobal('navigator', { ...navigator });

    const dispose = applyTitlebarInset();
    expect(document.documentElement.style.getPropertyValue('--titlebar-h')).toBe('');
    expect(document.documentElement.dataset.titlebar).toBe('browser');
    dispose();
  });
});
