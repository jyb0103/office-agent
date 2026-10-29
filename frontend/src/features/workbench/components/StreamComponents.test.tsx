/**
 * 工作台展示组件：Markdown / 气泡 / 思考块 / 流容器 / 状态栏 / 空态。
 *
 * 这些组件没有业务请求，测的是「给定状态渲染成什么样」——
 * 容易写、但恰好是分支最密集的一层（流式中 / 折叠 / 降级 / 断线 / 未连接…）。
 */
import { fireEvent, render, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { Markdown } from '../../../shared/ui/Markdown';
import { ChatStream } from './ChatStream';
import { EmptyState } from './EmptyState';
import { MessageBubble } from './MessageBubble';
import { StatusBar } from './StatusBar';
import { ThinkingBlock } from './ThinkingBlock';
import type {
  ApprovalItem,
  ChatMessage,
  HealthState,
  ThinkingItem,
  TimelineItem,
} from '../state/workbench';

const AT = '2026-10-24T12:00:00.000Z';

function message(overrides: Partial<ChatMessage> = {}): ChatMessage {
  return {
    id: 'm1',
    role: 'assistant',
    content: '正文',
    streaming: false,
    created_at: AT,
    ...overrides,
  };
}

function thinking(overrides: Partial<ThinkingItem> = {}): ThinkingItem {
  return {
    id: 'th1',
    content: '先读材料再写文档',
    streaming: false,
    collapsed: true,
    created_at: AT,
    ...overrides,
  };
}

/* ------------------------------------------------------------------ */
/* Markdown                                                            */
/* ------------------------------------------------------------------ */

describe('Markdown', () => {
  it('标题 / 段落 / 列表 / 引用 / 分割线 / 代码块都能渲染', () => {
    const { container } = render(
      <Markdown
        text={[
          '# 一级标题',
          '',
          '普通段落，含 **加粗**、`行内代码` 与 [链接](https://example.com)。',
          '',
          '- 无序一',
          '- 无序二',
          '',
          '1. 有序一',
          '2. 有序二',
          '',
          '> 引用一段',
          '',
          '---',
          '',
          '```ts',
          'const a = 1;',
          '```',
        ].join('\n')}
      />,
    );

    expect(screen.getByText('一级标题')).toBeInTheDocument();
    expect(screen.getByText('加粗').tagName).toBe('STRONG');
    expect(screen.getByText('行内代码').tagName).toBe('CODE');
    const link = screen.getByRole('link', { name: '链接' });
    expect(link).toHaveAttribute('href', 'https://example.com');
    expect(link).toHaveAttribute('rel', 'noreferrer');

    expect(screen.getByText('无序一').closest('ul')).not.toBeNull();
    expect(screen.getByText('有序一').closest('ol')).not.toBeNull();
    expect(screen.getByText('引用一段').closest('blockquote')).not.toBeNull();
    expect(container.querySelector('hr')).not.toBeNull();
    expect(screen.getByText('const a = 1;')).toBeInTheDocument();
    // 代码块右上角显示语言
    expect(screen.getByText('ts')).toBeInTheDocument();
  });

  it('代码块未标语言时回落展示 code', () => {
    render(<Markdown text={'```\nplain\n```'} />);
    expect(screen.getByText('code')).toBeInTheDocument();
  });

  it('复制代码：成功后按钮变「已复制」', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.assign(navigator, { clipboard: { writeText } });
    render(<Markdown text={'```js\nconst b = 2;\n```'} />);

    fireEvent.click(screen.getByRole('button', { name: '复制' }));

    expect(writeText).toHaveBeenCalledWith('const b = 2;');
    expect(await screen.findByRole('button', { name: '已复制' })).toBeInTheDocument();
  });

  it('剪贴板不可用时不崩，按钮保持「复制」', async () => {
    Object.assign(navigator, {
      clipboard: {
        writeText: vi.fn().mockRejectedValue(new Error('no permission')),
      },
    });
    render(<Markdown text={'```js\nconst c = 3;\n```'} />);

    fireEvent.click(screen.getByRole('button', { name: '复制' }));
    expect(await screen.findByRole('button', { name: '复制' })).toBeInTheDocument();
  });
});

/* ------------------------------------------------------------------ */
/* MessageBubble                                                       */
/* ------------------------------------------------------------------ */

