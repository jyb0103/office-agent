import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { formatDuration, toolLabel } from '../../../shared/lib/format';
import { IconCheck, IconChevronDown, IconSparkle } from '../../../shared/ui/Icons';
import { hasToolActionLabel, toolActionLabel } from '../state/thinking';
import { DeepThought } from './DeepThought';
import { MicroThinking } from './MicroThinking';
import { PlanTraceRows } from './PlanTraceRows';
import { SiteMark } from './SiteMark';
import { collectWebEvidence, WebEvidence } from './WebEvidence';
import type { PlanSnapshot } from '../../../shared/types/view';
import type { TimelineItem } from '../state/workbench';
import type { PointerEvent as ReactPointerEvent, ReactNode } from 'react';

type ThinkingLine = Extract<TimelineItem, { kind: 'thinking' }>;

export interface TraceDetail {
  key: string;
  /** 保持原始 kind，子入口的说明文字才能写「工具调用 / 计划」而不是笼统一句。 */
  kind: TimelineItem['kind'];
  /** 工具名：完成态按工具类型收敛重复行，避免 10 条检索把页面拉长。 */
  toolName?: string;
  /**
   * 这次检索真正落到的站点（完整主机名）。
   * 有它才能把「同一个站被搜了两次」并成一行，也才能挂上站点图标；
   * 运行中的工具还没有结果，这里为空，此时退回按工具名收敛。
   */
  site?: string;
  /** 实际出结果的引擎：360 / bing。 */
  engine?: string;
  /** 本次结果条数、其中官方/专业条数。 */
  hits?: number;
  authoritative?: number;
  /** 本次耗时；合并行要把同站点的多次累加。 */
  durationMs?: number;
  node: ReactNode;
}

/** 明细层渲染用的一行：可能代表一次调用，也可能代表同站点的多次调用。 */
interface TraceRow {
  key: string;
  detail: TraceDetail;
  /** 归并了几次调用；单次为 1。 */
  merged: number;
  hits: number;
  authoritative: number;
  durationMs: number;
  engines: string[];
}

export type TracePhase = 'running' | 'waiting' | 'done' | 'failed';

/** 引擎名只在内部是 bing，界面上得说人话。 */
const ENGINE_LABELS: Record<string, string> = {
  '360': '360',
  bing: '必应',
  bing_cn: '必应',
  google: '谷歌',
  baidu: '百度',
};

function engineLabel(engine: string): string {
  return ENGINE_LABELS[engine] ?? engine;
}

/**
 * 检索行：一个站点一行。
 *
 * 左端是站点图标（真 favicon，抓不到回退字母），中间是完整主机名——不写「360」，
 * 因为引擎名对用户没有信息量，「这次到底落了哪个站」才有。引擎收成右侧小标签，
 * 同一站点被两家引擎搜过就并排显示。
 */
function SiteTraceRow({ row }: { row: TraceRow }) {
  const { detail } = row;
  const site = detail.site || '';
  const stats = [
    row.merged > 1 ? `${row.merged} 次` : '',
    row.hits > 0 ? `${row.hits} 条` : '',
    row.authoritative > 0 ? `官方 ${row.authoritative}` : '',
  ]
    .filter(Boolean)
    .join(' · ');
  return (
    <div className="flex w-full items-center gap-2 rounded-control bg-transparent px-1 py-1 text-mini">
      <SiteMark host={site} size={15} />
      <span className="shrink-0 text-mini font-medium text-ink">
        {toolLabel(detail.toolName || 'web.search')}
      </span>
      <span
        className="min-w-0 flex-1 truncate font-mono text-[11px] text-ink-soft"
        title={site}
      >
        {site}
      </span>
      {stats ? <span className="shrink-0 text-[11px] text-faint">{stats}</span> : null}
      {row.engines.length > 0 ? (
        <span className="shrink-0 rounded-[4px] bg-surface-soft px-1 py-[1px] font-mono text-[10px] leading-none text-faint">
          {row.engines.map(engineLabel).join(' / ')}
        </span>
      ) : null}
      <IconCheck size={12} className="shrink-0 text-ok" />
      <span className="shrink-0 text-caption tabular-nums text-faint">
        {formatDuration(row.durationMs)}
      </span>
      <IconChevronDown size={11} className="shrink-0 -rotate-90 text-faint" />
    </div>
  );
}

function parseTime(value: string | null | undefined): number | undefined {
  if (!value) return undefined;
  const parsed = new Date(value).getTime();
  return Number.isNaN(parsed) ? undefined : parsed;
}

