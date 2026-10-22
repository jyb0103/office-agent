import { useEffect, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import type { TimelineItem, WorkbenchStatus } from '../../state/workbench';
import { MessageBubble } from './MessageBubble';
import { PlanCard } from '../cards/PlanCard';
import { ToolCard } from '../cards/ToolCard';
import { SubagentCard } from '../cards/SubagentCard';
import { Button } from '../ui/primitives';
import { IconChevronDown } from '../ui/Icons';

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

  // 自动滚动：只有用户已经在底部附近时才跟随，避免打断向上翻阅
  useEffect(() => {
    const element = scrollRef.current;
    if (!element || !pinned) return;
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
        className="h-full overflow-y-auto overscroll-contain px-gutter pt-6 pb-4"
        data-testid="chat-stream"
      >
        <div className="mx-auto flex w-full max-w-[780px] flex-col gap-5">
          {items.length === 0 ? emptyState : null}
          {items.map((item) => {
            switch (item.kind) {
              case 'message':
                return <MessageBubble key={item.id} message={item.message} />;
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
