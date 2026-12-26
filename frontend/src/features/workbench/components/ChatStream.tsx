import { Fragment, useEffect, useMemo, useRef, useState } from 'react';
import { useThinkingView } from '../../../shared/lib/thinking-pref';
import { IconChevronDown, IconPlay } from '../../../shared/ui/Icons';
import { Button } from '../../../shared/ui/primitives';
import { PlanCard } from '../../runs';
import { ToolCard } from '../../runs';
import { SubagentCard } from '../../runs';
import { selectRetriedIds } from '../state/selectors';
import { buildMicroActions } from '../state/thinking';
import { ArtifactDelivery } from './ArtifactDelivery';
import { ExecutionTrace } from './ExecutionTrace';
import { MessageBubble } from './MessageBubble';
import { ThinkingBlock } from './ThinkingBlock';
import type { TracePhase } from './ExecutionTrace';
import type { TraceDetail } from './trace-types';
import type { ThinkingView } from '../../../shared/lib/thinking-pref';
import type { ArtifactItem, ToolCallItem } from '../../../shared/types/view';
import type { NoteItem, TimelineItem, WorkbenchStatus } from '../state/workbench';
import type { ReactNode } from 'react';

const PIN_THRESHOLD_PX = 140;

/**
 * 这次检索落到哪个站：取结果里出现最多的主机名，并列时取靠前的那条。
 *
 * 不用「首条结果」是因为首条常常是一个跳转页或全站首页；众数更接近
 * 「这次到底在这家站里查东西」。取不到就返回 undefined，那一行退回普通样式。
 */
function dominantSite(tool: ToolCallItem): string | undefined {
  const raw = tool.output?.results;
  if (!Array.isArray(raw)) return undefined;
  const counts = new Map<string, number>();
  for (const item of raw) {
    const url = (item as { url?: unknown })?.url;
    if (typeof url !== 'string' || !url.trim()) continue;
    try {
      const host = new URL(url).hostname.toLowerCase();
      if (host) counts.set(host, (counts.get(host) ?? 0) + 1);
    } catch {
      // 不是合法 URL 的结果当噪声跳过，别为了凑站点名去猜。
    }
  }
  let best: string | undefined;
  let top = 0;
  for (const [host, count] of counts) {
    if (count > top) {
      best = host;
      top = count;
    }
  }
  return best;
}

function outputNumber(tool: ToolCallItem, field: string): number | undefined {
  const value = tool.output?.[field];
  const parsed = typeof value === 'number' ? value : Number(value);
  return Number.isFinite(parsed) ? parsed : undefined;
}

/**
 * 中间旁白（channel=process）：不带头像、不起气泡，只在思考过程里当一行说明。
 *
 * 以前每次「读素材 / 过结构 / 换模板」都发一条 assistant 消息，每条都带一遍
 * 「Office Agent + 时间」抬头，一次运行下来对话区几乎被抬头占满。
 */
function TraceNote({ note }: { note: NoteItem }) {
  return (
    <div className="flex gap-2 px-2.5 text-caption leading-relaxed text-muted">
      <span className="mt-[0.55rem] h-1 w-1 shrink-0 rounded-full bg-faint" />
      <p className="min-w-0 whitespace-pre-wrap break-words">
        {note.content}
        {note.streaming ? <span className="caret" aria-hidden /> : null}
      </p>
    </div>
  );
}

/**
 * 哪些时间线条目属于「中间过程」：计划、工具调用、子智能体、旁白。
 *
 * 决策行（thinking）不在里面：它现在只有一句话、一次运行最多出现两三次，
 * 收进折叠条就白说了——那正是用户最该看见的一行。
 */
function isTraceItem(item: TimelineItem): boolean {
  return (
    item.kind === 'plan' ||
    item.kind === 'tool' ||
    item.kind === 'subagent' ||
    item.kind === 'note' ||
    // 推理流原文只进「深度思考」：它是分析过程，不是对话正文。
    (item.kind === 'thinking' && item.thinking.kind === 'reasoning')
  );
}

