import { useState } from 'react';
import { formatCost, formatDuration, formatNumber } from '../../../shared/lib/format';
import {
  IconArrowRight,
  IconChevronDown,
  IconFile,
  IconGauge,
  IconInbox,
  IconShield,
} from '../../../shared/ui/Icons';
import { Badge, IconButton } from '../../../shared/ui/primitives';
import { ArtifactCard } from '../../artifacts';
import type { BadgeTone } from '../../../shared/ui/primitives';
import type {
  ArtifactItem,
  LastRunInfo,
  RunDockStatus,
  UsageSummary,
  WorkbenchStatus,
} from '../state/workbench';

/**
 * 右栏：本次会话的「工作台侧栏」，不是产物专用的抽屉。
 *
 * 上面是产物列表（这次跑出来哪些文件），下面是本次运行的用量（耗时 / tokens / 工具调用），
 * 两块各占一块高度——产物再多也不会把整栏吃满，产物为空时也不至于剩一片空白。
 * 审批在对话流里（谁在等你、批什么，都在消息旁边），这里不重复。
 */

const STATUS_META: Record<RunDockStatus, { label: string; tone: BadgeTone }> = {
  idle: { label: '未开始', tone: 'neutral' },
  streaming: { label: '运行中', tone: 'brand' },
  waiting_approval: { label: '等待审批', tone: 'warn' },
  done: { label: '已完成', tone: 'ok' },
  error: { label: '失败', tone: 'danger' },
  rejected: { label: '审批被拒', tone: 'warn' },
  cancelled: { label: '已停止', tone: 'neutral' },
};

/** 空态里给的三个起步示例：点了直接填进输入框，省得对着空白框想措辞。 */
const SUGGESTIONS = [
  '把这份会议记录整理成 600 字周报（DOCX）',
  '把这批数据做成一张台账表格（XLSX）',
  '按要点写成一页汇报（PDF）',
];

