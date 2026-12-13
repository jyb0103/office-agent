/**
 * 主对话里的「思路」：只放运行中给用户读的中文进度，不摊底层推理原文。
 *
 * 跑完就从主对话退场；推理原文仍留在「深度思考」里。这里不再承担归档职责，
 * 所以只有 live 一种形态：左侧一道很淡的品牌蓝竖线、动作短名、右下角时间。
 */
import { useState } from 'react';
import { IconChevronDown, IconSparkle } from '../../../shared/ui/Icons';
import type { TimelineItem } from '../state/types';

type MicroItem = Extract<TimelineItem, { kind: 'thinking' }>;

export interface MicroThinkingProps {
  items: MicroItem[];
  /** 没有结束时间时，说明这一轮还在跑。 */
  active: boolean;
  /** 兼容老调用方：动作短名已经不再渲染（执行明细里有），传了也不用。 */
  actions?: Record<string, string[]>;
  /** 嵌在「继续处理任务过程」里时不再额外加左右内边距。 */
  flush?: boolean;
}

export function MicroThinking({ items, active, flush = false }: MicroThinkingProps) {
  const [expanded, setExpanded] = useState(false);
  if (items.length === 0) return null;

  // 只露最近 2 条：思路是过程旁白，完整步骤、耗时、结果摘要都在下面的
  // 「执行明细」里，这里堆满只会把正文挤下去。要看全部再手动展开。
  const overflowing = items.length > 2;
  const shown = expanded ? items : items.slice(-2);

  return (
    <section
      aria-label="思路"
      className={`w-full max-w-[44rem] ${flush ? '' : 'px-2.5'}`}
    >
      <div className="py-0.5">
        <div className="mb-1 flex items-center gap-1.5">
          <IconSparkle size={12} className="shrink-0 text-[#7f8dff]" />
          <span className="text-[12.4px] font-semibold tracking-[0.1px] text-ink-soft">思路</span>
          {active ? (
            <span className="text-[11px] font-normal text-faint" aria-hidden>
              正在想
            </span>
          ) : null}
          {overflowing ? (
            <button
              type="button"
              onClick={() => setExpanded((value) => !value)}
              aria-expanded={expanded}
              className="ml-auto inline-flex shrink-0 items-center gap-1 rounded-[6px] px-1 text-[11px] text-faint transition-colors hover:text-ink-soft"
            >
              <span>{expanded ? '收起' : `展开全部 ${items.length} 条`}</span>
              <IconChevronDown
                size={10}
                className={`shrink-0 transition-transform ${expanded ? '' : '-rotate-90'}`}
              />
            </button>
          ) : null}
        </div>

        <ol className="flex flex-col gap-1.5" data-testid="micro-thought-list">
          {shown.map((item) => (
            <li
              key={item.id}
              className="flex gap-2 text-[12.9px] leading-[1.66] text-ink"
            >
              <span
                aria-hidden
                className="mt-[0.6rem] h-1 w-1 shrink-0 rounded-full bg-[#5f6d86]"
              />
              <div className="min-w-0 flex-1">
                {/* 单条也不铺满：一行旁白读得完，长句截到两行，剩下的展开时才给全。 */}
                <p className={expanded ? '' : 'line-clamp-2'} title={expanded ? undefined : item.thinking.content}>
                  {item.thinking.content}
                </p>
                {/* 这里原来还把每一步调了哪些工具、带图标列一遍（列出素材 / 查看知识库 / …）。
                    同一件事下面「执行明细」已经连耗时、结果摘要一起给了，
                    在思路上再重复一遍既占高度又让人以为跑了两轮，去掉。 */}
              </div>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}