/**
 * 一轮对话：用户说过一句话之后、下一句之前的所有东西。
 *
 * 为什么要按轮切：中间过程（计划、工具、思考）以前按到达顺序插在对话里，
 * 于是「执行过程」那一坨永远压在 Office Agent 头像上方——看起来像上一轮的尾巴，
 * 正文被它顶下去。切轮之后，一轮里的过程统一收到该轮正文前面、产物上面，
 * 阅读顺序变成「你说了什么 → 它怎么想的 → 它答了什么 → 给了什么文件」。
 */
type Turn = { key: string; items: TimelineItem[] };

function splitTurns(items: TimelineItem[]): Turn[] {
  const turns: Turn[] = [];
  let current: Turn | null = null;
  for (const item of items) {
    const startsTurn = item.kind === 'message' && item.message.role === 'user';
    if (!current || startsTurn) {
      current = { key: item.id, items: [] };
      turns.push(current);
    }
    current.items.push(item);
  }
  return turns;
}

function renderTraceItem(item: TimelineItem, superseded?: Set<string>): ReactNode {
  switch (item.kind) {
    case 'plan':
      return <PlanCard key={item.id} plan={item.plan} />;
    case 'tool':
      return <ToolCard key={item.id} tool={item.tool} retried={superseded?.has(item.id)} />;
    case 'subagent':
      return <SubagentCard key={item.id} subagent={item.subagent} />;
    case 'thinking':
      return <ThinkingBlock key={item.id} thinking={item.thinking} />;
    case 'note':
      return <TraceNote key={item.id} note={item.note} />;
    default:
      return null;
  }
}

/**
 * 按设置裁剪「过程」的可见度。
 * - full：原样全给；
 * - brief：内容一条不少，只是默认收起，要看得自己点开；
 * - off：一条都不留，对话里只剩回复与产物。
 *
 * brief 以前是把工具与推理整块剥掉，于是跑完只剩「思路」，用户以为执行明细和
 * 深度思考丢了。可见度该由每层自己的折叠控制，不该让数据消失。
 */
function filterTraces(traces: TimelineItem[], view: ThinkingView): TimelineItem[] {
  if (view === 'off') return [];
  return traces;
}

