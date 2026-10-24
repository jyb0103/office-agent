import { useEffect, useRef, useState } from 'react';
import { IconChevronDown } from '../../../shared/ui/Icons';
import { Button } from '../../../shared/ui/primitives';
import { PlanCard } from '../../runs';
import { ToolCard } from '../../runs';
import { SubagentCard } from '../../runs';
import { MessageBubble } from './MessageBubble';
import { ThinkingBlock } from './ThinkingBlock';
import type { TimelineItem, WorkbenchStatus } from '../state/workbench';
import type { ReactNode } from 'react';

const PIN_THRESHOLD_PX = 140;

export function ChatStream({
  items,
  status,
  emptyState,
}: {
  items: TimelineItem[];
  status: WorkbenchStatus;
  emptyState: ReactNode;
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
        <div className="mx-auto flex min-h-full w-full max-w-[48.75rem] flex-col gap-5">
          {items.length === 0 ? emptyState : null}
          {items.map((item) => {
            switch (item.kind) {
              case 'message':
                return <MessageBubble key={item.id} message={item.message} />;
              case 'thinking':
                return <ThinkingBlock key={item.id} thinking={item.thinking} />;
              case 'plan':
                return <PlanCard key={item.id} plan={item.plan} />;
              case 'tool':
                return <ToolCard key={item.id} tool={item.tool} />;
              case 'subagent':
                return <SubagentCard key={item.id} subagent={item.subagent} />;
              default:
                return null;
            }
          })}
          {status === 'waiting_approval' ? (
            <div className="flex justify-center">
              <div className="inline-flex items-center gap-2 rounded-full border border-warn-line bg-warn-soft px-3 py-1.5 text-mini text-warn">
                <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-warn" />
                运行已暂停，等待在右侧完成审批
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
