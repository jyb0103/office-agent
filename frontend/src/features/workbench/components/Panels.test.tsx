/**
 * 右栏与输入区的辅助面板：运行摘要卡、快捷入口。
 * 快捷入口会打 /models，用假 api 覆盖 loading / ready / error / 重试四条路径。
 */
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ComposerQuickAccess } from './ComposerQuickAccess';
import { RunSummaryCard } from './RunSummaryCard';
import type { UsageSummary } from '../state/workbench';

const modelMock = vi.hoisted(() => ({
  listModels: vi.fn(),
  updateSettings: vi.fn(),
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
  it('完成的运行：一行只说成了没、出了几个文件', () => {
    render(<RunSummaryCard usage={summary()} artifactCount={2} />);

    expect(screen.getByText('运行完成')).toBeInTheDocument();
    expect(screen.getByText('产物 2 个')).toBeInTheDocument();
    // tokens / 成本 / 模型名 / 审计入口都不再占对话的位置
    expect(screen.queryByText('共消耗 8,123 tokens')).toBeNull();
    expect(screen.queryByText('¥0.06')).toBeNull();
    expect(screen.queryByText('查看审计记录')).toBeNull();
  });

  it('审批被拒绝：标题变警示文案', () => {
    render(<RunSummaryCard usage={summary({ status: 'rejected' })} artifactCount={0} />);
    expect(screen.getByText('运行结束（审批被拒绝，产物已保留）')).toBeInTheDocument();
  });

  it('产物数回落 usage.artifact_ids', () => {
    render(<RunSummaryCard usage={summary()} artifactCount={0} />);
    expect(screen.getByText('产物 1 个')).toBeInTheDocument();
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
    window.localStorage.removeItem('oa:reasoning-effort');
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

  const trigger = () => screen.getByRole('button', { name: '模型与用量' });

  it('工具栏只有一个入口：收起时直接写当前模型名', () => {
    renderAccess({ model: 'deepseek-chat' });

    // 以前「当前用量」「模型选择」是两个并排图标，现在合成一个胶囊
    expect(screen.queryByRole('button', { name: '当前用量' })).toBeNull();
    expect(screen.queryByRole('button', { name: '模型选择' })).toBeNull();
    expect(trigger()).toHaveTextContent('deepseek-chat');
    expect(screen.queryByRole('link', { name: /前往设置管理/ })).toBeNull();
  });

  it('展开后是模型列表与推理强度，旧的近 7 天用量已撤掉', async () => {
    renderAccess({ model: 'deepseek-chat', isMock: true });
    fireEvent.click(trigger());

    const panel = screen.getByRole('dialog', { name: '模型与用量' });
    expect(await screen.findByText('deepseek-chat')).toBeInTheDocument();
    expect(panel).toHaveTextContent('1 个已配置 / 共 2 个');
    expect(panel).toHaveTextContent('本地 mock');
    expect(panel).toHaveTextContent('qwen-plus');
    expect(panel).toHaveTextContent('未配置');
    expect(panel).not.toHaveTextContent('近 7 天用量');
    expect(panel).not.toHaveTextContent('成本估算');
    expect(panel).toHaveTextContent('推理强度');
    expect(within(panel).getByRole('radio', { name: '低' })).toHaveAttribute(
      'aria-checked',
      'true',
    );
    expect(screen.getByRole('link', { name: /前往设置管理/ })).toHaveAttribute('href', '/settings');
  });

  it('推理强度按 DeepSeek 真实三档可选，默认低，选了写进本机', async () => {
    renderAccess({ model: 'deepseek-chat' });
    fireEvent.click(trigger());

    const panel = screen.getByRole('dialog', { name: '模型与用量' });
    await screen.findByText('deepseek-chat');
    const radios = within(panel).getAllByRole('radio');
    expect(radios.map((node) => node.textContent)).toEqual(['低', '高', '极高']);
    expect(within(panel).getByRole('radio', { name: '低' })).toHaveAttribute(
      'aria-checked',
      'true',
    );

    fireEvent.click(within(panel).getByRole('radio', { name: '高' }));
    expect(within(panel).getByRole('radio', { name: '高' })).toHaveAttribute(
      'aria-checked',
      'true',
    );
    expect(within(panel).getByRole('radio', { name: '低' })).toHaveAttribute(
      'aria-checked',
      'false',
    );
    expect(window.localStorage.getItem('oa:reasoning-effort')).toBe('high');
    expect(panel).toHaveTextContent('随下一轮请求发送给模型');
  });

  it('旧版存的中档按高档处理，不再出现同效双按钮', () => {
    window.localStorage.setItem('oa:reasoning-effort', 'medium');
    renderAccess({ model: 'deepseek-chat' });
    fireEvent.click(trigger());

    const panel = screen.getByRole('dialog', { name: '模型与用量' });
    expect(within(panel).getByRole('radio', { name: '高' })).toHaveAttribute(
      'aria-checked',
      'true',
    );
    expect(within(panel).queryByRole('radio', { name: '中' })).toBeNull();
  });

  it('当前用的是哪个一眼能看出来：深底色 + 描边，已配置的写绿', async () => {
    renderAccess({ model: 'deepseek-chat' });
    fireEvent.click(trigger());

    // 收起态按钮上也写着模型名，这里只在浮层里找那一行
    const panel = screen.getByRole('dialog', { name: '模型与用量' });
    const currentRow = (await within(panel).findByText('deepseek-chat')).closest('button');
    expect(currentRow).toHaveAttribute('aria-pressed', 'true');
    // 底色比普通行深一档，还多一圈品牌色描边
    expect(currentRow?.className).toContain('bg-brand-soft-strong');
    expect(currentRow?.className).toContain('ring-brand-line');

    expect(within(panel).getByText('未配置').className).toContain('text-faint');
  });

  it('已配置但没在用的写绿色「可用」，跟灰色未配置分开', async () => {
    // 当前模型不在列表里（比如刚改过设置还没刷新），deepseek-chat 就退成「可用」
    renderAccess({ model: 'not-in-list' });
    fireEvent.click(trigger());

    const panel = screen.getByRole('dialog', { name: '模型与用量' });
    expect((await within(panel).findByText('可用')).className).toContain('text-ok');
    expect(within(panel).getByText('未配置').className).toContain('text-faint');
  });

  it('点已配置的模型会写回设置并刷新外层', async () => {
    const onModelChanged = vi.fn();
    renderAccess({ model: 'mock-scripted', onModelChanged });
    fireEvent.click(trigger());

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
    fireEvent.click(trigger());

    const row = await screen.findByText('qwen-plus');
    expect(row.closest('button')).toBeDisabled();
    expect(modelMock.updateSettings).not.toHaveBeenCalled();
  });

  it('再次点击同一个按钮收起', () => {
    renderAccess();
    fireEvent.click(trigger());
    expect(screen.getByRole('dialog', { name: '模型与用量' })).toBeInTheDocument();
    fireEvent.click(trigger());
    expect(screen.queryByRole('dialog', { name: '模型与用量' })).toBeNull();
  });

  it('点击面板外部 / 按 Esc 都收起', () => {
    renderAccess();
    fireEvent.click(trigger());
    expect(screen.getByRole('link', { name: /前往设置管理/ })).toBeInTheDocument();

    fireEvent.mouseDown(document.body);
    expect(screen.queryByRole('link', { name: /前往设置管理/ })).toBeNull();

    fireEvent.click(trigger());
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(screen.queryByRole('link', { name: /前往设置管理/ })).toBeNull();
  });
});