describe('MessageBubble', () => {
  it('system 消息渲染为居中的提示条', () => {
    render(<MessageBubble message={message({ role: 'system', content: '会话已新建' })} />);
    expect(screen.getByText('会话已新建')).toBeInTheDocument();
    expect(screen.queryByText('Office Agent')).toBeNull();
  });

  it('user 消息右对齐，带「你 · 时间」角标', () => {
    render(<MessageBubble message={message({ role: 'user', content: '写个周报' })} />);
    expect(screen.getByText('写个周报')).toBeInTheDocument();
    expect(screen.getByText(/^你 · /)).toBeInTheDocument();
  });

  it('assistant 消息走 Markdown 渲染，并有署名与时间', () => {
    render(<MessageBubble message={message({ content: '**要点**：三条' })} />);
    expect(screen.getByText('Office Agent')).toBeInTheDocument();
    expect(screen.getByText('要点').tagName).toBe('STRONG');
    expect(screen.queryByText('正在输出')).toBeNull();
  });

  it('流式中显示「正在输出」', () => {
    render(<MessageBubble message={message({ streaming: true })} />);
    expect(screen.getByText('正在输出')).toBeInTheDocument();
  });
});

/* ------------------------------------------------------------------ */
/* ThinkingBlock                                                       */
/* ------------------------------------------------------------------ */

describe('ThinkingBlock', () => {
  it('流式中显示「正在思考」与实时内容', () => {
    render(<ThinkingBlock thinking={thinking({ streaming: true, collapsed: false })} />);
    expect(screen.getByText('正在思考')).toBeInTheDocument();
    expect(screen.getByText('先读材料再写文档')).toBeInTheDocument();
  });

  it('已完成且折叠：只露摘要，超长截断加省略号', () => {
    const long = '很长的思考过程'.repeat(20);
    render(<ThinkingBlock thinking={thinking({ content: long })} />);

    const toggle = screen.getByRole('button');
    expect(screen.getByText('已思考')).toBeInTheDocument();
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    // 摘要取前 40 字并补省略号（正文此时不渲染，所以只会在按钮里命中）
    expect(toggle.textContent).toContain(`${long.slice(0, 40)}…`);
  });

  it('点击展开 / 收起', () => {
    render(<ThinkingBlock thinking={thinking({ content: '短思考' })} />);

    const toggle = screen.getByRole('button');
    expect(screen.getAllByText('短思考')).toHaveLength(1);

    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute('aria-expanded', 'true');
    // 展开后摘要与正文各一份
    expect(screen.getAllByText('短思考')).toHaveLength(2);

    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(screen.getAllByText('短思考')).toHaveLength(1);
  });

  it('collapsed=false（用户主动展开过）时默认展开', () => {
    render(<ThinkingBlock thinking={thinking({ collapsed: false, content: '默认可见' })} />);
    expect(screen.getByRole('button')).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getAllByText('默认可见')).toHaveLength(2);
  });
});

/* ------------------------------------------------------------------ */
/* ChatStream                                                          */
/* ------------------------------------------------------------------ */

