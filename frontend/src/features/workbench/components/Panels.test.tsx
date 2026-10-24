/**
 * 右栏与输入区的辅助面板：运行摘要卡、快捷入口。
 * 快捷入口会打 /usage/summary 与 /models，用假 api 覆盖 loading / ready / error / 重试 四条路径。
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { formatCost, formatNumber } from '../../../shared/lib/format';
import { ComposerQuickAccess } from './ComposerQuickAccess';
import { RunSummaryCard } from './RunSummaryCard';
import type { UsageSummary } from '../state/workbench';

const usageMock = vi.hoisted(() => ({ getUsageSummary: vi.fn() }));
const modelMock = vi.hoisted(() => ({ listModels: vi.fn(), updateSettings: vi.fn() }));

vi.mock('../../audit', () => ({
  auditApi: { getUsageSummary: usageMock.getUsageSummary },
}));

vi.mock('../../settings', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../settings')>();
  return {
    ...actual,
    settingsApi: {
      ...actual.settingsApi,
      listModels: modelMock.listModels,
      updateSettings: modelMock.updateSettings,
    },
  };
});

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
/* ComposerQuickAccess                                                 */
/* ------------------------------------------------------------------ */

const MODEL_ROWS = [
  {
    id: 'env:deepseek',
    provider: 'deepseek',
    base_url: 'https://api.deepseek.com/v1',
    model: 'deepseek-chat',
    api_key_ref: 'env:DEEPSEEK_API_KEY',
    configured: true,
    enabled: true,
    priority: 0,
    builtin: true,
    last_probe: null,
    extra: {},
  },
  {
    id: 'env:qwen',
    provider: 'qwen',
    base_url: '',
    model: 'qwen-plus',
    api_key_ref: 'env:QWEN_API_KEY',
    configured: false,
    enabled: true,
    priority: 0,
    builtin: true,
    last_probe: null,
    extra: {},
  },
];

describe('ComposerQuickAccess', () => {
  beforeEach(() => {
    usageMock.getUsageSummary.mockImplementation((options: { range?: string }) =>
      Promise.resolve(usageOut(options.range ?? '7d')),
    );
    modelMock.listModels.mockResolvedValue({
      data: { trace_id: 'tr', models: MODEL_ROWS },
      traceId: 'tr',
    });
    modelMock.updateSettings.mockResolvedValue({ data: {}, traceId: 'tr' });
  });

  function renderAccess(
    props: { model?: string | null; isMock?: boolean; onModelChanged?: () => void } = {},
  ) {
    return render(
      <MemoryRouter>
        <ComposerQuickAccess
          model={props.model ?? null}
          isMock={props.isMock ?? false}
          onModelChanged={props.onModelChanged}
        />
      </MemoryRouter>,
    );
  }

  it('默认两个按钮都收起', () => {
    renderAccess();
    expect(screen.queryByText('当前用量')).toBeNull();
    expect(screen.queryByRole('link', { name: /前往设置管理/ })).toBeNull();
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

  it('模型面板：全部模型都列出，已配置的单独标注', async () => {
    renderAccess({ model: 'deepseek-chat', isMock: true });
    fireEvent.click(screen.getByRole('button', { name: '模型选择' }));

    expect(await screen.findByText('deepseek-chat')).toBeInTheDocument();
    expect(screen.getByText('qwen-plus')).toBeInTheDocument();
    expect(screen.getByText('已配置')).toBeInTheDocument();
    expect(screen.getByText('未配置')).toBeInTheDocument();
    expect(screen.getByText('1 个已配置 / 共 2 个')).toBeInTheDocument();
    expect(screen.getByText('本地 mock')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /前往设置管理/ })).toHaveAttribute('href', '/settings');
  });

  it('点已配置的模型会写回设置并刷新外层', async () => {
    const onModelChanged = vi.fn();
    renderAccess({ model: 'mock-scripted', onModelChanged });
    fireEvent.click(screen.getByRole('button', { name: '模型选择' }));

    fireEvent.click(await screen.findByText('deepseek-chat'));

    await waitFor(() =>
      expect(modelMock.updateSettings).toHaveBeenCalledWith({
        model_provider: 'deepseek',
        model_name: 'deepseek-chat',
      }),
    );
    expect(onModelChanged).toHaveBeenCalled();
    expect(await screen.findByText(/已切换到 deepseek-chat/)).toBeInTheDocument();
  });

  it('未配置 Key 的模型是禁用态，点不动', async () => {
    renderAccess();
    fireEvent.click(screen.getByRole('button', { name: '模型选择' }));

    const row = await screen.findByText('qwen-plus');
    expect(row.closest('button')).toBeDisabled();
    expect(modelMock.updateSettings).not.toHaveBeenCalled();
  });

  it('点击面板外部 / 按 Esc 都收起', () => {
    renderAccess();
    const trigger = screen.getByRole('button', { name: '模型选择' });
    fireEvent.click(trigger);
    expect(screen.getByRole('link', { name: /前往设置管理/ })).toBeInTheDocument();

    fireEvent.mouseDown(document.body);
    expect(screen.queryByRole('link', { name: /前往设置管理/ })).toBeNull();

    fireEvent.click(trigger);
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(screen.queryByRole('link', { name: /前往设置管理/ })).toBeNull();
  });

  it('用量接口失败时面板显示错误态', async () => {
    usageMock.getUsageSummary.mockRejectedValue(new Error('挂了'));
    renderAccess();
    fireEvent.click(screen.getByRole('button', { name: '当前用量' }));
    await waitFor(() => expect(screen.getByText(/用量加载失败|加载失败/)).toBeInTheDocument());
  });
});
