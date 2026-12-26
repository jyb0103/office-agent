/**
 * 网页来源区：把 web.search / web.fetch 的结构化结果按来源层级摊开。
 *
 * 这里测两层：解析层（collectWebEvidence）只认 web.* 工具，渲染层必须把
 * 官方/一手、专业/主流、社区/二手分开，并把域名、日期、已读统计露出来。
 */
import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { collectWebEvidence } from './web-evidence-data';
import { WebEvidence } from './WebEvidence';
import type { TimelineItem } from '../state/workbench';

const AT = '2026-12-09T10:00:00.000Z';

function toolItem(
  id: string,
  tool: string,
  output: Record<string, unknown>,
  ok = true,
): TimelineItem {
  return {
    kind: 'tool',
    id,
    tool: {
      id,
      run_id: 'run_1',
      tool,
      ok,
      risk: 'low',
      summary: '',
      duration_ms: 0,
      input: tool === 'web.search' ? { query: '国家电网 招聘 公告' } : { url: 'https://example.com' },
      output,
      created_at: AT,
    },
  };
}

describe('collectWebEvidence', () => {
  it('解析搜索结果：来源层级、域名、日期、检索词都取结构化字段', () => {
    const data = collectWebEvidence([
      toolItem('t1', 'web.search', {
        ok: true,
        query: '国家电网 招聘 公告',
        engine: '360',
        total: 3,
        results: [
          {
            ref: 'r1',
            title: '国家电网有限公司招聘公告',
            url: 'https://www.sgcc.com.cn/html/sgcc_main/col2017021449/2026-11/20/notice.shtml',
            domain: 'sgcc.com.cn',
            published_at: '2026-11-20T08:00:00+08:00',
            source_tier: 1,
            source_kind: '官方/机构',
            source_label: '官方/一手',
          },
          {
            ref: 'r2',
            title: '招聘流程解读',
            url: 'https://www.zhihu.com/question/1',
            published_at: '2026-11-18',
            source_tier: 3,
            source_label: '社区/二手',
          },
          {
            ref: 'r3',
            title: '某培训机构页面',
            url: 'https://example.com/ad',
            source_tier: 4,
            source_label: '未知/待核',
          },
        ],
      }),
    ]);

    expect(data.searches).toHaveLength(1);
    expect(data.searches[0]?.query).toBe('国家电网 招聘 公告');
    expect(data.searches[0]?.engine).toBe('360');
    expect(data.searches[0]?.results.map((result) => result.tier)).toEqual([1, 3, 4]);
    expect(data.searches[0]?.results[1]?.domain).toBe('zhihu.com');
    expect(data.searches[0]?.results[0]?.publishedAt).toBe('2026-11');
  });

  it('同一 URL 在多轮检索里只保留第一次', () => {
    const first = {
      title: '国家电网有限公司招聘公告',
      url: 'https://www.sgcc.com.cn/notice/',
      source_tier: 1,
      source_label: '官方/一手',
    };
    const data = collectWebEvidence([
      toolItem('t1', 'web.search', {
        ok: true,
        query: '国家电网 招聘',
        total: 1,
        results: [first],
      }),
      toolItem('t2', 'web.search', {
        ok: true,
        query: '国家电网 官方 公告',
        total: 2,
        results: [
          { ...first, url: 'https://www.sgcc.com.cn/notice#top' },
          {
            title: '招聘流程解读',
            url: 'https://www.zhihu.com/question/1',
            source_tier: 3,
            source_label: '社区/二手',
          },
        ],
      }),
    ]);

    expect(data.searches[0]?.results).toHaveLength(1);
    expect(data.searches[1]?.results).toHaveLength(1);
    expect(data.searches[1]?.results[0]?.title).toBe('招聘流程解读');
  });

  it('重复打开的同一原文只保留一次', () => {
    const data = collectWebEvidence([
      toolItem('t1', 'web.fetch', {
        ok: true,
        canonical_url: 'https://www.sgcc.com.cn/notice/',
        title: '国家电网有限公司招聘公告',
        source_tier: 1,
      }),
      toolItem('t2', 'web.fetch', {
        ok: true,
        canonical_url: 'https://www.sgcc.com.cn/notice',
        title: '国家电网有限公司招聘公告',
        source_tier: 1,
      }),
    ]);

    expect(data.fetches).toHaveLength(1);
  });

  it('来源卡把子站/栏目这类出处和域名一起显示', () => {
    const data = collectWebEvidence([
      toolItem('t1', 'web.search', {
        ok: true,
        query: '周口师范学院 通知',
        total: 1,
        results: [
          {
            title: '教务处通知公告',
            url: 'https://jwc.zknu.edu.cn/main.htm',
            canonical_url: 'https://jwc.zknu.edu.cn/main.htm',
            domain: 'jwc.zknu.edu.cn',
            published_at: '2026-12-03',
            source_tier: 1,
            source_label: '官方/一手',
            source_scope: 'column',
            source_scope_label: '栏目',
          },
        ],
      }),
    ]);

    render(<WebEvidence data={data} />);
    expect(screen.getByText('jwc.zknu.edu.cn · 栏目 · 2026-12')).toBeInTheDocument();
  });

  it('解析已读原文，并忽略失败的工具与无关工具', () => {
    const data = collectWebEvidence([
      toolItem('t1', 'web.fetch', {
        ok: true,
        url: 'https://www.python.org/downloads/',
        canonical_url: 'https://www.python.org/downloads/',
        title: 'Download Python',
        site_name: 'Python',
        published_at: '2026-10-01',
        format: 'html',
        chars: 1024,
        source_tier: 1,
        source_label: '官方/一手',
      }),
      toolItem('t2', 'web.fetch', { error: '读取失败' }, false),
      toolItem('t3', 'file.read', { text: '不该被当成网页来源' }),
    ]);

    expect(data.fetches).toHaveLength(1);
    expect(data.fetches[0]?.title).toBe('Download Python');
    expect(data.fetches[0]?.tier).toBe(1);
    expect(data.fetches[0]?.format).toBe('html');
    expect(data.fetches[0]?.chars).toBe(1024);
  });
});