describe('ChatStream', () => {
  const items: TimelineItem[] = [
    { kind: 'message', id: 'm1', message: message({ role: 'user', content: '写周报' }) },
    { kind: 'thinking', id: 't1', thinking: thinking({ content: '思考中' }) },
    { kind: 'message', id: 'm2', message: message({ content: '好的' }) },
  ];

  it('空列表时渲染空态', () => {
    render(<ChatStream items={[]} status="idle" emptyState={<p>空态占位</p>} />);
    expect(screen.getByText('空态占位')).toBeInTheDocument();
  });

  it('按 kind 分发到对应组件', () => {
    render(<ChatStream items={items} status="idle" emptyState={<p>空态</p>} />);
    const stream = screen.getByTestId('chat-stream');

    expect(within(stream).getByText('写周报')).toBeInTheDocument();
    expect(within(stream).getByText('好的')).toBeInTheDocument();
    expect(within(stream).getByText('已思考')).toBeInTheDocument();
    expect(within(stream).queryByText('空态')).toBeNull();
  });

  it('连续的工具 / 计划 / 子智能体默认收成一行「执行过程」', () => {
    const traceItems: TimelineItem[] = [
      {
        kind: 'plan',
        id: 'p1',
        plan: {
          run_id: 'r1',
          todos: [
            { id: '1', content: '读取素材', status: 'completed' },
            { id: '2', content: '生成报告产物', status: 'in_progress' },
          ],
          updated_at: AT,
        },
      },
      {
        kind: 'tool',
        id: 'to1',
        tool: {
          id: 'to1',
          run_id: 'r1',
          tool: 'doc.list_inputs',
          ok: true,
          risk: 'low',
          summary: '共 1 个素材文件',
          duration_ms: 0,
          created_at: AT,
        },
      },
      {
        kind: 'subagent',
        id: 's1',
        subagent: {
          id: 's1',
          name: '文档智能体',
          status: 'running',
          summary: '已读取 1 个文件',
          tools: [],
          updated_at: AT,
        },
      },
    ];

    render(<ChatStream items={traceItems} status="streaming" emptyState={null} />);

    // 默认折叠：只有一个摘要行，具体步骤与工具明细都不出现
    const summary = screen.getByRole('button', { name: /执行过程/ });
    expect(summary).toHaveTextContent('1/2 已完成');
    expect(summary).toHaveTextContent('正在：生成报告产物');
    expect(screen.queryByText('共 1 个素材文件')).toBeNull();
    expect(screen.queryByText('文档智能体')).toBeNull();

    // 点开才逐条展开
    fireEvent.click(summary);
    expect(screen.getByText('共 1 个素材文件')).toBeInTheDocument();
    expect(screen.getByText('文档智能体')).toBeInTheDocument();
  });

  it('旁白收进执行过程：对话里只剩一条正式回复，不再每条都挂「Office Agent」抬头', () => {
    const itemsWithNote: TimelineItem[] = [
      { kind: 'message', id: 'u1', message: message({ role: 'user', content: '整理素材' }) },
      { kind: 'thinking', id: 't1', thinking: thinking({ content: '先读素材' }) },
      {
        kind: 'note',
        id: 'n1',
        note: {
          id: 'n1',
          content: '我先把素材读出来，再看它适不适合套周报。',
          streaming: false,
          created_at: AT,
        },
      },
      {
        kind: 'tool',
        id: 'to1',
        tool: {
          id: 'to1',
          run_id: 'r1',
          tool: 'file.list',
          ok: true,
          risk: 'low',
          summary: '共 1 个素材文件',
          duration_ms: 0,
          created_at: AT,
        },
      },
      {
        kind: 'message',
        id: 'm9',
        message: message({ content: '摘要已生成，可在产物中心下载。' }),
      },
    ];

    render(<ChatStream items={itemsWithNote} status="done" emptyState={null} />);

    // 折叠态只看得到一行「执行过程」，旁白不占对话区
    expect(screen.queryByText('我先把素材读出来，再看它适不适合套周报。')).toBeNull();
    expect(screen.getAllByText('Office Agent')).toHaveLength(1);

    fireEvent.click(screen.getByRole('button', { name: /执行过程/ }));
    expect(screen.getByText('我先把素材读出来，再看它适不适合套周报。')).toBeInTheDocument();
  });

  it('等待审批时提示「确认上方审批后自动继续」', () => {
    render(<ChatStream items={items} status="waiting_approval" emptyState={null} />);
    expect(screen.getByText('运行已暂停，确认上方审批后自动继续')).toBeInTheDocument();
  });

  it('审批卡内联在对话流里（不再依赖右栏）', () => {
    const approval: ApprovalItem = {
      approval_id: 'ap_1',
      run_id: 'r1',
      tool: 'doc.generate_report',
      risk: 'high',
      message: '是否生成报告？',
      preview: {},
      created_at: AT,
      decision: null,
      submitting: false,
      error: null,
    };
    render(
      <ChatStream
        items={items}
        status="waiting_approval"
        emptyState={null}
        approvals={[approval]}
        onDecision={vi.fn()}
      />,
    );
    expect(screen.getByLabelText('待确认的审批')).toBeInTheDocument();
    expect(screen.getByText('需要你确认 1 项')).toBeInTheDocument();
  });

  it('用户向上翻阅时出现「回到底部」，点击后收起', () => {
    render(<ChatStream items={items} status="idle" emptyState={null} />);
    const stream = screen.getByTestId('chat-stream');
    // jsdom 没实现滚动 API，手动打桩，否则 scrollToBottom 会抛错、pinned 设不回去
    const scrollTo = vi.fn();
    Object.defineProperty(stream, 'scrollTo', { value: scrollTo, configurable: true });
    // jsdom 不做布局，手动给一组尺寸：滚动到中途 → 距离底部超过阈值
    Object.defineProperty(stream, 'scrollHeight', { value: 2000, configurable: true });
    Object.defineProperty(stream, 'clientHeight', { value: 600, configurable: true });
    Object.defineProperty(stream, 'scrollTop', { value: 100, configurable: true, writable: true });

    fireEvent.scroll(stream);
    const backToBottom = screen.getByRole('button', { name: '回到底部' });
    expect(backToBottom).toBeInTheDocument();

    fireEvent.click(backToBottom);
    expect(scrollTo).toHaveBeenCalled();
    expect(screen.queryByRole('button', { name: '回到底部' })).toBeNull();
  });

  it('已在底部时不显示「回到底部」', () => {
    render(<ChatStream items={items} status="idle" emptyState={null} />);
    const stream = screen.getByTestId('chat-stream');
    Object.defineProperty(stream, 'scrollHeight', { value: 600, configurable: true });
    Object.defineProperty(stream, 'clientHeight', { value: 600, configurable: true });
    Object.defineProperty(stream, 'scrollTop', { value: 0, configurable: true, writable: true });

    fireEvent.scroll(stream);
    expect(screen.queryByRole('button', { name: '回到底部' })).toBeNull();
  });
});