function startOf(item: TimelineItem): number | undefined {
  switch (item.kind) {
    case 'message':
      return parseTime(item.message.created_at);
    case 'thinking':
      return parseTime(item.thinking.started_at) ?? parseTime(item.thinking.created_at);
    case 'note':
      return parseTime(item.note.created_at);
    case 'plan':
      return parseTime(item.plan.updated_at);
    case 'tool':
      return parseTime(item.tool.created_at);
    case 'subagent':
      return parseTime(item.subagent.updated_at);
    default:
      return undefined;
  }
}

function endOf(item: TimelineItem): number | undefined {
  switch (item.kind) {
    case 'message':
      return parseTime(item.message.created_at);
    case 'thinking':
      return parseTime(item.thinking.ended_at) ?? parseTime(item.thinking.created_at);
    case 'note':
      return parseTime(item.note.created_at);
    case 'plan':
      return parseTime(item.plan.updated_at);
    case 'tool': {
      const started = parseTime(item.tool.created_at);
      return started == null ? undefined : started + Math.max(0, item.tool.duration_ms ?? 0);
    }
    case 'subagent':
      return parseTime(item.subagent.updated_at);
    default:
      return undefined;
  }
}

/** 从本轮时间线里还原起止：历史会话没有单独的 run.started_at，只能按条目推。 */
function runWindow(items: TimelineItem[], micros: ThinkingLine[]) {
  const stamps = [...items, ...micros];
  let started: number | undefined;
  let ended: number | undefined;
  for (const item of stamps) {
    const start = startOf(item);
    if (start != null && (started == null || start < started)) started = start;
    const end = endOf(item);
    if (end != null && (ended == null || end > ended)) ended = end;
  }
  return { started, ended };
}

function formatRunDuration(ms: number | undefined): string {
  if (ms == null) return '';
  const total = Math.max(0, Math.round(ms / 1000));
  if (total < 60) return `${total}s`;
  const minutes = Math.floor(total / 60);
  const seconds = total % 60;
  if (minutes < 60) return `${minutes}m ${String(seconds).padStart(2, '0')}s`;
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  return `${hours}h ${String(rest).padStart(2, '0')}m`;
}

function truncate(text: string, limit = 46): string {
  const clean = text.replace(/\s+/g, ' ').trim();
  return clean.length > limit ? `${clean.slice(0, limit)}…` : clean;
}

/** 当前计划正在做/下一步要做的那一条，用于计划更新后立刻替换当前动作行。 */
function planFocusText(items: TimelineItem[]): string {
  for (const item of [...items].reverse()) {
    if (item.kind !== 'plan') continue;
    const todos = item.plan.todos ?? [];
    const focus = todos.find((todo) => todo.status === 'in_progress')
      ?? todos.find((todo) => todo.status === 'pending');
    if (focus?.content.trim()) return focus.content.trim();
    break;
  }
  return '';
}

/** 运行中的一行动态说明：始终只取时间线上最后发生的一件事，新动作直接顶掉旧行。 */
function latestActivity(
  items: TimelineItem[],
  micros: ThinkingLine[],
  microActions: Record<string, string[]> = {},
  timeItems?: TimelineItem[],
): string {
  if (timeItems) {
    const last = [...timeItems]
      .reverse()
      .find(
        (item) =>
          item.kind === 'tool' ||
          item.kind === 'plan' ||
          (item.kind === 'thinking' && item.thinking.kind === 'micro'),
      );
    if (last?.kind === 'plan') {
      const focus = planFocusText([last]);
      if (focus) return truncate(focus, 36);
    }
    if (last?.kind === 'tool') {
      const label = toolActionLabel(last.tool.tool);
      // 未登记的工具名不要直接把 list_inputs 这类原始 id 摆给用户，
      // 退回工具自己给的摘要「共 1 个素材文件」。
      if (hasToolActionLabel(last.tool.tool)) return truncate(label, 36);
      if (last.tool.summary.trim()) return truncate(last.tool.summary);
      return label || '正在整理这一步';
    }
    if (last?.kind === 'thinking' && last.thinking.kind === 'micro') {
      for (const micro of [...micros].reverse()) {
        const actions = microActions[micro.id] ?? [];
        const action = actions[actions.length - 1];
        if (action) return truncate(action, 36);
      }
      if (last.thinking.content.trim()) return truncate(last.thinking.content);
    }
  }

  for (const micro of [...micros].reverse()) {
    const actions = microActions[micro.id] ?? [];
    // 有工具动作时，动作名才是当前真正执行到的函数（例如「读取网页」）；
    // 只写思路原文会让当前动作和展开后的明细对不上。
    const action = actions[actions.length - 1];
    if (action) return truncate(action, 36);
    if (micro.thinking.content.trim()) return truncate(micro.thinking.content);
  }
  const focus = planFocusText(timeItems ?? items);
  if (focus) return truncate(focus, 36);
  const note = [...items].reverse().find((item) => item.kind === 'note' && item.note.content.trim());
  if (note?.kind === 'note') return truncate(note.note.content);
  const tool = [...items]
    .reverse()
    .find((item) => item.kind === 'tool' && item.tool.summary.trim());
  if (tool?.kind === 'tool') return truncate(tool.tool.summary);
  return '正在整理这一步';
}


