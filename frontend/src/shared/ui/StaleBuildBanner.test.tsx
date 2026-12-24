/**
 * 「跑的不是这份代码」提示条：只认比对结果，不自己发请求猜。
 *
 * 三种情况要说清**该做什么**：
 * - 界面旧 → 重新 `npm run build` 再刷新；
 * - 后端进程旧 → 关掉启动窗口重启（重建前端没用）；
 * - 两边都旧 → 先重建再重启。
 *
 * 2026-12-18 起默认收起成一行（原来整块浮层会盖住正在读的回复），
 * 原因与时间戳要点「详情」才展开——所以断言正文前先点一次。
 */
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { emitStaleBuild } from '../lib/build-info';
import { StaleBuildBanner } from './StaleBuildBanner';

function stubFetch(payload: Record<string, unknown> = {}, ok = false) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => ({ ok, json: async () => payload })),
  );
}

function expand() {
  fireEvent.click(screen.getByRole('button', { name: '详情' }));
}

describe('StaleBuildBanner', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('没有不一致时什么都不渲染（不打扰）', () => {
    stubFetch();
    render(<StaleBuildBanner />);
    expect(screen.queryByTestId('stale-build-banner')).toBeNull();
  });

  it('默认只占一行：标题在、正文收起，不盖住下面的内容', () => {
    stubFetch();
    render(<StaleBuildBanner />);

    act(() => {
      emitStaleBuild({ frontend: 'aaa1111', backend: 'bbb2222', live: 'bbb2222', kind: 'frontend' });
    });

    const banner = screen.getByTestId('stale-build-banner');
    expect(banner).toHaveTextContent('旧版界面');
    expect(banner).not.toHaveTextContent('npm run build');
  });

  it('界面旧：让人重新构建，并能忽略；不再展示 sha（sha 会被 amend 带着变，容易误报）', () => {
    stubFetch();
    render(<StaleBuildBanner />);

    act(() => {
      emitStaleBuild({ frontend: 'aaa1111', backend: 'bbb2222', live: 'bbb2222', kind: 'frontend' });
    });
    expand();

    const banner = screen.getByTestId('stale-build-banner');
    expect(banner).toHaveTextContent('npm run build');
    // 判定已经改成按源码内容指纹，文案里不该再出现 sha——那正是误报的来源。
    expect(banner).not.toHaveTextContent('aaa1111');
    expect(banner).not.toHaveTextContent('bbb2222');

    fireEvent.click(screen.getByRole('button', { name: '忽略旧构建提示' }));
    expect(screen.queryByTestId('stale-build-banner')).toBeNull();
  });

  it('后端进程旧：让人重启，不要再让人重建（重建也治不好）', () => {
    stubFetch();
    render(<StaleBuildBanner />);

    act(() => {
      emitStaleBuild({ frontend: '8195a64', backend: '1daa671', live: '8195a64', kind: 'backend' });
    });
    expand();

    const banner = screen.getByTestId('stale-build-banner');
    expect(banner).toHaveTextContent('服务端进程还是旧版本');
    expect(banner).toHaveTextContent('启动器');
    expect(banner).not.toHaveTextContent('npm run build');
    expect(banner).not.toHaveTextContent('1daa671');
    expect(screen.getByRole('button', { name: '重新检查' })).toBeInTheDocument();
  });

  it('展开后把「构建几点、源码几点改的」摆出来（用户「我明明 build 过了」时靠这句说清）', () => {
    stubFetch();
    render(<StaleBuildBanner />);

    act(() => {
      emitStaleBuild({
        frontend: 'aaa1111',
        backend: 'bbb2222',
        live: 'bbb2222',
        kind: 'frontend',
        builtAt: new Date(2026, 11, 18, 19, 9).getTime() / 1000,
        srcAt: new Date(2026, 11, 18, 19, 12).getTime() / 1000,
      });
    });
    expand();

    const banner = screen.getByTestId('stale-build-banner');
    expect(banner).toHaveTextContent('构建 19:09');
    expect(banner).toHaveTextContent('源码最后改动 19:12');
  });

  it('后端旧时的「重新检查」：重启后对上了就自己收起来', async () => {
    stubFetch();
    render(<StaleBuildBanner />);

    act(() => {
      emitStaleBuild({ frontend: '8195a64', backend: '1daa671', live: '8195a64', kind: 'backend' });
    });

    fireEvent.click(screen.getByRole('button', { name: '重新检查' }));
    await waitFor(() => expect(screen.queryByTestId('stale-build-banner')).toBeNull());
  });

  it('后端重启后不用手点：轮询复检对上了，提示条会自己消失', async () => {
    vi.useFakeTimers();
    const fetchMock = vi.fn(async () => ({ ok: false, json: async () => ({}) }));
    vi.stubGlobal('fetch', fetchMock);
    try {
      render(<StaleBuildBanner />);
      act(() => {
        emitStaleBuild({ frontend: '8195a64', backend: '1daa671', live: '8195a64', kind: 'backend' });
      });
      expect(screen.getByTestId('stale-build-banner')).toBeInTheDocument();

      // 后端已经换了新进程：/health 返回一致（测试环境里 BUILD_FP 为空，classify 返回 null）
      fetchMock.mockImplementation(async () => ({ ok: true, json: async () => ({ status: 'ok' }) }));
      await act(async () => {
        await vi.advanceTimersByTimeAsync(4100);
      });
      expect(screen.queryByTestId('stale-build-banner')).toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });

  it('「刷新」按钮会重新加载页面', () => {
    stubFetch();
    const reload = vi.fn();
    vi.stubGlobal('location', { ...window.location, reload });

    render(<StaleBuildBanner />);
    act(() => {
      emitStaleBuild({ frontend: 'aaa1111', backend: 'bbb2222', live: 'bbb2222', kind: 'frontend' });
    });
    fireEvent.click(screen.getByRole('button', { name: '刷新' }));
    expect(reload).toHaveBeenCalled();
  });
});
