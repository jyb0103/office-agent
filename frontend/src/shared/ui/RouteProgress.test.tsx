import { act, render } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { beginRequest, currentInflight, endRequest } from '../lib/net-activity';
import { RouteProgress } from './RouteProgress';

/**
 * 光带的三条硬规则：
 * 1. 快请求（<120ms）根本不亮——这是「不过度加载」的核心；
 * 2. 慢请求 120ms 后亮，并从 12% 起爬；
 * 3. 回包后补满、收尾再收起。
 */
describe('RouteProgress', () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    // 计数是模块级的，测试之间要清干净，否则上一个用例的在途数会漏进下一个
    act(() => {
      while (currentInflight() > 0) endRequest();
    });
    vi.useRealTimers();
  });

  const setup = () => {
    const { container } = render(<RouteProgress />);
    const wrap = () => container.querySelector('.oa-route-progress') as HTMLElement;
    const bar = () => container.querySelector('.oa-route-progress__bar') as HTMLElement;
    return { container, wrap, bar };
  };

  it('快请求不亮光带', () => {
    const { wrap } = setup();
    act(() => {
      beginRequest();
    });
    act(() => {
      vi.advanceTimersByTime(40);
      endRequest();
    });
    act(() => {
      vi.advanceTimersByTime(300);
    });
    expect(wrap().getAttribute('data-shown')).toBe('false');
  });

  it('慢请求 120ms 后亮起，从 12% 起爬', () => {
    const { wrap, bar } = setup();
    act(() => {
      beginRequest();
    });
    act(() => {
      vi.advanceTimersByTime(119);
    });
    expect(wrap().getAttribute('data-shown')).toBe('false');
    act(() => {
      vi.advanceTimersByTime(1);
    });
    expect(wrap().getAttribute('data-shown')).toBe('true');
    expect(bar().style.width).toBe('12%');
  });

  it('回包后补满并收起', () => {
    const { wrap } = setup();
    act(() => {
      beginRequest();
    });
    act(() => {
      vi.advanceTimersByTime(130);
    });
    expect(wrap().getAttribute('data-shown')).toBe('true');
    act(() => {
      endRequest();
    });
    act(() => {
      vi.advanceTimersByTime(221);
    });
    expect(wrap().getAttribute('data-shown')).toBe('false');
  });

  it('收尾途中又来请求：不倒回低处，停在满格等它', () => {
    const { wrap } = setup();
    act(() => {
      beginRequest();
    });
    act(() => {
      vi.advanceTimersByTime(130);
    });
    act(() => {
      endRequest();
    });
    act(() => {
      vi.advanceTimersByTime(60);
      beginRequest();
    });
    act(() => {
      vi.advanceTimersByTime(400);
    });
    expect(wrap().getAttribute('data-shown')).toBe('true');
    act(() => {
      endRequest();
    });
    act(() => {
      vi.advanceTimersByTime(221);
    });
    expect(wrap().getAttribute('data-shown')).toBe('false');
  });
});