function DeepThoughtCard({
  reasoning,
  web,
  subtitle,
  active,
  open,
  onToggle,
}: {
  reasoning: string;
  web: ReturnType<typeof collectWebEvidence>;
  subtitle: string;
  active: boolean;
  open: boolean;
  onToggle: () => void;
}) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const contentRef = useRef<HTMLDivElement>(null);
  const railRef = useRef<HTMLDivElement>(null);
  const dragRef = useRef<{
    pointerId: number;
    startY: number;
    startTop: number;
    trackHeight: number;
    thumbHeight: number;
    maxScroll: number;
  } | null>(null);
  const [canScroll, setCanScroll] = useState(false);
  const [thumb, setThumb] = useState({ height: 0, top: 0 });

  const syncScroll = useCallback(() => {
    const element = scrollRef.current;
    if (!element) return;
    const overflow = element.scrollHeight - element.clientHeight > 2;
    setCanScroll(overflow);
    if (!overflow) {
      setThumb({ height: 0, top: 0 });
      return;
    }
    // 自绘滚动条：原生滚动条在 Chromium 的 overlay 模式下会整条隐藏，
    // 光靠 overflow-y-auto 用户不知道框里还有下文。轨道上下留 8px，
    // 滑块最低 32px，避免长推理时缩成一个看不清的小点。
    const trackHeight = element.clientHeight - 16;
    const height = Math.max(
      32,
      Math.round(trackHeight * (element.clientHeight / element.scrollHeight)),
    );
    const maxTop = Math.max(0, trackHeight - height);
    const maxScroll = Math.max(1, element.scrollHeight - element.clientHeight);
    const top = Math.round((element.scrollTop / maxScroll) * maxTop);
    setThumb({ height, top });
  }, []);

  useEffect(() => {
    if (!open) {
      setCanScroll(false);
      setThumb({ height: 0, top: 0 });
      return;
    }
    const element = scrollRef.current;
    const content = contentRef.current;
    if (!element) return;

    syncScroll();
    if (typeof ResizeObserver === 'undefined' || !content) return;
    const observer = new ResizeObserver(syncScroll);
    observer.observe(content);
    return () => observer.disconnect();
  }, [open, reasoning, syncScroll]);

  const startThumbDrag = (event: ReactPointerEvent<HTMLDivElement>) => {
    const element = scrollRef.current;
    const rail = railRef.current;
    if (!element || !rail || !canScroll) return;
    event.preventDefault();
    event.currentTarget.setPointerCapture(event.pointerId);
    dragRef.current = {
      pointerId: event.pointerId,
      startY: event.clientY,
      startTop: thumb.top,
      trackHeight: rail.clientHeight,
      thumbHeight: thumb.height,
      maxScroll: Math.max(1, element.scrollHeight - element.clientHeight),
    };
  };

  const moveThumbDrag = (event: ReactPointerEvent<HTMLDivElement>) => {
    const drag = dragRef.current;
    const element = scrollRef.current;
    if (!drag || !element || drag.pointerId !== event.pointerId) return;
    const maxTop = Math.max(1, drag.trackHeight - drag.thumbHeight);
    const nextTop = Math.min(maxTop, Math.max(0, drag.startTop + (event.clientY - drag.startY)));
    element.scrollTop = (nextTop / maxTop) * drag.maxScroll;
  };

  const endThumbDrag = () => {
    dragRef.current = null;
  };

  return (
    <div className="w-full">
      <button
        type="button"
        onClick={onToggle}
        aria-expanded={open}
        aria-label={open ? '收起深度思考' : '展开深度思考'}
        className="group flex min-h-[28px] w-full items-center gap-1.5 rounded-[7px] px-0.5 py-1 text-left transition-colors hover:bg-surface-hover/40 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-brand/35"
      >
        <IconSparkle size={12} className="shrink-0 text-[#8f9dff]" />
        <span className="shrink-0 text-[12.6px] font-semibold tracking-[0.1px] text-ink-soft">
          深度思考
        </span>
        <span className="min-w-0 truncate text-[11.3px] text-faint" title={subtitle}>
          {subtitle}
        </span>
        {open && canScroll ? (
          <span className="ml-auto inline-flex shrink-0 items-center gap-1 rounded-full border border-line bg-surface px-1.5 py-[2px] text-[10px] text-faint">
            <svg width="8" height="8" viewBox="0 0 10 10" fill="none" stroke="currentColor" strokeWidth="1.6">
              <path d="M5 1.6 L5 8 M2 5.4 L5 8 L8 5.4" />
            </svg>
            下滑
          </span>
        ) : null}
        {/* 展开/收起要写在脸上：只给一个箭头，用户不知道这一行能点（2026-12-18 反馈）。 */}
        <span
          className={`inline-flex shrink-0 items-center gap-1 text-[11px] text-faint transition-colors group-hover:text-ink-soft ${
            open && canScroll ? 'ml-1.5' : 'ml-auto'
          }`}
        >
          {open ? '收起' : '展开'}
          <IconChevronDown
            size={11}
            className={`shrink-0 transition-transform ${open ? '' : '-rotate-90'}`}
          />
        </span>
      </button>

      {open ? (
        <>
          {/* 只有这段纯文字带悬停边框：边框透明时不占视觉，移入才淡入。
              左边那道淡紫竖线常显，和「思路」的圆点区分开：这一块是推理原文。 */}
          <div className="group/thought relative mt-0.5 rounded-[8px] border border-transparent border-l-2 border-l-[#8f9dff]/35 px-2.5 py-1.5 transition-colors duration-200 hover:border-line hover:bg-surface-soft/30">
            <div className="relative">
              <div
                ref={scrollRef}
                onScroll={syncScroll}
                data-testid="deep-thought-scroll"
                className="deep-thought-scroll max-h-[236px] overflow-y-auto overscroll-contain pr-6"
              >
                <div ref={contentRef}>
                  {reasoning ? <DeepThought text={reasoning} active={active} /> : null}
                  {/* 网页来源属于深度思考的一部分：展开这一块才看到它，
                      关掉就跟着一起收起来，不再在外面单独摆一张卡。 */}
                  {(web.searches.length > 0 || web.fetches.length > 0) && (
                    <WebEvidence data={web} inline />
                  )}
                </div>
              </div>

              {canScroll ? (
                <>
                  <div
                    aria-hidden
                    className="pointer-events-none absolute inset-x-0 bottom-0 h-[26px] rounded-b-[6px] bg-gradient-to-t from-surface-soft/80 to-transparent"
                  />
                  <div
                    ref={railRef}
                    aria-hidden
                    className="pointer-events-none absolute top-1 bottom-1 right-0 w-[7px]"
                  >
                    <div className="absolute inset-y-0 left-1/2 w-[3px] -translate-x-1/2 rounded-full bg-line/45" />
                    <div
                      role="presentation"
                      onPointerDown={startThumbDrag}
                      onPointerMove={moveThumbDrag}
                      onPointerUp={endThumbDrag}
                      onPointerCancel={endThumbDrag}
                      onLostPointerCapture={endThumbDrag}
                      className="pointer-events-auto absolute left-0 w-[7px] cursor-grab touch-none rounded-full bg-line-strong/85 active:cursor-grabbing"
                      style={{ height: thumb.height, transform: `translateY(${thumb.top}px)` }}
                    />
                  </div>
                </>
              ) : null}
            </div>
          </div>
        </>
      ) : null}
    </div>
  );
}

