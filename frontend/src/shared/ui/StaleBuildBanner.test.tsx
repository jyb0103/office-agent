/**
 * 「旧构建」提示条：只认后端比对的结果，不自己发请求猜。
 * 触发后要说清「前端是哪个 sha、后端是哪个 sha」，并给一键刷新。
 */
import { act, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { emitStaleBuild } from '../lib/build-info';
import { StaleBuildBanner } from './StaleBuildBanner';

describe('StaleBuildBanner', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('没有落后时什么都不渲染（不打扰）', () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => ({ ok: false, json: async () => ({}) })),
    );
    render(<StaleBuildBanner />);
    expect(screen.queryByTestId('stale-build-banner')).toBeNull();
  });

  it('收到落后事件后说明两边 sha，并可以忽略', () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => ({ ok: false, json: async () => ({}) })),
    );
    render(<StaleBuildBanner />);

    act(() => {
      emitStaleBuild({ frontend: 'aaa1111', backend: 'bbb2222' });
    });

    const banner = screen.getByTestId('stale-build-banner');
    expect(banner).toHaveTextContent('旧版界面');
    expect(banner).toHaveTextContent('aaa1111');
    expect(banner).toHaveTextContent('bbb2222');
    expect(banner).toHaveTextContent('npm run build');

    fireEvent.click(screen.getByRole('button', { name: '忽略旧构建提示' }));
    expect(screen.queryByTestId('stale-build-banner')).toBeNull();
  });

  it('「刷新」按钮会重新加载页面', () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => ({ ok: false, json: async () => ({}) })),
    );
    const reload = vi.fn();
    vi.stubGlobal('location', { ...window.location, reload });

    render(<StaleBuildBanner />);
    act(() => {
      emitStaleBuild({ frontend: 'aaa1111', backend: 'bbb2222' });
    });
    fireEvent.click(screen.getByRole('button', { name: '刷新' }));
    expect(reload).toHaveBeenCalled();
  });
});
