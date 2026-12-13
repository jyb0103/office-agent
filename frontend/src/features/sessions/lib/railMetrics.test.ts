import { describe, expect, it } from 'vitest';
import { RAIL_SCROLL_INSET, railMetricsForHeight } from './railMetrics';

describe('railMetricsForHeight', () => {
  it('768 视口：导航 280 / 会话 400，导航内容按紧凑密度收紧', () => {
    expect(railMetricsForHeight(768)).toMatchObject({
      navHeight: 280,
      sessionHeight: 400,
      brandHeight: 32,
      newButtonHeight: 30,
      searchHeight: 24,
      navRowHeight: 27,
      projectHeight: 26,
      projectRowHeight: 24,
      headerHeight: 25,
      navMarginTop: 0,
      projectMarginTop: 0,
      projectPaddingTop: 0,
    });
  });

  it('960 视口保持 R34 的 368 / 504，密度回到标准值', () => {
    expect(railMetricsForHeight(960)).toMatchObject({
      navHeight: 368,
      sessionHeight: 504,
      brandHeight: 42,
      newButtonHeight: 34,
      searchHeight: 30,
      navRowHeight: 30,
      projectHeight: 33,
      projectRowHeight: 30,
      headerHeight: 30,
      navMarginTop: 2,
      projectMarginTop: 2,
      projectPaddingTop: 2,
    });
  });

  it('1080 视口：导航 392 / 会话 600，再高也封顶导航、把余量给会话', () => {
    expect(railMetricsForHeight(1080)).toMatchObject({
      navHeight: 392,
      sessionHeight: 600,
      brandHeight: 48,
      newButtonHeight: 40,
      searchHeight: 32,
      navRowHeight: 34,
      projectHeight: 30,
      projectRowHeight: 24,
      headerHeight: 28,
    });
    expect(railMetricsForHeight(1440)).toMatchObject({ navHeight: 392, sessionHeight: 960 });
  });

  it('三组视口都能把导航、2px 间隔、会话、身份区和外边距精确填满', () => {
    for (const height of [768, 960, 1080]) {
      const metrics = railMetricsForHeight(height);
      expect(metrics.navHeight + 2 + metrics.sessionHeight).toBe(
        height - RAIL_SCROLL_INSET,
      );
    }
  });

  it('低于 768 不再继续压缩导航，避免挤掉导航行；非法高度退回 960', () => {
    expect(railMetricsForHeight(600).navHeight).toBe(280);
    expect(railMetricsForHeight(Number.NaN).navHeight).toBe(368);
  });
});