export function RightPanel({
  artifacts,
  status,
  usage,
  lastRun,
  model,
  toolCalls,
  canAudit,
  onOpenAudit,
  onUseSuggestion,
  onOpenAllArtifacts,
}: {
  artifacts: ArtifactItem[];
  /** 当前运行状态：dock 上的徽标跟它走，不用再猜。 */
  status: WorkbenchStatus;
  /** 本页跑完的用量（实时）。 */
  usage: UsageSummary | null;
  /** 历史会话最近一次运行（从审计还原）：没有实时 usage 时兜底，免得显示「未开始」。 */
  lastRun: LastRunInfo | null;
  model: string | null;
  /** 本次运行里的工具调用次数（时间线里 tool 条目数）；历史会话拿不到，传 null。 */
  toolCalls: number | null;
  /** 有可审计的运行时才给入口（没有就灰掉，避免点了没反应）。 */
  canAudit: boolean;
  onOpenAudit: () => void;
  /** 点示例 → 填进输入框（只填不发，用户还能改）。 */
  onUseSuggestion: (text: string) => void;
  onOpenAllArtifacts: () => void;
}) {
  const [runOpen, setRunOpen] = useState(true);
  // 实时状态优先；空闲时用历史那条运行的状态（切到历史会话也能看出跑没过、成没成）
  const shownStatus: RunDockStatus = status !== 'idle' ? status : (lastRun?.status ?? 'idle');
  const meta = STATUS_META[shownStatus];
  const tokens = usage?.tokens ?? lastRun?.tokens ?? null;
  const cost = usage?.cost_cny ?? lastRun?.cost_cny ?? null;
  const elapsed = usage?.elapsed_ms ?? lastRun?.elapsed_ms ?? null;
  const shownModel = model ?? lastRun?.model ?? null;
  const hasRun = tokens !== null;
  const modelLabel = shownModel ? (shownModel.includes('mock') ? '演示模型' : shownModel) : '—';

  return (
    <div className="flex h-full min-w-0 flex-col bg-surface">
      <div className="flex h-12 shrink-0 items-center gap-2 border-b border-line px-4">
        <IconFile size={15} className="shrink-0 text-muted" />
        <span className="text-regular font-semibold text-ink">产物</span>
        <Badge tone={artifacts.length > 0 ? 'brand' : 'neutral'}>{artifacts.length}</Badge>
        <span className="ml-auto flex items-center gap-1">
          <span className="text-caption text-faint">本次会话</span>
          <IconButton
            label="打开审计用量"
            className="h-6 w-6"
            disabled={!canAudit}
            onClick={onOpenAudit}
          >
            <IconShield size={13} />
          </IconButton>
        </span>
      </div>

      {/*
        产物区：只吃掉「剩下的高度」，下面还有运行用量那一条。
        空态不铺虚线大框——垂直居中的一小块说明 + 三个起步示例：
        既说明「这里会有文件」，又顺手解决「不知道第一句该说什么」，
        也不会像之前那样顶上飘一行字、下面空一大片。
      */}
      <div className="flex min-h-0 flex-1 flex-col gap-px overflow-y-auto overscroll-contain px-1.5 py-1.5 [&>*]:shrink-0">
        {artifacts.length === 0 ? (
          <div className="flex flex-1 flex-col justify-center px-2 pb-6">
            <div className="mx-auto w-full max-w-[16.5rem]">
              <span className="grid h-9 w-9 place-items-center rounded-full bg-surface-sunken text-faint">
                <IconInbox size={16} />
              </span>
              <p className="mt-2.5 text-caption leading-snug text-faint">
                暂无产物，文档生成完成后会出现在这里
              </p>
              <p className="mt-4 text-[11px] font-medium tracking-wide text-muted">
                可以先让我做这些
              </p>
              <ul className="mt-1 -ml-1 space-y-0.5">
                {SUGGESTIONS.map((text) => (
                  <li key={text}>
                    <button
                      type="button"
                      onClick={() => onUseSuggestion(text)}
                      className="group flex w-full items-start gap-1 rounded-control px-1 py-1 text-left text-caption leading-snug text-ink-soft transition-colors hover:bg-surface-hover hover:text-ink"
                    >
                      <span className="min-w-0 flex-1">{text}</span>
                      <IconArrowRight
                        size={11}
                        className="mt-0.5 shrink-0 text-faint opacity-0 transition-opacity group-hover:opacity-100"
                      />
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        ) : (
          artifacts.map((artifact) => (
            <ArtifactCard key={artifact.artifact_id} artifact={artifact} />
          ))
        )}

        {artifacts.length > 0 ? (
          <button
            type="button"
            onClick={onOpenAllArtifacts}
            className="mt-1 inline-flex shrink-0 items-center justify-center gap-1 rounded-control px-2 py-1.5 text-caption text-faint transition-colors hover:bg-surface-hover hover:text-ink"
          >
            查看全部产物
            <IconChevronDown size={11} className="-rotate-90" />
          </button>
        ) : null}
      </div>

      {/* 本次运行：固定贴在底部，随产物多少上下浮动，不抢产物的高度 */}
      <section className="shrink-0 border-t border-line" aria-label="本次运行">
        <button
          type="button"
          onClick={() => setRunOpen((value) => !value)}
          aria-expanded={runOpen}
          className="flex w-full items-center gap-1.5 px-3 py-2 text-left transition-colors hover:bg-surface-hover"
        >
          <IconGauge size={13} className="shrink-0 text-muted" />
          <span className="shrink-0 text-caption font-semibold text-ink">本次运行</span>
          <Badge tone={meta.tone} dot>
            {meta.label}
          </Badge>
          <IconChevronDown
            size={12}
            className={`ml-auto shrink-0 text-faint transition-transform ${runOpen ? '' : '-rotate-90'}`}
          />
        </button>

        {runOpen ? (
          <div className="px-3 pb-2.5">
            {hasRun ? (
              <dl className="grid grid-cols-2 gap-x-3 gap-y-1.5">
                <Stat label="耗时" value={formatDuration(elapsed)} />
                <Stat label="用量" value={`${formatNumber(tokens)} tokens`} />
                <Stat
                  label="工具调用"
                  value={toolCalls === null ? '—' : `${toolCalls} 次`}
                  hint={toolCalls === null ? '历史运行没有事件回放，次数暂缺' : undefined}
                />
                <Stat label="花费" value={formatCost(cost)} />
                <div className="col-span-2 min-w-0">
                  <dt className="text-[10px] text-faint">模型</dt>
                  <dd className="truncate text-caption text-ink-soft" title={modelLabel}>
                    {modelLabel}
                  </dd>
                </div>
              </dl>
            ) : (
              <p className="text-caption leading-snug text-faint">
                跑完一次任务后，这里会显示耗时、用量和工具调用次数。
              </p>
            )}
          </div>
        ) : null}
      </section>
    </div>
  );
}

function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="min-w-0">
      <dt className="text-[10px] text-faint">{label}</dt>
      <dd className="truncate text-caption tabular-nums text-ink-soft" title={hint ?? value}>
        {value}
      </dd>
    </div>
  );
}
