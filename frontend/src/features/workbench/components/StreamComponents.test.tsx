/**
 * 工作台展示组件：Markdown / 气泡 / 思考块 / 流容器 / 状态栏 / 空态。
 *
 * 这些组件没有业务请求，测的是「给定状态渲染成什么样」——
 * 容易写、但恰好是分支最密集的一层（流式中 / 折叠 / 降级 / 断线 / 未连接…）。
 */
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { MemoryRouter } from 'react-router-dom';
import { setThinkingView } from '../../../shared/lib/thinking-pref';
import { Markdown } from '../../../shared/ui/Markdown';
import { promptsApi } from '../api/prompts';
import { ChatStream } from './ChatStream';
import { EmptyState } from './EmptyState';
import { MessageBubble } from './MessageBubble';
import { StatusBar } from './StatusBar';
import { ThinkingBlock } from './ThinkingBlock';
import type { ArtifactItem, PlanSnapshot } from '../../../shared/types/view';
import type { ChatMessage, HealthState, ThinkingItem, TimelineItem } from '../state/workbench';

const AT = '2026-10-24T12:00:00.000Z';

vi.mock('../api/prompts', () => ({
  promptsApi: { enhance: vi.fn() },
}));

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

  it('assistant 抬头用品牌文档图标，和侧边栏同源', () => {
    const { container } = render(<MessageBubble message={message()} />);
    const mark = container.querySelector('svg[viewBox="0 0 512 512"]');
    expect(mark).not.toBeNull();
    expect(mark).toHaveAttribute('width', '18');
    expect(container.querySelector('.bg-brand')).toBeNull();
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
  it('决策行：一行淡字，没有「正在思考 / 已思考」这类壳', () => {
    render(<ThinkingBlock thinking={thinking({ content: '两份表头口径对不上，先按第一份算' })} />);

    expect(screen.getByText('两份表头口径对不上，先按第一份算')).toBeInTheDocument();
    // 以前这里是一块卡片 + 「已思考 3.2 秒」+ 展开按钮，一句话的事被做成了面板
    expect(screen.queryByText(/正在思考|已思考/)).toBeNull();
    expect(screen.queryByRole('button')).toBeNull();
    expect(document.querySelector('[data-thinking-kind="decision"]')).not.toBeNull();
  });

  it('某一步没成时用告警语气', () => {
    render(
      <ThinkingBlock thinking={thinking({ kind: 'error', content: '读素材没成（文档加密）' })} />,
    );

    const line = screen.getByText('读素材没成（文档加密）');
    expect(line.className).toContain('text-warn');
    expect(document.querySelector('[data-thinking-kind="error"]')).not.toBeNull();
  });

  it('停下来问你的时候是另一种语气', () => {
    render(<ThinkingBlock thinking={thinking({ kind: 'ask', content: '两份表头按哪个算？' })} />);
    expect(document.querySelector('[data-thinking-kind="ask"]')).not.toBeNull();
  });

  it('流式中带光标、内容实时出现', () => {
    render(<ThinkingBlock thinking={thinking({ streaming: true, content: '先按第一个来' })} />);

    expect(screen.getByText('先按第一个来')).toBeInTheDocument();
    expect(document.querySelector('.caret')).not.toBeNull();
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
    // 决策行直接摊在对话里，不再折进「思考过程」那一行
    expect(within(stream).getByText('思考中')).toBeInTheDocument();
    expect(within(stream).queryByText('空态')).toBeNull();
  });

  it('运行中「思路」在主对话；完成后只剩推理原文，不再叠一份归档', () => {
    const reasoning = '用户要周报，但会话里只有一份文档。先确认有没有进展数据，没有就不能硬套周报。';
    const split: TimelineItem[] = [
      { kind: 'message', id: 'm1', message: message({ role: 'user', content: '写周报' }) },
      {
        kind: 'thinking',
        id: 'r1',
        thinking: thinking({
          content: reasoning,
          kind: 'reasoning',
          step_index: 1,
        }),
      },
      {
        kind: 'thinking',
        id: 'x1',
        thinking: thinking({
          content: '先把素材过一遍，确认哪些内容能直接写成章节。',
          kind: 'micro',
          step_index: 1,
          started_at: AT,
          ended_at: AT,
        }),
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
      { kind: 'message', id: 'm2', message: message({ content: '好的' }) },
    ];
    const { rerender } = render(<ChatStream items={split} status="streaming" emptyState={null} />);

    // 运行中默认折叠成一行（标题是「展开执行过程」），不把过程铺满对话；点开才看思路。
    const collapsed = screen.getByTitle('展开执行过程');
    expect(collapsed).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByRole('region', { name: '思路' })).toBeNull();
    fireEvent.click(collapsed);
    const activity = screen.getByTitle('收起执行过程');
    expect(activity).toHaveAttribute('aria-expanded', 'true');

    // 运行中思路区只放中文旁白：工具动作（列出素材）已经在下面的执行明细里，
    // 不再在思路上重复一遍，所以这里只校验提炼句。
    const liveThought = screen.getByRole('region', { name: '思路' });
    expect(within(liveThought).getByText('先把素材过一遍，确认哪些内容能直接写成章节。')).toBeInTheDocument();
    // 推理原文默认折叠，点开深度思考后才出现；不混进「思路」的进度句。
    expect(screen.queryByRole('region', { name: '深度思考原文' })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: '展开深度思考' }));
    const liveDeep = screen.getByRole('region', { name: '深度思考原文' });
    expect(within(liveDeep).getByText(reasoning)).toBeInTheDocument();

    // 收起后切到完成态，此时应回到「已完成」一行折叠态
    fireEvent.click(screen.getByTitle('收起执行过程'));
    rerender(<ChatStream items={split} status="done" emptyState={null} />);

    // 跑完：主对话不再留「思路」，但推理原文还在深度思考里
    expect(
      screen.queryByText('先把素材过一遍，确认哪些内容能直接写成章节。'),
    ).toBeNull();
    expect(screen.queryByRole('region', { name: '思路' })).toBeNull();
    // 完成态先收成「已完成 + 总时长」，点开才出现两层入口
    fireEvent.click(screen.getByRole('button', { name: /已完成/ }));
    const deep = screen.getByRole('button', { name: /深度思考/ });
    expect(deep).not.toHaveTextContent('段');
    // 步数不进折叠条：用户关心的是「想了什么」，不是「跑了几步」。
    expect(deep).not.toHaveTextContent('步');

    fireEvent.click(deep);
    expect(screen.getByTestId('deep-thought-scroll')).toBeInTheDocument();
    const deepBody = screen.getByRole('region', { name: '深度思考原文' });
    expect(within(deepBody).getByText(reasoning)).toBeInTheDocument();
    // 不再有逐条「推理原文 · N」的节点，也不再把主对话进度复制一份归档
    expect(screen.queryByText('推理原文')).toBeNull();
    expect(within(deepBody).queryByText('先把素材过一遍，确认哪些内容能直接写成章节。')).toBeNull();

    // 长推理已经能滚动时，也不在底部弹「向下滑动查看全部」：右侧滑块足够，
    // 按钮只会压住最后一行正文。这里把尺寸撑开后再滚一下，复现 canScroll=true。
    const scroll = screen.getByTestId('deep-thought-scroll');
    Object.defineProperty(scroll, 'scrollHeight', { configurable: true, value: 1200 });
    Object.defineProperty(scroll, 'clientHeight', { configurable: true, value: 300 });
    Object.defineProperty(scroll, 'scrollTop', { configurable: true, value: 0, writable: true });
    fireEvent.scroll(scroll);
    expect(screen.queryByText('向下滑动查看全部')).toBeNull();
  });

  it('连续的工具 / 计划 / 子智能体默认收成一行「思考过程」', () => {
    const traceItems: TimelineItem[] = [
      {
        kind: 'thinking',
        id: 'tr1',
        thinking: thinking({
          kind: 'reasoning',
          content: '先确认这一轮到底要交付什么，再决定读哪些素材。',
        }),
      },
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

    const { rerender } = render(
      <ChatStream items={traceItems} status="streaming" emptyState={null} />,
    );
    // 运行中默认折叠（2026-12-18 用户要求）：只露一行状态 + 计划进度，
    // 点「展开过程」才铺出明细、子智能体和深度思考入口。
    const activity = screen.getByTitle('展开执行过程');
    expect(activity).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByText('文档智能体')).toBeNull();
    expect(screen.queryByRole('button', { name: /深度思考/ })).toBeNull();

    fireEvent.click(activity);
    expect(screen.getByTitle('收起执行过程')).toHaveAttribute('aria-expanded', 'true');
    const summary = screen.getByRole('button', { name: /深度思考/ });
    expect(summary).not.toHaveTextContent('1/2');
    expect(summary).not.toHaveTextContent('段');
    expect(screen.getByText('文档智能体')).toBeInTheDocument();
    // 深度思考默认折叠：先只看到入口，点开才出现推理正文。
    expect(screen.queryByText('先确认这一轮到底要交付什么，再决定读哪些素材。')).toBeNull();
    fireEvent.click(summary);
    expect(screen.getByText('先确认这一轮到底要交付什么，再决定读哪些素材。')).toBeInTheDocument();

    // 想收起来时点这一行仍然能收成一行。
    fireEvent.click(screen.getByTitle('收起执行过程'));
    expect(screen.queryByText('文档智能体')).toBeNull();
    fireEvent.click(screen.getByTitle('展开执行过程'));

    // 跑完后：「已完成」点开是思路；工具明细收成一行，点开才铺出来
    rerender(<ChatStream items={traceItems} status="done" emptyState={null} />);
    fireEvent.click(screen.getByRole('button', { name: /已完成/ }));
    expect(screen.queryByText('共 1 个素材文件')).toBeNull();
    fireEvent.click(screen.getByText('执行明细'));
    expect(screen.getByText('共 1 个素材文件')).toBeInTheDocument();
    expect(screen.getByText('文档智能体')).toBeInTheDocument();
  });

  /**
   * 产物的时序：这一轮没跑完，产物就不进对话。
   *
   * 以前只压到「开口说第一句」就放出来，于是用户看到的是半成品——脚本还在重跑、
   * 同名文件随时会被覆盖，点预览不是「产物不存在」就是旧内容。结果还没定稿，
   * 不该先摆上桌。
   */
  describe('本轮产物等跑完再现身', () => {
    const doc = (overrides: Partial<ArtifactItem> = {}): ArtifactItem => ({
      artifact_id: 'a1',
      type: 'docx',
      filename: '周报.docx',
      size: 2048,
      download_url: '/api/v1/artifacts/a1/download',
      preview_url: '/api/v1/artifacts/a1/preview',
      run_id: 'r1',
      created_at: AT,
      meta_status: 'idle',
      meta_error: null,
      meta: null,
      ...overrides,
    });

    it('还在跑、且一句思考都没有时，本轮产物先压住', () => {
      render(
        <ChatStream
          items={[]}
          status="streaming"
          artifacts={[doc()]}
          currentRunId="r1"
          emptyState={null}
        />,
      );
      expect(screen.queryByLabelText('本次产物')).toBeNull();
    });

    it('已经说过话了也先压着：脚本还在重跑，同名文件随时会被覆盖', () => {
      render(
        <ChatStream
          items={[{ kind: 'thinking', id: 't1', thinking: thinking({ content: '先定骨架' }) }]}
          status="streaming"
          artifacts={[doc()]}
          currentRunId="r1"
          emptyState={null}
        />,
      );
      expect(screen.queryByLabelText('本次产物')).toBeNull();
    });

    it('等审批时也压着：这一轮还没结束', () => {
      render(
        <ChatStream
          items={[{ kind: 'thinking', id: 't1', thinking: thinking({ content: '要写盘了' }) }]}
          status="waiting_approval"
          artifacts={[doc()]}
          currentRunId="r1"
          emptyState={null}
        />,
      );
      expect(screen.queryByLabelText('本次产物')).toBeNull();
    });

    it('执行过程中连上一轮的旧产物也一起收起来：跑的时候不要有产物栏', () => {
      // 2026-12-18 用户要求：执行过程中产物这一栏整块不出现，任务结束后再出现。
      // 以前只压本轮，屏幕上还挂着上一轮 12MB 的旧 mp4，看着像已经交付了。
      render(
        <ChatStream
          items={[]}
          status="streaming"
          artifacts={[doc({ artifact_id: 'old', run_id: 'r0' })]}
          currentRunId="r1"
          emptyState={null}
        />,
      );
      expect(screen.queryByLabelText('本次产物')).toBeNull();
    });

    it('跑完了就直接摆出来（思考被设置隐藏时也一样）', () => {
      render(
        <ChatStream
          items={[]}
          status="done"
          artifacts={[doc()]}
          currentRunId="r1"
          emptyState={null}
        />,
      );
      expect(screen.getByLabelText('本次产物')).toBeInTheDocument();
    });
  });

  it('中断的那一轮显示「已中断」并默认摊开过程，不装作已完成', () => {
    // 2026-12-18 用户反馈：运行被中断后，过程整块消失、只留一行「已完成」，
    // 看起来像思维链崩了。真实事件里这种轮次是「用户说过话、没有 assistant 回复」。
    const interrupted: TimelineItem[] = [
      { kind: 'message', id: 'u1', message: message({ role: 'user', content: '做个视频' }) },
      { kind: 'thinking', id: 't1', thinking: thinking({ content: '先看素材' }) },
    ];
    render(
      <ChatStream
        items={interrupted}
        status="error"
        runError={{ message: '服务重启，这次运行已中断' }}
        emptyState={null}
      />,
    );
    expect(screen.getByRole('button', { name: /已中断/ })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /已完成/ })).toBeNull();
    expect(screen.getByText('服务重启，这次运行已中断')).toBeInTheDocument();
    // 默认摊开：过程就在眼前，不用再点一次。
    expect(screen.getByText('先看素材')).toBeInTheDocument();
  });

  it('中断的那一轮下面直接给「继续工作」，点一下带出用户原本的想法', () => {
    const onContinue = vi.fn();
    const interrupted: TimelineItem[] = [
      { kind: 'message', id: 'u1', message: message({ role: 'user', content: '整理素材出周报' }) },
      { kind: 'thinking', id: 't1', thinking: thinking({ content: '先看素材' }) },
    ];
    render(
      <ChatStream
        items={interrupted}
        status="error"
        runError={{ message: '服务重启，这次运行已中断', retryable: true }}
        onContinue={onContinue}
        emptyState={null}
      />,
    );
    const button = screen.getByRole('button', { name: '继续工作' });
    fireEvent.click(button);
    expect(onContinue).toHaveBeenCalledWith('整理素材出周报');
  });

  it('更早的失败轮次不摆「继续工作」：只续最近中断的那一桩', () => {
    const olderFailed: TimelineItem[] = [
      { kind: 'message', id: 'u1', message: message({ role: 'user', content: '旧任务' }) },
      { kind: 'message', id: 'u2', message: message({ role: 'user', content: '新任务' }) },
      { kind: 'message', id: 'm2', message: message({ content: '新任务已经做完了' }) },
    ];
    render(
      <ChatStream
        items={olderFailed}
        status="done"
        onContinue={vi.fn()}
        emptyState={null}
      />,
    );
    expect(screen.queryByRole('button', { name: '继续工作' })).toBeNull();
  });

  it('明确不可重试的错误不摆「继续工作」按钮', () => {
    const interrupted: TimelineItem[] = [
      { kind: 'message', id: 'u1', message: message({ role: 'user', content: '写周报' }) },
    ];
    render(
      <ChatStream
        items={interrupted}
        status="error"
        runError={{ message: '还没有可用的模型', retryable: false }}
        onContinue={vi.fn()}
        emptyState={null}
      />,
    );
    expect(screen.queryByRole('button', { name: '继续工作' })).toBeNull();
  });

  it('没有推理原文、也没有计划时，不显示空的深度思考入口', () => {
    const simple: TimelineItem[] = [
      { kind: 'message', id: 'u1', message: message({ role: 'user', content: '在吗' }) },
      { kind: 'thinking', id: 't1', thinking: thinking({ content: '先回一句' }) },
      {
        kind: 'tool',
        id: 'to1',
        tool: {
          id: 'to1',
          run_id: 'r1',
          tool: 'file.list',
          ok: true,
          risk: 'low',
          summary: '没有素材',
          duration_ms: 0,
          created_at: AT,
        },
      },
      { kind: 'message', id: 'm1', message: message({ content: '在。你说。' }) },
    ];

    render(<ChatStream items={simple} status="done" emptyState={null} />);
    expect(screen.queryByRole('button', { name: /深度思考/ })).toBeNull();
    expect(screen.queryByRole('button', { name: /执行过程/ })).toBeNull();
  });

  it('旁白收进思考过程：对话里只剩一条正式回复，不再每条都挂「Office Agent」抬头', () => {
    const itemsWithNote: TimelineItem[] = [
      { kind: 'message', id: 'u1', message: message({ role: 'user', content: '整理素材' }) },
      { kind: 'thinking', id: 't1', thinking: thinking({ content: '先读素材' }) },
      {
        kind: 'thinking',
        id: 'tr1',
        thinking: thinking({
          kind: 'reasoning',
          content: '旁白只是过程记录，真正的推理要单独留在深度思考里。',
        }),
      },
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
        message: message({ content: '摘要已生成，可在产物与回收下载。' }),
      },
    ];

    render(<ChatStream items={itemsWithNote} status="done" emptyState={null} />);

    // 折叠态只看得到一行「已完成」，旁白不占对话区
    expect(screen.queryByText('我先把素材读出来，再看它适不适合套周报。')).toBeNull();
    expect(screen.getAllByText('Office Agent')).toHaveLength(1);

    fireEvent.click(screen.getByRole('button', { name: /已完成/ }));
    // 明细默认折叠，旁白跟着明细一起收着；点开「执行明细」才出现。
    expect(screen.queryByText('我先把素材读出来，再看它适不适合套周报。')).toBeNull();
    fireEvent.click(screen.getByText('执行明细'));
    expect(screen.getByText('我先把素材读出来，再看它适不适合套周报。')).toBeInTheDocument();
  });

  it('你说 → 过程一行 → 回答：思考过程落在用户这句话下面、正文上面', () => {
    const turn: TimelineItem[] = [
      { kind: 'message', id: 'u1', message: message({ role: 'user', content: '把格式调一下' }) },
      { kind: 'thinking', id: 't1', thinking: thinking({ content: '先看它原来是什么结构' }) },
      {
        kind: 'thinking',
        id: 'tr1',
        thinking: thinking({
          kind: 'reasoning',
          content: '先确认原稿结构，再决定改哪几处格式，不能一上来就覆盖全文。',
        }),
      },
      {
        kind: 'tool',
        id: 'to1',
        tool: {
          id: 'to1',
          run_id: 'r1',
          tool: 'code.run_python',
          ok: true,
          risk: 'high',
          summary: '脚本执行完成，产出 1 个文件',
          duration_ms: 1400,
          created_at: AT,
        },
      },
      { kind: 'message', id: 'm1', message: message({ content: '调好了，文件在下面' }) },
    ];

    const artifacts = [
      {
        artifact_id: 'ar_1',
        type: 'docx',
        filename: '走观秋.docx',
        size: 1024,
        download_url: '/api/v1/artifacts/ar_1/download',
        preview_url: '/api/v1/artifacts/ar_1/preview',
        run_id: 'r1',
        created_at: AT,
        meta_status: 'idle' as const,
        meta_error: null,
        meta: null,
      },
    ];

    const { container } = render(
      <ChatStream items={turn} status="done" artifacts={artifacts} emptyState={null} />,
    );

    const text = container.textContent ?? '';
    const said = text.indexOf('把格式调一下');
    const decided = text.indexOf('先看它原来是什么结构');
    const replied = text.indexOf('调好了，文件在下面');
    const worked = text.indexOf('已完成');
    // 阅读顺序：你说 → 它怎么定 → 完成态入口（点开才是过程）→ 它答了什么 → 给了什么文件
    expect(said).toBeGreaterThan(-1);
    expect(decided).toBeGreaterThan(said);
    expect(worked).toBeGreaterThan(decided);
    expect(replied).toBeGreaterThan(worked);
    expect(replied).toBeLessThan(text.indexOf('走观秋.docx'));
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
    version: '0.3.0',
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
    const view = render(
      <MemoryRouter>
        <StatusBar {...props} />
      </MemoryRouter>,
    );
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

  it('运行未完成时只给恢复动作，不展示技术错误码', () => {
    const props = renderBar({
      runError: { code: 'MODEL_TIMEOUT', message: '模型超时', retryable: true },
    });

    expect(screen.queryByText('MODEL_TIMEOUT')).toBeNull();
    expect(screen.queryByText('模型超时')).toBeNull();
    expect(screen.getByText(/已保留现有内容/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /继续/ }));
    expect(props.onRetryRun).toHaveBeenCalledTimes(1);
  });

  it('不可重试时只保留中性说明，不给继续按钮', () => {
    renderBar({ runError: { code: 'INTERNAL', message: '内部错误', retryable: false } });
    expect(screen.queryByRole('button', { name: /继续/ })).toBeNull();
    expect(screen.getByText(/可以继续使用其他功能/)).toBeInTheDocument();
  });

  it('通知条：错误细节不露出，只留中性恢复说明，可关闭', () => {
    const props = renderBar({
      notice: { kind: 'error', text: '上传失败', traceId: 'tr-1' },
    });

    expect(screen.queryByText('上传失败')).toBeNull();
    expect(screen.queryByText('tr-1')).toBeNull();
    expect(screen.getByText(/已保留当前内容/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: '关闭提示' }));
    expect(props.onDismissNotice).toHaveBeenCalledTimes(1);
  });

  it('后端不可达时给连接指引（mock 模式下不出现）', () => {
    const unreachable = renderBar({ health: health('unreachable') });
    expect(screen.getByText(/正在连接本地服务/)).toBeInTheDocument();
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
    expect(screen.queryByText(/正在连接本地服务/)).toBeNull();
    unmount();
  });

  it('mock 模式给出 fixture 说明横幅', () => {
    renderBar({ isMockMode: true, health: health('ok') });
    expect(screen.getByText(/fixture/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: '切换到真实后端' })).toBeInTheDocument();
  });

  it('降级运行提示说清本地稳妥模式，不展示失败原因', () => {
    // 用户不该在界面里看到「不可用 / 没有调用」这类词；原因只留在设置与日志。
    renderBar({ degraded: true, degradedReason: 'deepseek: 模型返回空内容' });
    expect(screen.getByText(/本地稳妥模式/)).toBeInTheDocument();
    expect(screen.getByText(/不会产生任何费用/)).toBeInTheDocument();
    expect(screen.queryByText(/模型返回空内容/)).toBeNull();
  });

  it('降级横幅最多挂 2 秒，之后自动收起', () => {
    vi.useFakeTimers();
    try {
      renderBar({ degraded: true });
      expect(screen.getByText(/本地稳妥模式/)).toBeInTheDocument();

      act(() => {
        vi.advanceTimersByTime(1999);
      });
      expect(screen.getByText(/本地稳妥模式/)).toBeInTheDocument();

      act(() => {
        vi.advanceTimersByTime(1);
      });
      expect(screen.queryByText(/本地稳妥模式/)).toBeNull();
    } finally {
      vi.useRealTimers();
    }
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
  it('上传入口与三张可编辑提示词卡都在，且不再出现模板入口', () => {
    const onUploadRequest = vi.fn();
    render(<EmptyState onUploadRequest={onUploadRequest} />);

    expect(screen.getByText('把一份材料，变成可交付的文档')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /上传素材/ }));
    expect(onUploadRequest).toHaveBeenCalledTimes(1);
    expect(screen.queryByText(/或从模板开始/)).toBeNull();
  });

  it('「会不会外发」只在输入区说一次，空状态不再重复同一句', () => {
    render(<EmptyState onUploadRequest={() => {}} />);
    expect(screen.queryByText(/演示模式（不联网）/)).toBeNull();
    expect(screen.queryByText(/素材会发送给模型解析/)).toBeNull();
  });

  it('空状态不再挂「继续上次」入口（那条放在左栏会话列表里更合适）', () => {
    render(<EmptyState onUploadRequest={() => {}} />);
    expect(screen.queryByRole('button', { name: /继续/ })).toBeNull();
  });

  it('点默认卡填入的是完整任务说明，不是标题或一句短提示', () => {
    window.localStorage.clear();
    const onPickStarter = vi.fn();
    render(<EmptyState onUploadRequest={() => {}} onPickStarter={onPickStarter} />);

    fireEvent.click(screen.getByRole('button', { name: /^整理成周报/ }));
    expect(onPickStarter).toHaveBeenCalledWith(expect.stringContaining('按“已完成 / 进行中'));
    expect((onPickStarter.mock.calls[0]?.[0] ?? '').length).toBeGreaterThan(80);
  });

  it('可编辑常用提示词：改内容自动识别标题，手动标题优先，保存后卡片和本地存储都更新', () => {
    window.localStorage.clear();
    const onPickStarter = vi.fn();
    render(<EmptyState onUploadRequest={() => {}} onPickStarter={onPickStarter} />);

    fireEvent.click(screen.getByRole('button', { name: '编辑“整理成周报”' }));
    const dialog = screen.getByRole('dialog');
    const prompt = within(dialog).getByLabelText('完整提示词');

    fireEvent.change(prompt, {
      target: {
        value: '把会议记录整理成纪要，列出待办、负责人和截止时间；缺失的信息标待补充。',
      },
    });
    expect(within(dialog).getByLabelText('卡片标题')).toHaveValue('会议纪要转待办');

    fireEvent.change(within(dialog).getByLabelText('卡片标题'), {
      target: { value: '客户会议跟进' },
    });
    fireEvent.click(within(dialog).getByRole('button', { name: '保存' }));

    expect(screen.getByText('客户会议跟进')).toBeInTheDocument();
    const stored = JSON.parse(window.localStorage.getItem('oa:starter-prompts') ?? '[]') as {
      title: string;
      prompt: string;
    }[];
    expect(stored[0]?.title).toBe('客户会议跟进');
    expect(stored[0]?.prompt).toContain('会议记录');

    fireEvent.click(screen.getByRole('button', { name: /^客户会议跟进/ }));
    expect(onPickStarter).toHaveBeenCalledWith(expect.stringContaining('会议记录'));
    window.localStorage.clear();
  });

  it('AI 辅助撰写会把结果写回完整提示词，并说明来源', async () => {
    window.localStorage.clear();
    vi.mocked(promptsApi.enhance).mockClear();
    vi.mocked(promptsApi.enhance).mockResolvedValue({
      data: {
        text: '任务：把上传材料整理成周报\n输出结构：已完成、进行中、风险、下周计划\n约束：只用素材内容，缺失标待补充',
        source: 'model',
        model: 'deepseek-chat',
        note: '',
        additions: ['结构', '约束'],
      },
      traceId: null,
    });
    render(<EmptyState onUploadRequest={() => {}} />);

    fireEvent.click(screen.getByRole('button', { name: '编辑“整理成周报”' }));
    const dialog = screen.getByRole('dialog');
    fireEvent.click(within(dialog).getByRole('button', { name: 'AI 辅助撰写' }));

    await waitFor(() => {
      expect(
        (within(dialog).getByLabelText('完整提示词') as HTMLTextAreaElement).value,
      ).toContain('把上传材料整理成周报');
    });
    expect(promptsApi.enhance).toHaveBeenCalledWith(
      expect.objectContaining({
        text: expect.stringMatching(/任务：整理成周报[\s\S]*用途：进展、风险、下周计划/),
      }),
      expect.any(AbortSignal),
    );
    expect(within(dialog).getByText('AI 已起草，可直接改；也可以再点一次换个写法。')).toBeInTheDocument();
    window.localStorage.clear();
  });
});