/* ------------------------------------------------------------------ */
/* StatusBar                                                           */
/* ------------------------------------------------------------------ */

describe('StatusBar', () => {
  const health = (status: HealthState['status']): HealthState => ({
    status,
    mode: status === 'ok' ? 'real' : null,
    version: '0.2.0',
    checked_at: AT,
  });

  function renderBar(overrides: Partial<Parameters<typeof StatusBar>[0]> = {}) {
    const props = {
      health: health('ok'),
      mode: null,
      isMockMode: false,
      degraded: false,
      connection: 'idle' as const,
      runError: null,
      notice: null,
      onRetryRun: vi.fn(),
      onRetryHealth: vi.fn(),
      onDismissNotice: vi.fn(),
      rightOpen: true,
      onToggleRightPanel: vi.fn(),
      leftOpen: true,
      onToggleLeftPanel: () => {},
      ...overrides,
    };
    const view = render(<StatusBar {...props} />);
    return { ...props, unmount: view.unmount };
  }

  it('模式徽标：本地 mock 优先，其次 real / mock / 未知', () => {
    const { unmount } = render(
      <StatusBar
        health={health('ok')}
        mode={null}
        isMockMode
        degraded={false}
        connection="idle"
        runError={null}
        notice={null}
        onRetryRun={vi.fn()}
        onRetryHealth={vi.fn()}
        onDismissNotice={vi.fn()}
        rightOpen
        onToggleRightPanel={vi.fn()}
        leftOpen
        onToggleLeftPanel={() => {}}
      />,
    );
    expect(screen.getByText('本地 mock 事件流')).toBeInTheDocument();
    unmount();

    renderBar({});
    expect(screen.getByText('real 模型')).toBeInTheDocument();
  });

  it('模式为 mock 连接器 / 未知时徽标不同', () => {
    const { unmount } = renderBar({ health: health('unknown'), mode: 'mock' });
    expect(screen.getByText('mock 连接器')).toBeInTheDocument();
    unmount();

    renderBar({ health: health('unknown'), mode: null });
    expect(screen.getByText('模式未知')).toBeInTheDocument();
  });

  it('连接状态文案与 idle 不显示', () => {
    const reconnecting = renderBar({ connection: 'reconnecting' });
    expect(screen.getByText('断线重连中')).toBeInTheDocument();
    reconnecting.unmount();

    const open = renderBar({ connection: 'open' });
    expect(screen.getByText('事件流已连接')).toBeInTheDocument();
    open.unmount();

    renderBar({ connection: 'idle' });
    expect(screen.queryByText('事件流已连接')).toBeNull();
    expect(screen.queryByText('断线重连中')).toBeNull();
  });

  it('运行失败条：可重试时给重试按钮，点击回调', () => {
    const props = renderBar({
      runError: { code: 'MODEL_TIMEOUT', message: '模型超时', retryable: true },
    });

    expect(screen.getByText('MODEL_TIMEOUT')).toBeInTheDocument();
    expect(screen.getByText('模型超时')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /重试/ }));
    expect(props.onRetryRun).toHaveBeenCalledTimes(1);
  });

  it('不可重试的错误不显示重试按钮', () => {
    renderBar({ runError: { code: 'INTERNAL', message: '内部错误', retryable: false } });
    expect(screen.queryByRole('button', { name: /重试/ })).toBeNull();
  });

  it('通知条：error 与 info 两种色调，可关闭，带 trace', () => {
    const props = renderBar({
      notice: { kind: 'error', text: '上传失败', traceId: 'tr-1' },
    });

    expect(screen.getByText('上传失败')).toBeInTheDocument();
    expect(screen.getByText('tr-1')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: '关闭提示' }));
    expect(props.onDismissNotice).toHaveBeenCalledTimes(1);
  });

  it('后端不可达时给连接指引（mock 模式下不出现）', () => {
    const unreachable = renderBar({ health: health('unreachable') });
    expect(screen.getByText(/还没连上本地服务/)).toBeInTheDocument();
    unreachable.unmount();

    // mock 模式本来就没有后端可连，这条提示不该出现
    const { unmount } = render(
      <StatusBar
        health={health('unreachable')}
        mode={null}
        isMockMode
        degraded={false}
        connection="idle"
        runError={null}
        notice={null}
        onRetryRun={vi.fn()}
        onRetryHealth={vi.fn()}
        onDismissNotice={vi.fn()}
        rightOpen
        onToggleRightPanel={vi.fn()}
        leftOpen
        onToggleLeftPanel={() => {}}
      />,
    );
    expect(screen.queryByText(/还没连上本地服务/)).toBeNull();
    unmount();
  });

  it('mock 模式给出 fixture 说明横幅', () => {
    renderBar({ isMockMode: true, health: health('ok') });
    expect(screen.getByText(/fixture/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: '切换到真实后端' })).toBeInTheDocument();
  });

  it('降级运行提示', () => {
    renderBar({ degraded: true });
    expect(screen.getByText(/本次运行已降级/)).toBeInTheDocument();
  });

  // 顶栏不再放「审计」按钮：一个会话要不要看审计是上下文动作，
  // 已经挂在右栏「产物 / 本次会话」旁边；顶栏再放一个只会跟主题、右栏开关抢位置。
  it('顶栏不再放审计按钮', () => {
    renderBar();
    expect(screen.queryByRole('button', { name: '审计' })).toBeNull();
  });

  it('右栏开关按钮文案随状态切换', () => {
    const props = renderBar({ rightOpen: true });
    fireEvent.click(screen.getByRole('button', { name: '收起右栏' }));
    expect(props.onToggleRightPanel).toHaveBeenCalledTimes(1);
  });
});

/* ------------------------------------------------------------------ */
/* EmptyState                                                          */
/* ------------------------------------------------------------------ */

describe('EmptyState', () => {
  it('只保留上传入口，不再出现模板', () => {
    const onUploadRequest = vi.fn();
    render(<EmptyState mock onUploadRequest={onUploadRequest} />);

    expect(screen.getByText('把一份材料，变成可交付的文档')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /上传素材/ }));
    expect(onUploadRequest).toHaveBeenCalledTimes(1);
    expect(screen.queryByText(/或从模板开始/)).toBeNull();
  });

  it('底部那句「会不会外发」跟着引擎走，真实模型下不能还写演示模式', () => {
    const { rerender } = render(<EmptyState mock onUploadRequest={() => {}} />);
    expect(screen.getByText(/演示模式（不联网）/)).toBeInTheDocument();

    rerender(<EmptyState mock={false} onUploadRequest={() => {}} />);
    expect(screen.queryByText(/演示模式（不联网）/)).toBeNull();
    expect(screen.getByText(/素材会发送给模型解析/)).toBeInTheDocument();
  });
});
