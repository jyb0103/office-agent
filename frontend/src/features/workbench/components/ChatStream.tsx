import { useEffect, useMemo, useRef, useState } from 'react';
import { IconChevronDown } from '../../../shared/ui/Icons';
import { Button } from '../../../shared/ui/primitives';
import { PlanCard } from '../../runs';
import { ToolCard } from '../../runs';
import { SubagentCard } from '../../runs';
import { ArtifactDelivery } from './ArtifactDelivery';
import { ExecutionTrace } from './ExecutionTrace';
import { InlineApproval } from './InlineApproval';
import { MessageBubble } from './MessageBubble';
import { ThinkingBlock } from './ThinkingBlock';
import type { ApprovalDecision } from '../../../shared/types/events';
import type { ArtifactItem } from '../../../shared/types/view';
import type { ApprovalItem, NoteItem, TimelineItem, WorkbenchStatus } from '../state/workbench';
import type { ReactNode } from 'react';

const PIN_THRESHOLD_PX = 140;

/**
 * 中间旁白（channel=process）：不带头像、不起气泡，只在执行过程里当一行说明。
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

/** 哪些时间线条目属于「中间过程」：计划、工具调用、子智能体、思考、旁白。 */
function isTraceItem(item: TimelineItem): boolean {
  return (
    item.kind === 'plan' ||
    item.kind === 'tool' ||
    item.kind === 'subagent' ||
    item.kind === 'thinking' ||
    item.kind === 'note'
  );
}

/** 一条时间线：连续的中间过程合并成一组，消息把组打断。 */
type StreamBlock = { key: string; items: TimelineItem[] };

function groupTimeline(items: TimelineItem[]): StreamBlock[] {
  const blocks: StreamBlock[] = [];
  for (const item of items) {
    const last = blocks[blocks.length - 1];
    const lastIsTrace =
      last !== undefined && last.items.length > 0 && last.items.every(isTraceItem);
    if (isTraceItem(item) && lastIsTrace) {
      last.items.push(item);
      continue;
    }
    blocks.push({ key: item.id, items: [item] });
  }
  return blocks;
}

function renderTraceItem(item: TimelineItem): ReactNode {
  switch (item.kind) {
    case 'plan':
      return <PlanCard key={item.id} plan={item.plan} />;
    case 'tool':
      return <ToolCard key={item.id} tool={item.tool} />;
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

export function ChatStream({
  items,
  status,
  artifacts = [],
  emptyState,
  approvals = [],
  onDecision = () => {},
  onAddArtifact,
}: {
  items: TimelineItem[];
  status: WorkbenchStatus;
  /** 本轮/本会话生成的文件：直接摆在对话末尾，能预览能下载 */
  artifacts?: ArtifactItem[];
  emptyState: ReactNode;
  /** 审批卡内联在对话流里（右栏不再放审批）。 */
  approvals?: ApprovalItem[];
  onDecision?: (approvalId: string, decision: ApprovalDecision) => void;
  /** 把交付区里的某份产物放回对话框（作为下一轮素材） */
  onAddArtifact?: (artifact: ArtifactItem) => Promise<boolean>;
}) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const [pinned, setPinned] = useState(true);

  // 自动滚动：只有用户已经在底部附近时才跟随，避免打断向上翻阅。
  // 空状态不滚动——首屏比可视区高时，滚到底会把顶部图标和标题推出屏幕。
  useEffect(() => {
    const element = scrollRef.current;
    if (!element || !pinned || items.length === 0) return;
    element.scrollTop = element.scrollHeight;
  }, [items, pinned]);

  const blocks = useMemo(() => groupTimeline(items), [items]);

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
        className="h-full overflow-y-auto overscroll-contain px-gutter pt-[clamp(0.75rem,2.4vh,1.5rem)] pb-[clamp(0.5rem,1.6vh,1rem)]"
        data-testid="chat-stream"
      >
        {/* 中间过程都收进「执行过程」一行，条目间距同步收紧，一屏能看到更多上下文 */}
        <div className="mx-auto flex min-h-full w-full max-w-[52rem] flex-col gap-3">
          {items.length === 0 ? emptyState : null}
          {blocks.map((block) => {
            // 两条以上中间过程才值得收成一组；单独一条本来就是一行流水
            if (block.items.length >= 2) {
              return (
                <ExecutionTrace key={block.key} items={block.items}>
                  {block.items.map(renderTraceItem)}
                </ExecutionTrace>
              );
            }
            const only = block.items[0];
            if (!only) return null;
            return only.kind === 'message' ? (
              <MessageBubble key={block.key} message={only.message} />
            ) : (
              renderTraceItem(only)
            );
          })}
          <InlineApproval approvals={approvals} onDecision={onDecision} />

          {/* 交付物跟在回复后面：跑完就能点开看、点一下下载，不用再跑去右栏找 */}
          <ArtifactDelivery artifacts={artifacts} onAddToChat={onAddArtifact} />

          {status === 'waiting_approval' ? (
            <div className="flex justify-center">
              <div className="inline-flex items-center gap-2 rounded-full border border-warn-line bg-warn-soft px-3 py-1.5 text-mini text-warn">
                <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-warn" />
                运行已暂停，确认上方审批后自动继续
              </div>
            </div>
          ) : null}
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