/** 单次调用折成一行；合并行也用这个起点，再往叠加统计。 */
function rowOf(detail: TraceDetail, merged = 1): TraceRow {
  return {
    key: detail.key,
    detail,
    merged,
    hits: detail.hits ?? 0,
    authoritative: detail.authoritative ?? 0,
    durationMs: detail.durationMs ?? 0,
    engines: detail.engine ? [detail.engine] : [],
  };
}

/**
 * 完成态默认只留每种工具的最后一次成功步骤，检索则按站点归并。
 *
 * 真实联网任务常有 6–10 次 `web.search`，逐行摊开会把「深度思考 / 来源卡」
 * 挤到几屏之外；来源数据本身在 WebEvidence 里完整保留，这里只收敛过程明细。
 *
 * 检索的重复有两种：同一种工具做了很多次，和同一个站点被搜了很多次。
 * 后者才是用户眼里的「重复」——查的都是同一所学校，门户、教务处、学院各一条，
 * 就该一行说完；换了站点才是真正新开一条，也才配得上另一个图标。
 */
export function compactTraceDetails(details: TraceDetail[]): {
  items: TraceRow[];
  hidden: number;
} {
  if (details.length <= 4) {
    return { items: details.map((detail) => rowOf(detail)), hidden: 0 };
  }
  const seenTools = new Set<string>();
  const kept: TraceRow[] = [];
  const bySite = new Map<string, TraceRow>();
  for (let index = details.length - 1; index >= 0; index -= 1) {
    const detail = details[index];
    if (!detail) continue;
    const groupKey = detail.site ? `${detail.toolName || ''}|${detail.site}` : '';
    if (groupKey) {
      const existing = bySite.get(groupKey);
      if (existing) {
        existing.merged += 1;
        existing.hits += detail.hits ?? 0;
        existing.authoritative += detail.authoritative ?? 0;
        existing.durationMs += detail.durationMs ?? 0;
        if (detail.engine && !existing.engines.includes(detail.engine)) {
          // 从后往前扫，越晚遇到的越早发生；插到前面才是时间顺序。
          existing.engines.unshift(detail.engine);
        }
        continue;
      }
      const row = rowOf(detail);
      bySite.set(groupKey, row);
      kept.push(row);
      continue;
    }
    if (detail.kind === 'tool' && detail.toolName) {
      if (seenTools.has(detail.toolName)) continue;
      seenTools.add(detail.toolName);
    }
    kept.push(rowOf(detail));
  }
  kept.reverse();
  // 被并掉的是「行数差」，不是「次数差」：6 行同站点收成 1 行，hidden 就是 5。
  return { items: kept, hidden: details.length - kept.length };
}

