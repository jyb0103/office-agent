/**
 * 输入区交互测试。
 *
 * 重点锁住一条观感规则：主发送按钮任何状态下都要有反应 —— 没写内容时点它是把焦点送回
 * 输入框（而不是实色按钮点不动、hover 也没反馈）；运行中才是真正禁用。
 */
import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { Composer } from './Composer';
import type { OutputFormat } from '../../../shared/config/output-formats';
import type { UploadItem } from '../state/workbench';

vi.mock('../../settings', () => ({
  settingsApi: {
    listModels: vi.fn().mockResolvedValue({ data: { models: [] }, traceId: null }),
    updateSettings: vi.fn().mockResolvedValue({ data: {}, traceId: null }),
  },
}));
vi.mock('../../audit', () => ({
  auditApi: { getUsageSummary: vi.fn().mockResolvedValue({ data: null, traceId: null }) },
}));

function upload(patch: Partial<UploadItem> = {}): UploadItem {
  return {
    local_id: 'u1',
    filename: '周会记录.txt',
    size: 2048,
    status: 'parsed',
    chars: 453,
    preview: '这是正文预览，界面上不应该再出现这一行',
    error: null,
    ext: '.txt',
    ...patch,
  };
}

function renderComposer(
  patch: { value?: string; disabled?: boolean; uploads?: UploadItem[] } = {},
) {
  const onSubmit = vi.fn();
  const onChange = vi.fn();
  const view = render(
    <MemoryRouter>
      <Composer
        value={patch.value ?? ''}
        onChange={onChange}
        onSubmit={onSubmit}
        onStop={vi.fn()}
        onUploadFiles={vi.fn()}
        uploads={patch.uploads ?? []}
        onRemoveUpload={vi.fn()}
        disabled={patch.disabled ?? false}
        isStreaming={false}
        waitingApproval={false}
        onOpenApproval={vi.fn()}
        outputFormat={'docx' as OutputFormat}
        onOutputFormatChange={vi.fn()}
        model="mock-scripted"
        isMock
      />
    </MemoryRouter>,
  );
  return { onSubmit, onChange, ...view };
}

describe('Composer 发送按钮', () => {
  it('没写内容时按钮仍可点：点它只把焦点送回输入框，不提交', () => {
    const { onSubmit } = renderComposer();
    const send = screen.getByRole('button', { name: /发送/ });
    expect(send).not.toBeDisabled();

    fireEvent.click(send);
    expect(onSubmit).not.toHaveBeenCalled();
    expect(document.activeElement).toBe(screen.getByRole('textbox'));
  });

  it('有内容时正常提交', () => {
    const { onSubmit } = renderComposer({ value: '把这份纪要整理成周报' });
    fireEvent.click(screen.getByRole('button', { name: /发送/ }));
    expect(onSubmit).toHaveBeenCalledTimes(1);
  });

  it('只加了附件没写需求：点发送给出明确提示，不提交', () => {
    const { onSubmit } = renderComposer({ uploads: [upload()] });
    fireEvent.click(screen.getByRole('button', { name: /发送/ }));

    expect(onSubmit).not.toHaveBeenCalled();
    expect(screen.getByRole('status')).toHaveTextContent(/请再写一句需求/);
    expect(document.activeElement).toBe(screen.getByRole('textbox'));
  });

  it('完全没有内容时提示「请先输入需求」', () => {
    const { onSubmit } = renderComposer();
    fireEvent.click(screen.getByRole('button', { name: /发送/ }));

    expect(onSubmit).not.toHaveBeenCalled();
    expect(screen.getByRole('status')).toHaveTextContent('请先输入需求');
  });

  it('附件下方不再重复展示「预览：…」大段文本', () => {
    renderComposer({ uploads: [upload()] });
    expect(screen.queryByText(/预览：/)).toBeNull();
    expect(screen.getByText('周会记录.txt')).toBeInTheDocument();
    expect(screen.getByText('453 字')).toBeInTheDocument();
  });

  it('开始输入后提示自动消失', () => {
    renderComposer();
    fireEvent.click(screen.getByRole('button', { name: /发送/ }));
    expect(screen.getByRole('status')).toBeInTheDocument();

    fireEvent.change(screen.getByRole('textbox'), { target: { value: '写周报' } });
    expect(screen.queryByRole('status')).toBeNull();
  });

  it('运行中（disabled）才是真禁用', () => {
    const { onSubmit } = renderComposer({ value: '再补一版', disabled: true });
    const send = screen.getByRole('button', { name: /发送/ });
    expect(send).toBeDisabled();
    fireEvent.click(send);
    expect(onSubmit).not.toHaveBeenCalled();
  });
});

/* ------------------------------------------------------------------ */
/* 审批策略与技能入口（第十二轮：两样都放进了输入框工具条）              */
/* ------------------------------------------------------------------ */

describe('Composer 审批策略与技能', () => {
  function renderWithToolbar(onApprovalModeChange = vi.fn()) {
    render(
      <MemoryRouter>
        <Composer
          value=""
          onChange={vi.fn()}
          onSubmit={vi.fn()}
          onStop={vi.fn()}
          onUploadFiles={vi.fn()}
          uploads={[]}
          onRemoveUpload={vi.fn()}
          disabled={false}
          isStreaming={false}
          waitingApproval={false}
          onOpenApproval={vi.fn()}
          outputFormat={'docx' as OutputFormat}
          onOutputFormatChange={vi.fn()}
          approvalMode="risky"
          onApprovalModeChange={onApprovalModeChange}
          skillsSlot={<span data-testid="skills-slot">技能</span>}
        />
      </MemoryRouter>,
    );
    return onApprovalModeChange;
  }

  it('审批策略显示当前档位，改选后回调', () => {
    const onApprovalModeChange = renderWithToolbar();
    const trigger = screen.getByLabelText('审批策略');
    expect(trigger).toHaveTextContent('按需确认');

    fireEvent.click(trigger);
    fireEvent.click(screen.getByRole('option', { name: /全部允许/ }));
    expect(onApprovalModeChange).toHaveBeenCalledWith('all_allow');
  });

  it('技能入口渲染在输入框工具条里', () => {
    renderWithToolbar();
    expect(screen.getByTestId('skills-slot')).toBeInTheDocument();
  });

  it('文件名不再挂跟随鼠标的提示（只有失败原因才有）', () => {
    renderComposer({ uploads: [upload()] });
    // 正常素材卡片只显示文件名，不渲染 tooltip 文本节点
    expect(screen.getByText('周会记录.txt')).toBeInTheDocument();
    expect(screen.queryByRole('tooltip')).toBeNull();
  });
});