/* ------------------------------------------------------------------ */
/* 主对话任务进度                                                       */
/* ------------------------------------------------------------------ */

describe('ExecutionTrace 任务进度', () => {
  const planItems: TimelineItem[] = [
    { kind: 'message', id: 'u1', message: message({ role: 'user', content: '把材料整理成摘要' }) },
    {
      kind: 'plan',
      id: 'p1',
      plan: {
        run_id: 'r1',
        task_title: '整理摘要',
        todos: [
          { id: '1', content: '读取四份素材', status: 'completed' },
          { id: '2', content: '核对章节结构', status: 'completed' },
          { id: '3', content: '统一标题层级', status: 'completed' },
          { id: '4', content: '生成摘要文档', status: 'in_progress' },
        ],
        updated_at: AT,
      },
    },
    {
      kind: 'tool',
      id: 't1',
      tool: {
        id: 't1',
        run_id: 'r1',
        tool: 'doc.read_material',
        ok: true,
        risk: 'low',
        summary: '正在读取第 4 份素材',
        duration_ms: 0,
        created_at: AT,
      },
    },
  ];

  it('运行中默认只露一行当前动作，不再铺计划步骤清单', () => {
    render(<ChatStream items={planItems} status="streaming" emptyState={null} />);

    // 当前动作是真实工具摘要，不是拿计划文案冒充执行状态。
    expect(screen.getByText('正在读取第 4 份素材')).toBeInTheDocument();
    expect(screen.getByText('执行中')).toBeInTheDocument();
    // 旧的三层进度卡（步数 + 前 N 步合并 + 待开始）默认不再出现。
    expect(screen.queryByRole('region', { name: '任务进度：整理摘要' })).toBeNull();
    expect(screen.queryByText('第 4 步 / 共 4 步')).toBeNull();
    expect(screen.queryByText('前 3 步已完成')).toBeNull();
    expect(screen.queryByText('生成摘要文档')).toBeNull();
    expect(screen.queryByText('待开始')).toBeNull();
  });

  it('计划更新时，新的当前步骤会替换掉旧的一行动作', () => {
    const nextPlanItems: TimelineItem[] = [
      { kind: 'message', id: 'u1', message: message({ role: 'user', content: '把材料整理成摘要' }) },
      {
        kind: 'plan',
        id: 'p2',
        plan: {
          run_id: 'r1',
          task_title: '整理摘要',
          todos: [
            { id: '1', content: '读取四份素材', status: 'completed' },
            { id: '2', content: '核对章节结构', status: 'completed' },
            { id: '3', content: '统一标题层级', status: 'completed' },
            { id: '4', content: '生成摘要文档', status: 'completed' },
            { id: '5', content: '核对最终页码', status: 'in_progress' },
          ],
          updated_at: AT,
        },
      },
    ];
    const { rerender } = render(
      <ChatStream items={nextPlanItems} status="streaming" emptyState={null} />,
    );
    expect(screen.getByText('核对最终页码')).toBeInTheDocument();
    expect(screen.queryByText('生成摘要文档')).toBeNull();

    rerender(<ChatStream items={planItems} status="streaming" emptyState={null} />);
    expect(screen.getByText('正在读取第 4 份素材')).toBeInTheDocument();
    expect(screen.queryByText('核对最终页码')).toBeNull();
  });

  it('展开过程后完整计划收进紧凑单行列表，不显示步数或待开始', () => {
    render(<ChatStream items={planItems} status="streaming" emptyState={null} />);
    fireEvent.click(screen.getByTitle('展开执行过程'));

    const trace = screen.getByTestId('plan-trace-rows');
    expect(within(trace).getByText('读取四份素材')).toBeInTheDocument();
    expect(within(trace).getByText('统一标题层级')).toBeInTheDocument();
    expect(within(trace).getByText('生成摘要文档')).toBeInTheDocument();
    expect(screen.queryByText('第 4 步 / 共 4 步')).toBeNull();
    expect(screen.queryByText('待开始')).toBeNull();
    expect(screen.queryByText('按已发生动作整理')).toBeNull();
  });
});

