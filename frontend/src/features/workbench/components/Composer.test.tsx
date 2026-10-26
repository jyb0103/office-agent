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
import type { QueuedMessage, UploadItem } from '../state/workbench';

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
  patch: {
    value?: string;
    disabled?: boolean;
    uploads?: UploadItem[];
    isStreaming?: boolean;
    queue?: QueuedMessage[];
    queuePaused?: boolean;
    onEditQueued?: (id: string) => void;
    onRemoveQueued?: (id: string) => void;
    onPromoteQueued?: (id: string) => void;
    onResumeQueue?: () => void;
  } = {},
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
        isStreaming={patch.isStreaming ?? false}
        waitingApproval={false}
        onOpenApproval={vi.fn()}
        outputFormat={'docx' as OutputFormat}
        onOutputFormatChange={vi.fn()}
        model="mock-scripted"
        isMock
        queue={patch.queue ?? []}
        queuePaused={patch.queuePaused ?? false}
        {...(patch.onEditQueued ? { onEditQueued: patch.onEditQueued } : {})}
        {...(patch.onRemoveQueued ? { onRemoveQueued: patch.onRemoveQueued } : {})}
        {...(patch.onPromoteQueued ? { onPromoteQueued: patch.onPromoteQueued } : {})}
        {...(patch.onResumeQueue ? { onResumeQueue: patch.onResumeQueue } : {})}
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

describe('Composer 排队', () => {
  /** 取第 index 个元素并断言存在（项目开启了 noUncheckedIndexedAccess）。 */
  function pick(items: HTMLElement[], index: number): HTMLElement {
    const element = items[index];
    if (!element) throw new Error(`第 ${index} 个按钮不存在`);
    return element;
  }

  function queued(patch: Partial<QueuedMessage> = {}): QueuedMessage {
    return {
      id: 'q1',
      threadId: 't1',
      text: '再把表格汇总成台账',
      uploads: [],
      created_at: '2026-10-25T10:00:00.000Z',
      ...patch,
    };
  }

  it('没有排队任务时不占位置', () => {
    renderComposer();
    expect(screen.queryByLabelText('排队中的任务')).toBeNull();
  });

  it('运行中：主按钮变「排队」，停止按钮同时在场', () => {
    renderComposer({ value: '再补一版', isStreaming: true });
    expect(screen.getByRole('button', { name: /排队/ })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /停止/ })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /发送/ })).toBeNull();
  });

  it('队列卡片：一枚计数胶囊 + 每条一张卡，正文与素材名都在，三个动作带对 id', () => {
    const onEditQueued = vi.fn();
    const onRemoveQueued = vi.fn();
    const onPromoteQueued = vi.fn();
    renderComposer({
      queue: [
        queued({ uploads: [upload({ local_id: 'u9', filename: '台账.xlsx' })] }),
        queued({ id: 'q2', text: '顺手再画个饼图' }),
      ],
      onEditQueued,
      onRemoveQueued,
      onPromoteQueued,
    });

    expect(screen.getByLabelText('排队中的任务')).toBeInTheDocument();
    // 计数胶囊只说「几条在等」，不再是大卡片的表头
    expect(screen.getByText('2 条排队中')).toBeInTheDocument();
    // 每条排队消息各占一张卡
    expect(screen.getAllByTestId('queued-message')).toHaveLength(2);
    expect(screen.getByText('再把表格汇总成台账')).toBeInTheDocument();
    expect(screen.getByText('台账.xlsx')).toBeInTheDocument();
    expect(screen.getByText('顺手再画个饼图')).toBeInTheDocument();
    expect(screen.getByText('下一个')).toBeInTheDocument();

    fireEvent.click(pick(screen.getAllByRole('button', { name: '优先执行这条排队任务' }), 1));
    expect(onPromoteQueued).toHaveBeenCalledWith('q2');
    fireEvent.click(pick(screen.getAllByRole('button', { name: '编辑这条排队任务' }), 0));
    expect(onEditQueued).toHaveBeenCalledWith('q1');
    fireEvent.click(pick(screen.getAllByRole('button', { name: '删除这条排队任务' }), 1));
    expect(onRemoveQueued).toHaveBeenCalledWith('q2');
  });

  it('队列暂停时给「继续执行」出口', () => {
    const onResumeQueue = vi.fn();
    renderComposer({ queue: [queued()], queuePaused: true, onResumeQueue });

    expect(screen.getByText(/已暂停/)).toBeInTheDocument();
    // 暂停时没有「下一个」：谁都不算马上要跑
    expect(screen.queryByText('下一个')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: /继续执行/ }));
    expect(onResumeQueue).toHaveBeenCalled();
  });
});