export function ExecutionTrace({
  items,
  timeItems,
  details = [],
  micros = [],
  microActions = {},
  phase = 'done',
  errorText,
}: {
  /** 已裁剪过的过程条目：计划、工具、子智能体、旁白、推理原文。 */
  items: TimelineItem[];
  /** 完整一轮（含用户消息与最终回复）：计时要从用户发出任务算到答案落地。 */
  timeItems?: TimelineItem[];
  /** ChatStream 先渲染好的工具/计划/子智能体/旁白节点，按原始顺序传进来。 */
  details?: TraceDetail[];
  /** 主对话里的「思路」：运行中在主对话显示，完成后收进「继续处理任务过程」。 */
  micros?: ThinkingLine[];
  microActions?: Record<string, string[]>;
  phase?: TracePhase;
  /** 当前会话标题：保留调用方兼容字段；运行中单行动作不再用会话标题兜底。 */
  taskTitle?: string;
  /** 这一轮中断的原因（phase='failed' 时给一句人话，别让用户只看到一个「已中断」）。 */
  errorText?: string;
}) {
  const active = phase === 'running' || phase === 'waiting';
  const failed = phase === 'failed';
  const [expanded, setExpanded] = useState(failed);
  // 运行中默认只露一行当前动作（2026-12-22 按参考视频调整：不再默认铺计划步骤清单）。
  // 新动作/新计划步骤直接替换旧行；完整计划、思路与明细点「展开过程」再看。
  const [activityOpen, setActivityOpen] = useState(false);
  /** 工具明细默认按工具类型收敛；用户点「展开全部」才看重复检索行。 */
  const [detailsOpen, setDetailsOpen] = useState(false);
  /** 完成态「执行明细」这一层：默认折叠成一行，点开才铺开工具行。 */
  const [detailPanelOpen, setDetailPanelOpen] = useState(false);
  // 所有层级默认收起：运行中只露一行状态，深度思考点开再看；
  // 完成态外层也收起，点开后才能进入「继续处理任务过程 / 深度思考」。
  const [deepOpen, setDeepOpen] = useState(false);
  const previousPhase = useRef(phase);

  useEffect(() => {
    if (previousPhase.current === phase) return;
    previousPhase.current = phase;
    setActivityOpen(false);
    // 中断的那一轮默认摊开：用户此刻最想看的是「它做到哪、为什么停了」，
    // 收成一行「已完成」等于把整段过程藏起来（2026-12-18 用户反馈的「崩盘」观感）。
    setExpanded(phase === 'failed');
    setDeepOpen(false);
    setDetailsOpen(false);
    setDetailPanelOpen(false);
  }, [phase]);

  const toggleExpanded = () => {
    setExpanded((value) => {
      if (!value) {
        // 完成态展开时三个块各自有默认态：思路摊开、深度思考收起。
        setActivityOpen(false);
        setDeepOpen(false);
      }
      return !value;
    });
  };

  const [now, setNow] = useState(() => Date.now());
  // 运行中刚挂载、时间线里连用户消息都还没落下来的那一瞬：
  // 用挂载时刻兜底，计时从 0 开始走，不出现「空着」再突然跳数字。
  const mountedAt = useRef(now);
  const { started: windowStart, ended } = useMemo(
    () => runWindow(timeItems ?? items, micros),
    [timeItems, items, micros],
  );
  const started = windowStart ?? (active ? mountedAt.current : undefined);

  useEffect(() => {
    if (!active) return;
    setNow(Date.now());
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [active, started]);

  const duration = started == null ? undefined : Math.max(0, (active ? now : (ended ?? now)) - started);

  const reasoning = useMemo(
    () =>
      items
        .filter(
          (item): item is ThinkingLine => item.kind === 'thinking' && item.thinking.kind === 'reasoning',
        )
        .map((item) => item.thinking.content.trim())
        .filter(Boolean)
        .join('\n\n')
        .replace(/\n{3,}/g, '\n\n')
        .trim(),
    [items],
  );

  const web = useMemo(() => collectWebEvidence(items), [items]);
  const hasWeb = web.searches.length > 0 || web.fetches.length > 0;

  const compactedDetails = useMemo(() => compactTraceDetails(details), [details]);
  // 展开态也走同一套行渲染：每个站点图标照旧，只是不再合并，一次调用一行。
  const shownRows = useMemo(
    () => (detailsOpen ? details.map((detail) => rowOf(detail)) : compactedDetails.items),
    [detailsOpen, details, compactedDetails],
  );

  const activity = useMemo(
    () => latestActivity(items, micros, microActions, timeItems ?? items),
    [items, micros, microActions, timeItems],
  );

  /** 最后一条计划才是当前计划；旧计划不往前端进度卡里回灌。 */
  const latestPlan = useMemo<PlanSnapshot | undefined>(() => {
    for (const item of [...items].reverse()) {
      if (item.kind === 'plan') return item.plan;
    }
    return undefined;
  }, [items]);

  
  const hasActivity = micros.length > 0 || details.length > 0;
  /** 展开层里到底有没有东西可看：没有就别给一个点了没反应的箭头。 */
  const hasBody = Boolean(reasoning) || hasActivity || hasWeb;
  // 这里放的是按步摘出来的推理，不是模型原始思路流；标题别写「原始推理」，
  // 否则用户会以为能看到逐字推演，点开发现是摘要，落差比没有更糟。
  const deepNote = web.fetches.length > 0
    ? '推理摘录 · 公网来源已核对'
    : hasWeb
      ? '推理摘录 · 公开网页已检索'
      : '推理摘录 · 判断过程';

  const renderDetails = (hidePlan: boolean, showHeading = true) => {
    const rows = hidePlan
      ? shownRows.filter((row) => !(latestPlan && row.detail.kind === 'plan'))
      : shownRows;
    if (rows.length === 0 && compactedDetails.hidden === 0) return null;
    return (
      <div className="w-full space-y-1.5">
        {details.length > 4 && (showHeading || compactedDetails.hidden > 0) ? (
          <div className="flex items-center gap-2 px-0.5 text-[11px] text-faint">
            {/* 外层已经写了「执行明细 · N 次」时只留归并说明，避免同一行字出现两遍。 */}
            {showHeading ? (
              <>
                <span>执行明细</span>
                <span>{details.length} 次</span>
              </>
            ) : null}
            {/* 同一站点被搜了几次，折叠后只剩一行；这里说清「几次调用收成了几组」，
                否则标题写 7 次、屏幕只有 4 行，看着像丢了一半。 */}
            {!detailsOpen && compactedDetails.hidden > 0 ? (
              <span className="text-faint/75">
                {showHeading ? '· ' : ''}归并为 {compactedDetails.items.length} 组
              </span>
            ) : null}
            {compactedDetails.hidden > 0 ? (
              <button
                type="button"
                onClick={() => setDetailsOpen((value) => !value)}
                aria-expanded={detailsOpen}
                className="ml-auto inline-flex shrink-0 items-center gap-1 rounded-[6px] px-1 text-[11px] text-faint transition-colors hover:text-ink-soft"
              >
                {detailsOpen ? '收起分组' : `展开全部 ${details.length} 次`}
                <IconChevronDown
                  size={10}
                  className={`shrink-0 transition-transform ${detailsOpen ? '' : '-rotate-90'}`}
                />
              </button>
            ) : null}
          </div>
        ) : null}
        <div
          className={`space-y-2 ${
            details.length > 4 ? 'max-h-[236px] overflow-y-auto overscroll-contain pr-1' : ''
          }`}
        >
          {rows.map((row, index) => (
            <div
              key={row.key}
              // 明细行错峰淡入：展开「执行明细」时几行同时挂载，不错峰就是「啪」一下全出来
              // （2026-12-18 用户反馈）。内容仍在 DOM 里，只是各自晚一点出现。
              className="trace-row-in"
              style={{ animationDelay: `${Math.min(index, 8) * 140}ms` }}
            >
              {row.detail.site ? <SiteTraceRow row={row} /> : row.detail.node}
            </div>
          ))}
        </div>
      </div>
    );
  };

  // 中断的那一轮即使一条过程都没有，也要留下「已中断 + 原因」：
  // 什么都不显示等于这一轮凭空消失，用户只会觉得「思维链崩了」。
  if (!reasoning && !hasActivity && !hasWeb && !active && !failed) return null;

  if (active) {
    return (
      <div className="flex w-full flex-col items-start">
        {/* 运行中的状态行只留状态与计时，当前动作单独一行；不再把最近三条
            思路和深度思考标题条一起堆在主对话里。 */}
        <div className="flex min-h-[24px] w-full items-center gap-2 pb-1">
          {phase === 'waiting' ? (
            <span aria-hidden className="h-1.5 w-1.5 shrink-0 animate-pulse rounded-full bg-warn" />
          ) : (
            <span
              aria-hidden
              className="h-3.5 w-3.5 shrink-0 animate-spin rounded-full border-2 border-[#8f9dff]/25 border-t-[#8f9dff]"
            />
          )}
          <span
            className={`shrink-0 text-[12.5px] font-semibold tracking-[0.1px] ${
              phase === 'waiting' ? 'text-warn' : 'text-[#8f9dff]'
            }`}
          >
            {phase === 'waiting' ? '等待确认' : '执行中'}
          </span>
          {duration != null ? (
            <span className="shrink-0 text-[12px] tabular-nums text-muted" aria-label="已用时间">
              {formatRunDuration(duration)}
            </span>
          ) : null}
        </div>

        {/* 默认只留一行当前动作：新动作/新计划步骤到达时直接顶掉旧的一行；
            完整计划、思路和明细都收在「展开过程」里，默认不铺步骤清单。 */}
        <button
          type="button"
          onClick={() => {
            if (hasBody) setActivityOpen((value) => !value);
          }}
          aria-expanded={hasBody ? activityOpen : undefined}
          title={hasBody ? (activityOpen ? '收起执行过程' : '展开执行过程') : undefined}
          className="group flex min-h-[30px] w-full max-w-[600px] items-center gap-2 rounded-[7px] px-0.5 py-1 text-left transition-colors focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-brand/35"
        >
          <span aria-hidden className="shrink-0 font-mono text-[13px] leading-none text-faint">
            &lt;/&gt;
          </span>
          <span
            aria-live="polite"
            className="min-w-0 flex-1 truncate text-[12.8px] leading-[18px] text-ink-soft"
            title={activity}
          >
            {hasBody ? activity : '正在理解你的要求'}
          </span>
          {/* 「展开过程」常显：箭头原来要鼠标移上去才浮出来，用户根本不知道这一行能点。 */}
          {hasBody ? (
            <span className="ml-auto inline-flex shrink-0 items-center gap-1 text-[11px] text-faint transition-colors group-hover:text-ink-soft">
              {activityOpen ? '收起过程' : '展开过程'}
              <IconChevronDown
                size={12}
                className={`shrink-0 transition-transform ${activityOpen ? 'rotate-180' : ''}`}
              />
            </span>
          ) : null}
        </button>

        {activityOpen ? (
          <div className="mt-2 flex w-full max-w-[600px] flex-col gap-2.5 pl-0.5 pr-1">
            {latestPlan ? <PlanTraceRows plan={latestPlan} /> : null}
            {micros.length > 0 ? (
              <MicroThinking items={micros} active actions={microActions} flush />
            ) : null}
            {details.length > 0 ? renderDetails(true) : null}
            {reasoning || hasWeb ? (
              <DeepThoughtCard
                reasoning={reasoning}
                web={web}
                subtitle={deepNote}
                active
                open={deepOpen}
                onToggle={() => setDeepOpen((value) => !value)}
              />
            ) : null}
          </div>
        ) : null}
      </div>
    );
  }

  return (
    <div className="flex w-full flex-col items-start">
      <button
        type="button"
        onClick={toggleExpanded}
        aria-expanded={expanded}
        className="group inline-flex h-8 max-w-full items-center gap-2 rounded-[7px] px-1 text-left transition-colors"
      >
        <span
          className={`grid h-[18px] w-[18px] shrink-0 place-items-center rounded-full border ${
            failed
              ? 'border-warn/35 bg-warn/10 text-warn'
              : 'border-[#8f9dff]/30 bg-[#8f9dff]/10 text-[#8f9dff]'
          }`}
        >
          <IconCheck size={10} />
        </span>
        <span
          className={`shrink-0 text-[12.8px] font-semibold tracking-[0.1px] ${
            failed ? 'text-warn' : 'text-[#8f9dff]'
          }`}
        >
          {failed ? '已中断' : '已完成'}
        </span>
        {duration != null ? (
          <span className="shrink-0 text-[12px] tabular-nums text-muted">
            {formatRunDuration(duration)}
          </span>
        ) : null}
        {/* 这一行能点开看过程，提示要常显：以前只有箭头，用户以为过程没了。 */}
        <span className="inline-flex shrink-0 items-center gap-1 text-[11px] text-faint transition-colors group-hover:text-ink-soft">
          {expanded ? '收起过程' : '查看过程'}
          <IconChevronDown
            size={12}
            className={`shrink-0 transition-transform ${expanded ? '' : '-rotate-90'}`}
          />
        </span>
      </button>

      {/* 中断原因直接写在这一轮下面：不然用户只看到「已中断」，不知道是服务重启、
          模型超时还是自己点了停止。 */}
      {failed && errorText ? (
        <p className="mt-0.5 max-w-full pl-1 text-[11.6px] leading-[1.6] text-faint">
          {errorText}
        </p>
      ) : null}

      {expanded ? (
        <div className="mb-2 flex w-full flex-col items-start gap-2">
          {/* 完成态直接摊开「思路」，不再套一层「继续处理任务过程」：
              那层标题和 MicroThinking 自己的表头会重复，也容易让下面的深度思考
              看起来像被折进了思路。三个部分各用各的标题，平级排列。 */}
          {micros.length > 0 ? (
            <div className="w-full pl-[27px] pr-1">
              <MicroThinking items={micros} active={false} actions={microActions} flush />
            </div>
          ) : null}

          {/* 执行明细跑完不再铺开：默认收成一行「执行明细 · N 次」，
              想核对点一下才展开；否则一段检索就把正文推到屏幕外。 */}
          {details.length > 0 ? (
            <div className="w-full pl-[27px] pr-1">
              <button
                type="button"
                onClick={() => setDetailPanelOpen((value) => !value)}
                aria-expanded={detailPanelOpen}
                className="group flex min-h-[24px] w-full items-center gap-2 rounded-[7px] px-0.5 text-left transition-colors focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-brand/35"
              >
                <span className="text-[12.5px] font-semibold tracking-[0.1px] text-ink-soft">
                  执行明细
                </span>
                <span className="text-[11.5px] tabular-nums text-faint">{details.length} 次</span>
                <span className="ml-auto inline-flex shrink-0 items-center gap-1 text-[11px] text-faint transition-colors group-hover:text-ink-soft">
                  {detailPanelOpen ? '收起' : '展开'}
                  <IconChevronDown
                    size={11}
                    className={`shrink-0 transition-transform ${
                      detailPanelOpen ? '' : '-rotate-90'
                    }`}
                  />
                </span>
              </button>
              {detailPanelOpen ? (
                <div className="mt-1.5">{renderDetails(false, false)}</div>
              ) : null}
            </div>
          ) : null}

          {/* 深度思考只保留卡片自己的标题行，点它才展开正文与来源；
              正文的悬停边框在 DeepThoughtCard 里，只包纯文字，不包来源卡。 */}
          {reasoning || hasWeb ? (
            <div className="w-full pl-[27px] pr-1">
              <DeepThoughtCard
                reasoning={reasoning}
                web={web}
                subtitle={deepNote}
                active={false}
                open={deepOpen}
                onToggle={() => setDeepOpen((value) => !value)}
              />
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
