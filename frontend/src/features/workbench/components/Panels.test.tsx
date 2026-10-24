/**
 * 右栏与输入区的辅助面板：运行摘要卡、用量额度卡、快捷入口。
 * 后两个会打 /usage/summary，用假 api 覆盖 loading / ready / error / 重试 四条路径。
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { formatCost, formatNumber } from '../../../shared/lib/format';
import { ComposerQuickAccess } from './ComposerQuickAccess';
import { RunSummaryCard } from './RunSummaryCard';
import { UsageQuotaCard } from './UsageQuotaCard';
import type { UsageSummary } from '../state/workbench';

const usageMock = vi.hoisted(() => ({ getUsageSummary: vi.fn() }));

vi.mock('../../audit', () => ({
  auditApi: { getUsageSummary: usageMock.getUsageSummary },
}));

function usageOut(range: string, patch: Record<string, unknown> = {}) {
  return {
    data: {
      trace_id: 'tr',
      range,
      runs: 12,
      tokens: 34_567,
      cost_cny: 1.23,
      elapsed_ms: 90_000,
      avg_elapsed_ms: 7_500,
      by_status: { completed: 12 },
      by_provider: [{ provider: 'deepseek', runs: 12, tokens: 34_567, cost_cny: 1.23 }],
      by_day: [],
      ...patch,
    },
    traceId: 'tr',
  };
}

function summary(patch: Partial<UsageSummary> = {}): UsageSummary {
  return {
    run_id: 'r1',
    status: 'completed',
    tokens: 8123,
    cost_cny: 0.06,
    elapsed_ms: 41_700,
    artifact_ids: ['a1'],
    approvals: [],
    degraded: false,
    ...patch,
  };
}

/* ------------------------------------------------------------------ */
/* RunSummaryCard                                                      */
/* ------------------------------------------------------------------ */

describe('RunSummaryCard', () => {
  it('完成的运行：展示 tokens / 成本 / 耗时与产物数', () => {
    render(
      <RunSummaryCard usage={summary()} artifactCount={2} auditEnabled onOpenAudit={vi.fn()} />,
    );

    expect(screen.getByText('运行完成')).toBeInTheDocument();
    expect(screen.getByText(formatNumber(8123))).toBeInTheDocument();
    expect(screen.getByText(formatCost(0.06))).toBeInTheDocument();
    expect(screen.getByText('41.7 s')).toBeInTheDocument();
    expect(screen.getByText(/产物 2 个/)).toBeInTheDocument();
    expect(screen.getByText('无审批动作')).toBeInTheDocument();
  });

  it('审批被拒绝：标题变警示文案', () => {
    render(
      <RunSummaryCard
        usage={summary({ status: 'rejected' })}
        artifactCount={0}
        auditEnabled
        onOpenAudit={vi.fn()}
      />,
    );
    expect(screen.getByText('运行结束（审批被拒绝，产物已保留）')).toBeInTheDocument();
  });

  it('有审批记录时列出工具与决策；产物数回落 usage.artifact_ids', () => {
    render(
      <RunSummaryCard
        usage={summary({
          approvals: [
            { approval_id: 'ap1', tool: 'doc.generate_report', decision: 'approved' },
            { approval_id: 'ap2', tool: 'file.delete', decision: 'rejected' },
          ],
        })}
        artifactCount={0}
        auditEnabled={false}
        onOpenAudit={vi.fn()}
      />,
    );

    expect(screen.getByText('doc.generate_report 已批准')).toBeInTheDocument();
    expect(screen.getByText('file.delete 已拒绝')).toBeInTheDocument();
    expect(screen.getByText(/产物 1 个/)).toBeInTheDocument();
  });

  it('审计入口受开关控制', () => {
    const onOpenAudit = vi.fn();
    const { unmount } = render(
      <RunSummaryCard
        usage={summary()}
        artifactCount={1}
        auditEnabled={false}
        onOpenAudit={onOpenAudit}
      />,
    );
    expect(screen.queryByRole('button', { name: /查看审计记录/ })).toBeNull();
    unmount();

    render(
      <RunSummaryCard usage={summary()} artifactCount={1} auditEnabled onOpenAudit={onOpenAudit} />,
    );
    fireEvent.click(screen.getByRole('button', { name: /查看审计记录/ }));
    expect(onOpenAudit).toHaveBeenCalledTimes(1);
  });
});

/* ------------------------------------------------------------------ */
/* UsageQuotaCard                                                      */
/* ------------------------------------------------------------------ */

