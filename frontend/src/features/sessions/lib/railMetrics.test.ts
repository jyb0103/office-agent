import { describe, expect, it } from 'vitest';
import { RAIL_SCROLL_INSET, RAIL_SHELL_PAD_Y, railMetricsForHeight } from './railMetrics';

describe('railMetricsForHeight', () => {
  it('768 视口：整体按 768/800 收紧，导航 371 / 会话 285', () => {
    expect(railMetricsForHeight(768)).toMatchObject({
      navHeight: 371,
      sessionHeight: 285,
      brandHeight: 49.81,
      newButtonHeight: 38.4,
      searchHeight: 32,
      navRowHeight: 32,
      projectHeight: 30.93,
      projectRowHeight: 22.4,
      headerHeight: 24.53,
      navMarginTop: 0,
      projectMarginTop: 9.6,
      projectPaddingTop: 7.47,
    });
  });

  it('≥800 的逻辑高度用同一套固定稿值（整页 0.9 缩放后与 1280×720 预览稿 1:1）', () => {
    const expected = {
      navHeight: 386,
      brandHeight: 51.89,
      newButtonHeight: 40,
      searchHeight: 33.33,
      navRowHeight: 33.33,
      projectHeight: 32.22,
      projectRowHeight: 23.33,
      headerHeight: 25.56,
      navMarginTop: 0,
      projectMarginTop: 10,
      projectPaddingTop: 7.78,
    };
    expect(railMetricsForHeight(800)).toMatchObject(expected);
    expect(railMetricsForHeight(960)).toMatchObject(expected);
    expect(railMetricsForHeight(1080)).toMatchObject(expected);
    expect(railMetricsForHeight(1440)).toMatchObject(expected);
    expect(railMetricsForHeight(800).sessionHeight).toBe(298);
    expect(railMetricsForHeight(960).sessionHeight).toBe(458);
    expect(railMetricsForHeight(1080).sessionHeight).toBe(578);
    expect(railMetricsForHeight(1440).sessionHeight).toBe(938);
  });

  it('导航 + 会话 + 固定扣减 恰好铺满视口（误差不超过 1px 的取整）', () => {
    for (const height of [768, 800, 960, 1080, 1440]) {
      const tighten = Math.min(1, Math.max(0.85, height / 800));
      const metrics = railMetricsForHeight(height);
      const diff = height - (metrics.navHeight + metrics.sessionHeight + RAIL_SCROLL_INSET * tighten + RAIL_SHELL_PAD_Y);
      expect(Math.abs(diff)).toBeLessThanOrEqual(1);
    }
  });

  it('低于 800 收紧到 0.85 封底；非法高度退回 800', () => {
    expect(railMetricsForHeight(600).navHeight).toBe(328);
    expect(railMetricsForHeight(Number.NaN).navHeight).toBe(386);
    expect(railMetricsForHeight(0).navHeight).toBe(386);
  });
});