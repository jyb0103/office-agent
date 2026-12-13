import { describe, expect, it } from 'vitest';

import { compactTraceDetails } from './ExecutionTrace';
import type { TraceDetail } from './ExecutionTrace';

/** 造一条检索明细：真实场景里 node 是 ToolCard，这里只要不参与断言。 */
function search(key: string, site: string | undefined, hits: number, ms: number, engine = '360'): TraceDetail {
  return {
    key,
    kind: 'tool',
    toolName: 'web.search',
    site,
    engine,
    hits,
    authoritative: Math.max(0, hits - 1),
    durationMs: ms,
    node: null,
  };
}

describe('compactTraceDetails', () => {
  it('同一站点被搜多次时并成一行，统计与耗时累加', () => {
    const { items, hidden } = compactTraceDetails([
      search('a', 'yb.zknu.edu.cn', 6, 751),
      search('b', 'jgx.zknu.edu.cn', 6, 699),
      search('c', 'yb.zknu.edu.cn', 6, 822),
      search('d', 'www.zknu.edu.cn', 6, 713),
      search('e', 'jwc.jscst.edu.cn', 7, 561),
      search('f', 'yb.zknu.edu.cn', 6, 818),
    ]);

    expect(items).toHaveLength(4);
    expect(hidden).toBe(2);

    const yb = items.find((row) => row.detail.site === 'yb.zknu.edu.cn');
    expect(yb?.merged).toBe(3);
    expect(yb?.hits).toBe(18);
    expect(yb?.durationMs).toBe(751 + 822 + 818);
    expect(yb?.engines).toEqual(['360']);
  });

  it('换站点就另起一行，并把出现过的引擎都记下来', () => {
    const { items } = compactTraceDetails([
      search('a', 'www.zknu.edu.cn', 6, 700, '360'),
      search('b', 'www.zknu.edu.cn', 6, 690, 'bing'),
      search('c', 'www.nimt.edu.cn', 5, 855),
      search('d', 'www.nimt.edu.cn', 5, 851),
      search('e', 'www.nimt.edu.cn', 5, 849),
    ]);

    expect(items).toHaveLength(2);
    const www = items.find((row) => row.detail.site === 'www.zknu.edu.cn');
    expect(www?.merged).toBe(2);
    expect(www?.engines).toEqual(['360', 'bing']);
  });

  it('没有站点信息的工具仍按工具名只留最后一次', () => {
    const { items, hidden } = compactTraceDetails([
      { key: '1', kind: 'tool', toolName: 'web.fetch', durationMs: 120, node: null },
      { key: '2', kind: 'tool', toolName: 'web.fetch', durationMs: 130, node: null },
      { key: '3', kind: 'tool', toolName: 'web.fetch', durationMs: 140, node: null },
      { key: '4', kind: 'tool', toolName: 'web.fetch', durationMs: 150, node: null },
      { key: '5', kind: 'tool', toolName: 'web.fetch', durationMs: 160, node: null },
    ]);

    expect(items).toHaveLength(1);
    expect(items[0]?.durationMs).toBe(160);
    expect(hidden).toBe(4);
  });

  it('明细不足五行时不折叠，一次调用一行', () => {
    const { items, hidden } = compactTraceDetails([
      search('a', 'yb.zknu.edu.cn', 6, 751),
      search('b', 'yb.zknu.edu.cn', 6, 822),
    ]);

    expect(items).toHaveLength(2);
    expect(hidden).toBe(0);
  });
});