describe('WebEvidence', () => {
  it('按来源层级分组显示，并给出已读与线索统计', () => {
    const data = collectWebEvidence([
      toolItem('t1', 'web.search', {
        ok: true,
        query: '国家电网 招聘 公告',
        engine: '360',
        total: 3,
        results: [
          {
            ref: 'r1',
            title: '国家电网有限公司招聘公告',
            url: 'https://www.sgcc.com.cn/notice',
            published_at: '2026-11-20',
            source_tier: 1,
            source_label: '官方/一手',
          },
          {
            ref: 'r2',
            title: '招聘流程解读',
            url: 'https://www.zhihu.com/question/1',
            published_at: '2026-11-18',
            source_tier: 3,
            source_label: '社区/二手',
          },
          {
            ref: 'r3',
            title: '某培训机构页面',
            url: 'https://example.com/ad',
            source_tier: 4,
            source_label: '未知/待核',
          },
        ],
      }),
      toolItem('t2', 'web.fetch', {
        ok: true,
        canonical_url: 'https://www.sgcc.com.cn/notice',
        title: '国家电网有限公司招聘公告',
        published_at: '2026-11-20',
        format: 'html',
        chars: 2048,
        source_tier: 1,
        source_label: '官方/一手',
      }),
    ]);

    render(<WebEvidence data={data} />);

    expect(screen.getByRole('region', { name: '网页来源' })).toBeTruthy();
    expect(screen.getByText('国家电网 招聘 公告')).toBeTruthy();
    expect(screen.getAllByText('官方/一手').length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText('社区/二手')).toBeTruthy();
    expect(screen.getByText('未知/待核')).toBeTruthy();
    expect(screen.getByText('已打开原文')).toBeTruthy();
    expect(screen.getByText('4 条 · 已按来源分层')).toBeTruthy();
    expect(screen.getAllByText('sgcc.com.cn · 2026-11').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText('zhihu.com · 2026-11')).toBeTruthy();
  });

  it('卡头计数只算真正渲染出来的行，避免 10 条只显示 6 行', () => {
    const results = Array.from({ length: 10 }, (_, index) => ({
      ref: `r${index}`,
      title: `来源 ${index}`,
      url: `https://example.com/${index}`,
      source_tier: 2,
      source_label: '专业/主流',
    }));
    const data = collectWebEvidence([
      toolItem('t1', 'web.search', {
        ok: true,
        query: '示例检索',
        engine: 'bing',
        total: 10,
        results,
      }),
      toolItem('t2', 'web.fetch', {
        ok: true,
        canonical_url: 'https://example.com/read',
        title: '已读页面',
        source_tier: 1,
        source_label: '官方/一手',
      }),
    ]);

    render(<WebEvidence data={data} />);

    expect(screen.getByText('7 条 · 已按来源分层')).toBeTruthy();
    expect(screen.getByText('bing · 6 条')).toBeTruthy();
    expect(screen.queryByText('来源 9')).toBeNull();
  });

  it('没有 web.* 结果时不摆空壳', () => {
    const { container } = render(<WebEvidence data={{ searches: [], fetches: [] }} />);
    expect(container.querySelector('[aria-label="网页来源"]')).toBeNull();
  });

  it('校内站点拉不到原文：同站群来源标「原文打不开」，不再给死链', () => {
    const failedFetch: TimelineItem = {
      kind: 'tool',
      id: 'f1',
      tool: {
        id: 'f1',
        run_id: 'run_1',
        tool: 'web.fetch',
        ok: false,
        risk: 'low',
        summary: '',
        duration_ms: 0,
        input: { url: 'https://jwc.zknu.edu.cn/2026/1204/page.htm' },
        output: null,
        created_at: AT,
      },
    };
    const data = collectWebEvidence([
      toolItem('t1', 'web.search', {
        ok: true,
        query: '周口师范学院 官网',
        engine: '360',
        total: 2,
        results: [
          {
            ref: 'r1',
            title: '学校召开工程教育认证工作推进会',
            url: 'https://www.zknu.edu.cn/main.htm',
            source_tier: 1,
            source_label: '官方/一手',
          },
          {
            ref: 'r2',
            title: '招聘流程解读',
            url: 'https://www.zhihu.com/question/1',
            source_tier: 3,
            source_label: '社区/二手',
          },
        ],
      }),
      failedFetch,
    ]);

    expect(data.searches[0]?.results[0]?.blocked).toBe(true);
    expect(data.searches[0]?.results[1]?.blocked).toBeUndefined();

    render(<WebEvidence data={data} />);
    expect(screen.getByText('原文打不开')).toBeTruthy();
    expect(screen.getByText(/需要校内网络/)).toBeTruthy();
    // 打不开的站点不给外链，避免点过去撞安全网关
    expect(screen.queryByRole('link', { name: /学校召开工程教育认证工作推进会/ })).toBeNull();
    expect(screen.getByRole('link', { name: /招聘流程解读/ })).toBeTruthy();
  });
});
