/**
 * 主对话里的「思路」：只放运行中给用户读的中文进度，不摊底层推理原文。
 *
 * 跑完就从主对话退场；推理原文仍留在「深度思考」里。这里不再承担归档职责。
 *
 * 显示边界（两种状态各一套，别混着用）：
 * - 运行中：只留最近两条，新的一条进来顶掉最旧的一条——用户看的是「现在在想
 *   什么」，不是从头读起；最新那条带一次淡入，替换关系看得出来。
 * - 跑完：从第一条开始读，默认两条；再多就用一行「⋯ 还有 N 条」收口，
 *   点它展开、展开后再点「收起」还原。这里不用虚化：糊成一片像渲染出错，
 *   不如一个省略号干脆。
 *
 * 展开入口只留一个。标题右边原来还有一行「展开全部 N 条」，和下面的
 * 「⋯ 还有 N 条」做的是同一件事——两处都能展开，用户还得猜它们是不是
 * 展开成不同东西。现在标题只当标题，收口全交给省略号。
 */
import { useState } from 'react';
import { IconSparkle } from '../../../shared/ui/Icons';
import type { TimelineItem } from '../state/types';

type MicroItem = Extract<TimelineItem, { kind: 'thinking' }>;

/** 默认最多摊 2 条，其余收进「⋯ 还有 N 条」。 */
const VISIBLE_LIMIT = 2;

export interface MicroThinkingProps {
  items: MicroItem[];
  /** 没有结束时间时，说明这一轮还在跑。 */
  active: boolean;
  /** 每条思路下挂的动作短名，键是思路的 item id。 */
  actions?: Record<string, string[]>;
  /** 嵌在「继续处理任务过程」里时不再额外加左右内边距。 */
  flush?: boolean;
}

export function MicroThinking({
  items,
  active,
  actions = {},
  flush = false,
}: MicroThinkingProps) {
  const [expanded, setExpanded] = useState(false);
  if (items.length === 0) return null;

  const overflowing = items.length > VISIBLE_LIMIT;
  // 运行中看最新、跑完从头看：同一份数据，两种读法。
  const shown = expanded
    ? items
    : active
      ? items.slice(-VISIBLE_LIMIT)
      : items.slice(0, VISIBLE_LIMIT);
  const hidden = items.length - VISIBLE_LIMIT;

  const toggle = () => setExpanded((value) => !value);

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
        </div>

        <ol className="flex flex-col gap-1.5" data-testid="micro-thought-list">
          {shown.map((item, index) => (
            <MicroRow
              key={item.id}
              item={item}
              actions={actions[item.id]}
              clamp={!expanded}
              index={index}
            />
          ))}
        </ol>

        {overflowing && !expanded ? (
          <button
            type="button"
            onClick={toggle}
            data-testid="micro-thought-more"
            aria-label={`还有 ${hidden} 条思路，展开查看`}
            className="mt-1 flex w-full cursor-pointer items-center gap-1.5 rounded-[6px] pl-3 text-left text-[11.6px] leading-[1.6] text-faint transition-colors hover:text-ink-soft"
          >
            {/* 一个省略号，比一层模糊干净：它只说「后面还有」，不假装那是一行字。 */}
            <span aria-hidden className="tracking-[0.18em]">
              ⋯
            </span>
            <span>还有 {hidden} 条</span>
          </button>
        ) : null}

        {overflowing && expanded ? (
          <button
            type="button"
            onClick={toggle}
            data-testid="micro-thought-collapse"
            className="mt-1 flex w-full cursor-pointer items-center gap-1.5 rounded-[6px] pl-3 text-left text-[11.6px] leading-[1.6] text-ink-soft transition-colors hover:text-ink"
          >
            收起
          </button>
        ) : null}
      </div>
    </section>
  );
}

/** 一条思路：圆点 + 判断句 + 下面那行「↳ 动作」。 */
function MicroRow({
  item,
  actions,
  clamp,
  index,
}: {
  item: MicroItem;
  actions?: string[];
  clamp: boolean;
  index: number;
}) {
  return (
    <li
      // 两条思路同时到时错开 170ms 淡入：以前只有最新那条带动画，另一条是硬插入，
      // 两条看起来是同一帧「啪」出来的（2026-12-18 用户反馈）。
      className="trace-row-in flex gap-2 text-[12.9px] leading-[1.66] text-ink"
      style={{ animationDelay: `${Math.min(index, 8) * 170}ms` }}
    >
      <MicroRowBody item={item} actions={actions} clamp={clamp} />
    </li>
  );
}

function MicroRowBody({
  item,
  actions,
  clamp = true,
}: {
  item: MicroItem;
  actions?: string[];
  clamp?: boolean;
}) {
  const line = (actions ?? []).join('，');
  // 从整段推理里切出来的句子常带一个收尾的分号/逗号，读起来像话说一半。
  // 只去尾部这一个标点，不改句子本身。
  const text = item.thinking.content.replace(/[；;，,、]\s*$/, '');
  return (
    <>
      <span aria-hidden className="mt-[0.6rem] h-1 w-1 shrink-0 rounded-full bg-[#5f6d86]" />
      <div className="min-w-0 flex-1">
        <p className={clamp ? 'line-clamp-2' : ''} title={clamp ? text : undefined}>
          {text}
        </p>
        {line ? (
          // 这一行是「这句话之后真的做了什么」：动作名走同一套短标签，
          // 和过程区蓝框里的当前动作对得上，不是新编的文案。
          <p className="mt-0.5 text-[11.4px] leading-[1.5] text-faint">
            <span aria-hidden className="mr-1 text-[10px]">
              ↳
            </span>
            {line}
          </p>
        ) : null}
      </div>
    </>
  );
}