describe('UsageQuotaCard', () => {
  beforeEach(() => {
    usageMock.getUsageSummary.mockImplementation((options: { range?: string }) =>
      Promise.resolve(usageOut(options.range ?? '7d')),
    );
  });

  it('先显示加载中，再把 30 天与累计消耗分开呈现', async () => {
    usageMock.getUsageSummary.mockImplementation((options: { range?: string }) =>
      Promise.resolve(
        options.range === 'all'
          ? usageOut('all', { cost_cny: 9.87 })
          : usageOut('30d', { cost_cny: 1.23 }),
      ),
    );
    render(<UsageQuotaCard />);

    expect(screen.getByText('用量加载中…')).toBeInTheDocument();

    await waitFor(() => expect(screen.getByText('近 30 天消耗')).toBeInTheDocument());
    expect(screen.getByText(formatCost(1.23))).toBeInTheDocument();
    expect(screen.getByText(formatCost(9.87))).toBeInTheDocument();
    expect(screen.getByText('12 次')).toBeInTheDocument();
    expect(screen.getByText(formatNumber(34_567))).toBeInTheDocument();
    // 供应商取消耗最高的那个（标题与页脚都会出现，所以用 getAllByText）
    expect(screen.getAllByText(/DeepSeek/).length).toBeGreaterThanOrEqual(1);
  });

  it('充值 / 明细按钮都跳供应商开放平台', async () => {
    const open = vi.fn();
    vi.stubGlobal('open', open);
    render(<UsageQuotaCard />);

    await waitFor(() => expect(screen.getByRole('button', { name: /充值/ })).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: /充值/ }));
    expect(open).toHaveBeenCalledWith(expect.stringContaining('http'), '_blank', 'noopener');

    fireEvent.click(screen.getByRole('button', { name: /明细/ }));
    expect(open).toHaveBeenCalledTimes(2);
    vi.unstubAllGlobals();
  });

  it('加载失败给出错误态，重试会重新请求', async () => {
    usageMock.getUsageSummary
      .mockRejectedValueOnce(new Error('挂了'))
      .mockRejectedValueOnce(new Error('挂了'));
    render(<UsageQuotaCard />);

    await waitFor(() => expect(screen.getByText('用量加载失败')).toBeInTheDocument());

    usageMock.getUsageSummary.mockImplementation((options: { range?: string }) =>
      Promise.resolve(usageOut(options.range ?? '7d')),
    );
    fireEvent.click(screen.getByRole('button', { name: /重试/ }));

    await waitFor(() => expect(screen.getByText('近 30 天消耗')).toBeInTheDocument());
  });

  it('没有用量数据时全部显示 0，不崩', async () => {
    usageMock.getUsageSummary.mockResolvedValue(
      usageOut('30d', { runs: 0, tokens: 0, cost_cny: 0, by_provider: [] }),
    );
    render(<UsageQuotaCard />);

    await waitFor(() => expect(screen.getByText('0 次')).toBeInTheDocument());
    expect(screen.getAllByText('¥0.00').length).toBeGreaterThanOrEqual(2);
  });
});

/* ------------------------------------------------------------------ */
/* ComposerQuickAccess                                                 */
/* ------------------------------------------------------------------ */

describe('ComposerQuickAccess', () => {
  beforeEach(() => {
    usageMock.getUsageSummary.mockImplementation((options: { range?: string }) =>
      Promise.resolve(usageOut(options.range ?? '7d')),
    );
  });

  function renderAccess(props: { model?: string | null; isMock?: boolean } = {}) {
    return render(
      <MemoryRouter>
        <ComposerQuickAccess model={props.model ?? null} isMock={props.isMock ?? false} />
      </MemoryRouter>,
    );
  }

  it('默认两个按钮都收起', () => {
    renderAccess();
    expect(screen.queryByText('当前用量')).toBeNull();
    expect(screen.queryByText('当前模型')).toBeNull();
  });

  it('点用量展开近 7 天速览', async () => {
    renderAccess();
    fireEvent.click(screen.getByRole('button', { name: '当前用量' }));

    expect(screen.getByText('近 7 天')).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText(formatCost(1.23))).toBeInTheDocument());
  });

  it('再次点击同一个按钮收起', () => {
    renderAccess();
    const trigger = screen.getByRole('button', { name: '当前用量' });
    fireEvent.click(trigger);
    expect(screen.getByText('当前用量')).toBeInTheDocument();
    fireEvent.click(trigger);
    expect(screen.queryByText('近 7 天')).toBeNull();
  });

  it('模型面板：无模型时回落 mock-scripted，mock 与真实徽标不同', () => {
    const { unmount } = renderAccess({ model: null, isMock: true });
    fireEvent.click(screen.getByRole('button', { name: '模型选择' }));
    expect(screen.getByText('mock-scripted')).toBeInTheDocument();
    expect(screen.getByText('本地 mock')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /前往设置管理/ })).toHaveAttribute('href', '/settings');
    unmount();

    renderAccess({ model: 'deepseek-chat', isMock: false });
    fireEvent.click(screen.getByRole('button', { name: '模型选择' }));
    expect(screen.getByText('deepseek-chat')).toBeInTheDocument();
    expect(screen.getByText('real')).toBeInTheDocument();
  });

  it('点击面板外部 / 按 Esc 都收起', () => {
    renderAccess();
    fireEvent.click(screen.getByRole('button', { name: '模型选择' }));
    expect(screen.getByText('当前模型')).toBeInTheDocument();

    fireEvent.mouseDown(document.body);
    expect(screen.queryByText('当前模型')).toBeNull();

    fireEvent.click(screen.getByRole('button', { name: '模型选择' }));
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(screen.queryByText('当前模型')).toBeNull();
  });

  it('用量接口失败时面板显示错误态', async () => {
    usageMock.getUsageSummary.mockRejectedValue(new Error('挂了'));
    renderAccess();
    fireEvent.click(screen.getByRole('button', { name: '当前用量' }));
    await waitFor(() => expect(screen.getByText(/用量加载失败|加载失败/)).toBeInTheDocument());
  });
});
