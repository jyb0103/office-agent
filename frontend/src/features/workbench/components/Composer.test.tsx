/**
 * 输入区交互测试。
 *
 * 重点锁住一条观感规则：主发送按钮任何状态下都要有反应 —— 没写内容时点它是把焦点送回
 * 输入框（而不是实色按钮点不动、hover 也没反馈）；运行中才是真正禁用。
 */
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { ApiError } from '../../../shared/lib/api';
import { promptsApi } from '../api/prompts';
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
vi.mock('../api/prompts', () => ({
  promptsApi: { enhance: vi.fn() },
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

  /* 空输入时这颗按钮曾经是「浅底浅图标」，在白卡上只差 1.09:1，基本看不见；
     hover 又只深了 0.02 明度。这里锁住新规则：静息实心深底，悬停转柔和浅底。 */
  it('空输入：静息是实心深底，悬停转柔和浅底并同步压淡图标', () => {
    renderComposer();
    const send = screen.getByRole('button', { name: /发送/ });
    expect(send.className).toContain('bg-send-face');
    expect(send.className).toContain('hover:bg-send-face-hover');
    expect(send.className).toContain('hover:text-send-ink-hover');
    expect(send.className).not.toContain('bg-surface-sunken');
  });

  it('有内容：切到 ink 主按钮，悬停改用 ink-soft（不再只靠 opacity）', () => {
    renderComposer({ value: '把这份纪要整理成周报' });
    const send = screen.getByRole('button', { name: /发送/ });
    expect(send.className).toContain('bg-ink text-canvas');
    expect(send.className).toContain('hover:bg-ink-soft');
    expect(send.className).not.toContain('hover:opacity-90');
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
          skillsPanel={<span data-testid="skills-panel">技能面板</span>}
          skillsSummary="2/2 启用"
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

  it('技能不再占工具栏：收进加号菜单的第二级', () => {
    renderWithToolbar();
    // 工具栏上看不到技能（连隐藏的节点都不该有）
    expect(screen.queryByTestId('skills-panel')).toBeNull();

    fireEvent.click(screen.getByRole('button', { name: /更多输入选项/ }));
    const group = screen.getByRole('menuitem', { name: /技能/ });
    expect(group).toHaveAttribute('aria-expanded', 'false');
    expect(group).toHaveTextContent('2/2 启用');
    // 收起状态下二级面板不进无障碍树，菜单才够紧凑
    expect(screen.queryByRole('menu', { name: '技能' })).toBeNull();

    fireEvent.pointerOver(group);
    const flyout = screen.getByRole('menu', { name: '技能' });
    expect(within(flyout).getByTestId('skills-panel')).toBeInTheDocument();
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

/* ------------------------------------------------------------------ */
/* 加号菜单：产物格式折叠成悬停展开一行（第五十三轮）                     */
/* ------------------------------------------------------------------ */

describe('Composer 加号菜单', () => {
  function renderMenu(patch: { uploads?: UploadItem[]; outputFormat?: OutputFormat } = {}) {
    const onOutputFormatChange = vi.fn();
    const onApprovalModeChange = vi.fn();
    render(
      <MemoryRouter>
        <Composer
          value=""
          onChange={vi.fn()}
          onSubmit={vi.fn()}
          onStop={vi.fn()}
          onUploadFiles={vi.fn()}
          uploads={patch.uploads ?? []}
          onRemoveUpload={vi.fn()}
          disabled={false}
          isStreaming={false}
          waitingApproval={false}
          onOpenApproval={vi.fn()}
          outputFormat={patch.outputFormat ?? 'docx'}
          onOutputFormatChange={onOutputFormatChange}
          approvalMode="risky"
          onApprovalModeChange={onApprovalModeChange}
        />
      </MemoryRouter>,
    );
    fireEvent.click(screen.getByRole('button', { name: /更多输入选项/ }));
    return { onOutputFormatChange, onApprovalModeChange };
  }

  /** 悬停分组行：React 的 onPointerEnter 由 pointerover 合成，测试里用 pointerOver 触发 */
  function hoverFormatGroup() {
    fireEvent.pointerOver(screen.getByRole('menuitem', { name: /产物格式/ }));
  }

  it('默认收起：产物格式只占一行，收起时也看得到当前值', () => {
    renderMenu({ outputFormat: 'docx' });
    const group = screen.getByRole('menuitem', { name: /产物格式/ });

    expect(group).toHaveAttribute('aria-expanded', 'false');
    // 收起时右侧显示当前值（用中等长度标签，窄行里不会把分组名挤掉）
    expect(group).toHaveTextContent('产物格式Word 文档');
    // 折叠状态下四项不渲染在无障碍树里，菜单才够紧凑
    expect(screen.queryByRole('menuitemradio', { name: /PDF 文档（pdf）/ })).toBeNull();
  });

  it('悬停才展开四种产物格式，并勾出当前选中的那一项', () => {
    renderMenu({ outputFormat: 'docx' });
    hoverFormatGroup();

    expect(screen.getByRole('menuitem', { name: /产物格式/ })).toHaveAttribute(
      'aria-expanded',
      'true',
    );
    expect(screen.getByRole('menuitemradio', { name: /Word 文档（docx）/ })).toBeChecked();
    expect(screen.getByRole('menuitemradio', { name: /PDF 文档（pdf）/ })).not.toBeChecked();
    expect(screen.getByRole('menuitemradio', { name: /Excel 表格（xlsx）/ })).not.toBeChecked();
    expect(screen.getByRole('menuitemradio', { name: /纯文本（txt）/ })).not.toBeChecked();
  });

  it('在展开的分组里换格式：回调正确的类型并收起菜单', () => {
    const { onOutputFormatChange } = renderMenu();
    hoverFormatGroup();
    fireEvent.click(screen.getByRole('menuitemradio', { name: /Excel 表格（xlsx）/ }));

    expect(onOutputFormatChange).toHaveBeenCalledWith('xlsx');
    expect(screen.queryByRole('menu')).toBeNull();
  });

  it('和素材同格式的那一项标出「同素材」', () => {
    renderMenu({ uploads: [upload({ filename: '台账.xlsx', ext: '.xlsx' })] });
    hoverFormatGroup();
    const xlsx = screen.getByRole('menuitemradio', { name: /Excel 表格（xlsx）/ });
    expect(xlsx).toHaveTextContent('同素材');
    expect(screen.getByRole('menuitemradio', { name: /Word 文档（docx）/ })).not.toHaveTextContent(
      '同素材',
    );
  });

  it('面板里不再有审批策略：外部胶囊是唯一入口', () => {
    const { onApprovalModeChange } = renderMenu();
    hoverFormatGroup();

    expect(screen.queryByRole('menuitemradio', { name: /按需确认/ })).toBeNull();
    expect(screen.queryByRole('menuitemradio', { name: /全部允许/ })).toBeNull();
    // 外部胶囊仍在，且没有被菜单改动过
    fireEvent.click(screen.getByLabelText('审批策略'));
    fireEvent.click(screen.getByRole('option', { name: /全部允许/ }));
    expect(onApprovalModeChange).toHaveBeenCalledWith('all_allow');
  });

  it('Esc 先收二级面板，再按一次才收整张菜单', () => {
    renderMenu();
    hoverFormatGroup();
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(screen.queryByRole('menuitemradio', { name: /PDF 文档（pdf）/ })).toBeNull();
    expect(screen.getByRole('menu', { name: '更多输入选项' })).toBeInTheDocument();

    fireEvent.keyDown(document, { key: 'Escape' });
    expect(screen.queryByRole('menu')).toBeNull();
  });

  it('面板底色跟主题走，不再是那块突兀的纯黑浮层', () => {
    renderMenu();
    const menu = screen.getByRole('menu', { name: '更多输入选项' });
    expect(menu).toHaveClass('bg-surface');
    expect(menu).not.toHaveClass('bg-black');
  });

  it('产物格式不再有独立入口，审批胶囊仍在并排在加号后面', () => {
    renderMenu();
    fireEvent.keyDown(document, { key: 'Escape' });

    // 独立入口已移除：工具栏上找不到「产物格式」控件
    expect(screen.queryByLabelText('产物格式')).toBeNull();
    // 审批胶囊保留（安全设置要一眼看得见），且在 DOM 里位于加号之后
    const plus = screen.getByRole('button', { name: /更多输入选项/ });
    const approval = screen.getByLabelText('审批策略');
    expect(plus.compareDocumentPosition(approval) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});

/* ------------------------------------------------------------------ */
/* 增强提示词（第五十一轮）                                             */
/* ------------------------------------------------------------------ */

describe('Composer 增强提示词', () => {
  function renderEnhance(patch: { value?: string } = {}) {
    const view = renderComposer({ value: patch.value ?? '' });
    return { ...view, button: screen.getByRole('button', { name: '增强提示词' }) };
  }

  it('没写需求就点：把焦点送回输入框并说清缺什么', () => {
    const { button, onChange } = renderEnhance();
    fireEvent.click(button);

    expect(screen.getByRole('status')).toHaveTextContent('先写一句需求');
    expect(document.activeElement).toBe(screen.getByRole('textbox'));
    expect(onChange).not.toHaveBeenCalled();
  });

  it('增强成功：输入框内容被替换，并用 info 语气说明来源', async () => {
    vi.mocked(promptsApi.enhance).mockResolvedValue({
      data: {
        text: '任务：把会议记录整理成周报\n输出格式：Word 文档（docx）',
        source: 'model',
        model: 'deepseek-chat',
        note: '',
      },
      traceId: 'tr_1',
    });
    const { button, onChange } = renderEnhance({ value: '整理成周报' });

    fireEvent.click(button);

    await waitFor(() => expect(onChange).toHaveBeenCalledTimes(1));
    expect(onChange.mock.calls[0]?.[0]).toContain('任务：把会议记录整理成周报');
    expect(screen.getByRole('status')).toHaveTextContent('可直接修改后发送');
    // 请求带上了当前格式，后端才能按产物类型补结构
    expect(vi.mocked(promptsApi.enhance).mock.calls[0]?.[0]).toMatchObject({
      text: '整理成周报',
      outputFormat: 'docx',
    });
  });

  it('本地规则补全时把「为什么」带给用户', async () => {
    vi.mocked(promptsApi.enhance).mockResolvedValue({
      data: {
        text: '任务：整理成周报\n要求：先结论后依据',
        source: 'rules',
        model: '',
        note: '现在没有可用的模型（演示模式或还没配 Key），已按通用结构补全',
      },
      traceId: 'tr_2',
    });
    const { button, onChange } = renderEnhance({ value: '整理成周报' });

    fireEvent.click(button);

    await waitFor(() => expect(onChange).toHaveBeenCalled());
    expect(screen.getByRole('status')).toHaveTextContent('已按通用结构补全');
  });

  it('失败时原文保留，并说清是哪一步没成', async () => {
    vi.mocked(promptsApi.enhance).mockRejectedValue(new ApiError('模型超时', { code: 'TIMEOUT' }));
    const { button, onChange } = renderEnhance({ value: '整理成周报' });

    fireEvent.click(button);

    await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('增强失败'));
    expect(screen.getByRole('status')).toHaveTextContent('模型超时');
    expect(onChange).not.toHaveBeenCalled();
  });

  it('请求在飞时标记 aria-busy，避免重复点击', async () => {
    let release: (value: unknown) => void = () => {};
    vi.mocked(promptsApi.enhance).mockReturnValue(
      new Promise((resolve) => {
        release = resolve as (value: unknown) => void;
      }) as ReturnType<typeof promptsApi.enhance>,
    );
    const { button } = renderEnhance({ value: '整理成周报' });

    fireEvent.click(button);
    expect(button).toHaveAttribute('aria-busy', 'true');

    await act(async () => {
      release({
        data: {
          text: '任务：整理成周报\n要求：先结论后依据',
          source: 'model',
          model: 'm',
          note: '',
        },
        traceId: 'tr_3',
      });
    });
    await waitFor(() => expect(button).toHaveAttribute('aria-busy', 'false'));
  });
});