describe('思考过程显示设置', () => {
  const trace: TimelineItem[] = [
    { kind: 'message', id: 'u1', message: message({ role: 'user', content: '把行距改成 1.5' }) },
    { kind: 'thinking', id: 'th1', thinking: thinking({ content: '先看看原稿现在的行距是多少' }) },
    {
      kind: 'thinking',
      id: 'tr1',
      thinking: thinking({
        kind: 'reasoning',
        content: '改行距只动段落属性，不能顺手改字号或页边距。',
      }),
    },
    {
      kind: 'plan',
      id: 'p1',
      plan: {
        run_id: 'r1',
        todos: [
          { id: '1', content: '看清原稿现在的样子', status: 'completed' },
          { id: '2', content: '定下要动的格式项', status: 'in_progress' },
          { id: '3', content: '改完逐处核对', status: 'pending' },
        ] as PlanSnapshot['todos'],
        updated_at: AT,
      },
    },
    {
      kind: 'tool',
      id: 'to1',
      tool: {
        id: 'to1',
        run_id: 'r1',
        tool: 'code.run_python',
        ok: true,
        risk: 'high',
        summary: '脚本执行完成，产出 1 个文件',
        duration_ms: 12,
        created_at: AT,
      },
    },
    { kind: 'message', id: 'm1', message: message({ content: '行距已经统一成 1.5 了' }) },
  ];

  afterEach(() => {
    act(() => setThinkingView('full'));
  });

  it('默认完全显示：决策行摊在对话里，工具明细随「已完成」展开', () => {
    render(<ChatStream items={trace} status="done" emptyState={null} />);
    // 一句话的决策行不值得再点开一层
    expect(screen.getByText('先看看原稿现在的行距是多少')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /已完成/ }));
    // 明细这一层默认折叠，点它才铺出工具行。
    expect(screen.queryByText('脚本执行完成，产出 1 个文件')).toBeNull();
    fireEvent.click(screen.getByText('执行明细'));
    expect(screen.getByText('脚本执行完成，产出 1 个文件')).toBeInTheDocument();
  });

  it('只看主要步骤：计划主线与决策行都在，明细与深度思考收成入口', () => {
    setThinkingView('brief');
    render(<ChatStream items={trace} status="done" emptyState={null} />);
    // brief 档不删内容：计划、明细、深度思考三个入口都在，只是默认收起
    fireEvent.click(screen.getByRole('button', { name: /已完成/ }));
    // 决策行就是「主要步骤」本身，这一档不该把它一起藏掉
    expect(screen.getByText('先看看原稿现在的行距是多少')).toBeInTheDocument();
    // 明细收着，但入口常驻，跑完也丢不了
    expect(screen.getByText('执行明细')).toBeInTheDocument();
    expect(screen.queryByText('脚本执行完成，产出 1 个文件')).toBeNull();
    // 计划行属于明细的一部分，跟着明细一起收着，点开才铺出来
    fireEvent.click(screen.getByText('执行明细'));
    expect(screen.getByText(/定下要动的格式项/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /展开深度思考/ })).toBeInTheDocument();
  });

  it('不显示：过程整块收走，只剩回复正文', () => {
    setThinkingView('off');
    render(<ChatStream items={trace} status="done" emptyState={null} />);
    expect(screen.getByText('行距已经统一成 1.5 了')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /深度思考/ })).toBeNull();
    expect(screen.queryByText(/定下要动的格式项/)).toBeNull();
    expect(screen.queryByText('先看看原稿现在的行距是多少')).toBeNull();
  });

  it('设置一改就生效，不用刷新页面', () => {
    const { rerender } = render(<ChatStream items={trace} status="done" emptyState={null} />);
    expect(screen.getByRole('button', { name: /已完成/ })).toBeInTheDocument();

    act(() => setThinkingView('off'));
    rerender(<ChatStream items={trace} status="done" emptyState={null} />);
    expect(screen.queryByRole('button', { name: /已完成/ })).toBeNull();
  });
});