export function ChatStream({
  items,
  status,
  artifacts = [],
  runError = null,
  emptyState,
  onAddArtifact,
  onContinue,
  threadTitle,
}: {
  items: TimelineItem[];
  status: WorkbenchStatus;
  /** 本轮/本会话生成的文件：直接摆在对话末尾，能预览能下载 */
  artifacts?: ArtifactItem[];
  /** 这一轮中断的原因：过程区要把它写出来，不能只留一个「已中断」。 */
  runError?: { message: string; retryable?: boolean } | null;
  /** 当前正在跑的 run id（保留给调用方，产物栏现在按「是否在跑」整块隐藏） */
  currentRunId?: string | null;
  emptyState: ReactNode;
  /** 把交付区里的某份产物放回对话框（作为下一轮素材） */
  onAddArtifact?: (artifact: ArtifactItem) => Promise<boolean>;
  /**
   * 继续被中断的最后一轮任务：入参是这一轮用户原本说的话，
   * 让调用方不用依赖内存里的 lastUserMessage（刷新 / 切会话后也能继续）。
   */
  onContinue?: (taskMessage: string) => void;
  /** 当前会话标题：当后端计划事件没带 task_title 时，给进度卡当退路 */
  threadTitle?: string;
}) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const [pinned, setPinned] = useState(true);
  // 「思考过程显示多少」是本地偏好：设置里一改，这里立刻跟着变
  const thinkingView = useThinkingView();

  // 自动滚动：只有用户已经在底部附近时才跟随，避免打断向上翻阅。
  // 正文输出中跟着「正在输出的那条气泡」的末尾走，而不是容器底部——
  // 过程行和产物都排在正文后面，贴底会让刚打出来的字跑到屏幕外。
  useEffect(() => {
    const element = scrollRef.current;
    if (!element || !pinned || items.length === 0) return;
    const max = element.scrollHeight - element.clientHeight;
    const streaming = element.querySelector<HTMLElement>('[data-streaming="true"]');
    if (streaming) {
      const bottom =
        streaming.getBoundingClientRect().bottom -
        element.getBoundingClientRect().top +
        element.scrollTop;
      element.scrollTop = Math.max(0, Math.min(max, bottom - element.clientHeight + 24));
      return;
    }
    element.scrollTop = max;
    // artifacts.length 也算一次「内容变化」：产物是跑完才插入的，那一刻 items 早已不动，
    // 不跟着滚就会整块落在视口外——用户只看到对话停住，还以为没生成。
  }, [items, pinned, artifacts.length]);

  const turns = useMemo(() => splitTurns(items), [items]);
  const activeTurnKey =
    status === 'streaming' || status === 'waiting_approval'
      ? turns[turns.length - 1]?.key
      : undefined;

  /**
   * 执行过程中整块不出现产物栏，跑完再一次性露出。
   *
   * 以前只压「本轮 run_id」的产物，屏幕上仍挂着上一轮的旧文件（实测：执行中 10 秒时
   * 还摆着 12.39MB 的旧 mp4），用户看到的是「已经交付了」，实际还在跑。
   * 2026-12-18 用户明确要求：执行过程中产物这一栏不要出现，任务结束后再出现。
   */
  const deliveryArtifacts = useMemo(() => {
    const running = status === 'streaming' || status === 'waiting_approval';
    if (running) return [];
    return artifacts;
  }, [artifacts, status]);

  const onScroll = () => {
    const element = scrollRef.current;
    if (!element) return;
    const distance = element.scrollHeight - element.scrollTop - element.clientHeight;
    setPinned(distance < PIN_THRESHOLD_PX);
  };

  const scrollToBottom = () => {
    const element = scrollRef.current;
    if (!element) return;
    element.scrollTo({ top: element.scrollHeight, behavior: 'smooth' });
    setPinned(true);
  };

  return (
    <div className="relative min-h-0 flex-1">
      <div
        ref={scrollRef}
        onScroll={onScroll}
        // 底部留白比顶部大一档：思考过程 / 过程卡离下方输入框要有呼吸感
        // （2026-12-18 用户反馈思考过程离对话框太近，整体往上提一点）。
        className="scroll-hidden h-full overflow-y-auto overscroll-contain px-gutter pt-[clamp(0.75rem,2.4vh,1.5rem)] pb-[clamp(1.25rem,3.8vh,2.5rem)]"
        data-testid="chat-stream"
      >
        {/* 一轮一个块：正文在上、思考过程在下，条目间距同步收紧，一屏能看到更多上下文 */}
        <div className="mx-auto flex min-h-full w-full max-w-[52rem] flex-col gap-3">
          {items.length === 0 ? emptyState : null}
          {turns.map((turn) => {
            const live = turn.key === activeTurnKey;
            // 这一轮到底跑完没有：用户说过话、却没有 assistant 回复，就是没跑完
            // （被中断 / 被取消 / 历史里只留下用户那句话）。以前这种轮次照样显示
            // 「已完成」并收成一坨，用户看到的就是「思维链不执行了、过程全没了」。
            // 必须先有用户消息：纯过程条目（没有用户那句话）不是一轮，别误判。
            const hasUser = turn.items.some(
              (item) => item.kind === 'message' && item.message.role === 'user',
            );
            const hasReply = turn.items.some(
              (item) => item.kind === 'message' && item.message.role === 'assistant',
            );
            const isLastTurn = turn.key === turns[turns.length - 1]?.key;
            const failedTurn =
              !live && hasUser && (!hasReply || (status === 'error' && isLastTurn));
            const traces = filterTraces(turn.items.filter(isTraceItem), thinkingView);
            // 运行中：这一路单独摆在主对话里。跑完就从主对话退场；推理原文
            // 本来就在「深度思考」里，不必再把这几句进度复制成一份归档。
            const micros =
              thinkingView === 'off'
                ? []
                : turn.items.filter(
                    (item): item is Extract<TimelineItem, { kind: 'thinking' }> =>
                      item.kind === 'thinking' && item.thinking.kind === 'micro',
                  );
            const microActions = buildMicroActions(turn.items);
            const superseded = selectRetriedIds(traces);
            const details: TraceDetail[] = traces
              .filter((item) => item.kind !== 'thinking')
              // 主对话面向用户展示「做了什么」而不是「哪里失败了」。
              // 未被重试覆盖的失败工具、失败子智能体不进详情层；真实错误仍留在
              // 运行日志与审计里，界面只保留成功/跳过/已重试的步骤。
              .filter((item) => {
                if (item.kind === 'tool') {
                  // 失败后又被同类成功覆盖的步骤不再进详情层：它们只会变成
                  // 一串「已重试」，用户既不关心，也看不清最后到底做了什么。
                  if (!(item.tool.ok || item.tool.skipped === true)) return false;
                  // 没配 MCP 时模型偶尔会顺手查一次服务器清单，结果是「未配置」。
                  // 这一行对用户零信息，历史回放里也一起收掉；后端已不再把
                  // mcp.* 摆给它，这里只是兜住旧会话（旧数据只有摘要可判）。
                  if (item.tool.tool === 'mcp.servers') {
                    const enabled = item.tool.output?.enabled === true;
                    if (!enabled || /未配置/.test(item.tool.summary || '')) return false;
                  }
                  return true;
                }
                if (item.kind === 'subagent') return item.subagent.status !== 'failed';
                return true;
              })
              .map((item) => {
                // 站点归并只对「检索资料」成立：读网页、写文档没有站点这一说，
                // 给它们套站点图标反而会让人误以为那是网页来源。
                const search = item.kind === 'tool' && item.tool.tool === 'web.search';
                return {
                  key: item.id,
                  kind: item.kind,
                  toolName: item.kind === 'tool' ? item.tool.tool : undefined,
                  // 检索行要按站点归并、挂站点图标：只有拿到“这次落在哪个站”
                  // 才知道两条检索该不该并成一行。
                  site: search ? dominantSite(item.tool as ToolCallItem) : undefined,
                  engine:
                    search && typeof (item.tool as ToolCallItem).output?.engine === 'string'
                      ? ((item.tool as ToolCallItem).output?.engine as string)
                      : undefined,
                  hits: search ? outputNumber(item.tool as ToolCallItem, 'total') : undefined,
                  authoritative: search
                    ? outputNumber(item.tool as ToolCallItem, 'authoritative_count')
                    : undefined,
                  durationMs: item.kind === 'tool' ? item.tool.duration_ms : undefined,
                  node: renderTraceItem(item, superseded),
                };
              });
            const phase: TracePhase = live
              ? status === 'waiting_approval'
                ? 'waiting'
                : 'running'
              : failedTurn
                ? 'failed'
                : 'done';
            const chatItems = turn.items
              .filter((item) => !isTraceItem(item))
              .filter(
                (item) => !(item.kind === 'thinking' && item.thinking.kind === 'micro'),
              )
              // 已经有「思路」这一路时，老的决策行不再单独占一行：
              // 它会和提炼出来的句子讲同一件事，两条并排只会显得啰嗦。
              .filter(
                (item) =>
                  !(
                    micros.length > 0 &&
                    item.kind === 'thinking' &&
                    item.thinking.kind === 'decision'
                  ),
              )
              // 「不显示过程」时连决策行一起收走；其余档位都留着——
              // 它已经不是流水账，而是这一轮唯一一句「我在想什么」。
              .filter((item) => thinkingView !== 'off' || item.kind !== 'thinking');
            // 一轮里只有第一条回复署名：后面几条是接着说的，每条都挂一次
            // 「Office Agent 14:16」会把一段回答切成四段公告。
            const firstAssistantId = chatItems.find(
              (item) => item.kind === 'message' && item.message.role === 'assistant',
            )?.id;
            // 思考过程要落在「用户这句话之后、第一条回复之前」：
            // 整段放最前面会跑到用户气泡上面去，看起来像上一轮的残留。
            const replyStart = chatItems.findIndex(
              (item) => item.kind === 'message' && item.message.role === 'assistant',
            );
            // 还没有回复时（刚发出去、正在跑），用户这句话就算「前情」：
            // 思考过程要落在它下面，不能跑到用户气泡上面去。
            const lead = replyStart < 0 ? chatItems : chatItems.slice(0, replyStart);
            const replies = replyStart < 0 ? [] : chatItems.slice(replyStart);
            const bubble = (item: TimelineItem) =>
              item.kind === 'message' ? (
                <MessageBubble
                  key={item.id}
                  message={item.message}
                  showHeader={item.id === firstAssistantId}
                />
              ) : item.kind === 'thinking' ? (
                <ThinkingBlock key={item.id} thinking={item.thinking} />
              ) : null;
            // 这一轮用户原本的想法：点「继续工作」时带给控制器，不用用户再敲一遍
            const taskText =
              turn.items.find(
                (item): item is Extract<TimelineItem, { kind: 'message' }> =>
                  item.kind === 'message' && item.message.role === 'user',
              )?.message.content ?? '';
            // 只有最近一轮中断才给「继续工作」：更早的失败轮次后面已经有新任务了，
            // 在它下面再挂一个继续按钮会让人不知道到底续哪一桩。
            // 明确标了不可重试的错误（例如模型没配好）不摆这个按钮，点了也是白点。
            const showContinue =
              failedTurn &&
              isLastTurn &&
              Boolean(onContinue) &&
              taskText.trim().length > 0 &&
              !(status === 'error' && runError?.retryable === false);
            return (
              <Fragment key={turn.key}>
                {lead.map(bubble)}
                {/* 运行中：一行计时 + 主对话「思路」+ 展开的深度思考；
                    完成后同一处收成「已完成 + 总时长」，点开才出现
                    「继续处理任务过程 / 深度思考」两层。 */}
                {/* 运行中先挂上这一行：用户一发出去就开始数秒。等第一个工具或
                    第一条思路到达才挂载的话，计时会从半路「蹦」出一个大数字，
                    看起来像系统在后台偷偷跑了很久。 */}
                {traces.length > 0 || micros.length > 0 || live || failedTurn ? (
                  <ExecutionTrace
                    items={traces}
                    timeItems={turn.items}
                    details={details}
                    micros={micros}
                    microActions={microActions}
                    phase={phase}
                    taskTitle={threadTitle}
                    errorText={
                      failedTurn
                        ? (status === 'error' && isLastTurn ? runError?.message : '') ||
                          '这一轮没有跑完'
                        : undefined
                    }
                  />
                ) : null}
                {replies.map(bubble)}
                {showContinue ? (
                  <div className="flex flex-wrap items-center gap-2.5 px-2.5 pt-0.5">
                    {/* R131：从前的高饱和主按钮太抢眼；改成与正文工具行一致的
                        轻描边次级按钮，保留播放图标作为动作提示，不再抢占回答的视觉重心。 */}
                    <Button
                      variant="secondary"
                      size="sm"
                      leading={<IconPlay size={12} />}
                      onClick={() => onContinue?.(taskText)}
                    >
                      继续工作
                    </Button>
                    <span className="text-caption text-muted">
                      从中断的地方接着做，不用重新输入想法
                    </span>
                  </div>
                ) : null}
              </Fragment>
            );
          })}
          {/* 交付物跟在回复后面：跑完就能点开看、点一下下载，不用再跑去右栏找。
              key 跟着最新一份产物走：新产物落桌时整块重新挂载，deliver-in 才会重播一次
              （只改内容不换 key 的话，CSS 动画只在首次挂载时跑，后面几轮又变成硬插入）。 */}
          <ArtifactDelivery
            key={deliveryArtifacts[deliveryArtifacts.length - 1]?.artifact_id ?? 'empty'}
            artifacts={deliveryArtifacts}
            onAddToChat={onAddArtifact}
          />
        </div>
      </div>

      {!pinned && items.length > 0 ? (
        <div className="pointer-events-none absolute inset-x-0 bottom-3 flex justify-center">
          <Button
            variant="secondary"
            size="sm"
            onClick={scrollToBottom}
            leading={<IconChevronDown size={14} />}
            className="pointer-events-auto shadow-pop"
          >
            回到底部
          </Button>
        </div>
      ) : null}
    </div>
  );
}
