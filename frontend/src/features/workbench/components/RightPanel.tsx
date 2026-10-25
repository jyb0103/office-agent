import { useEffect, useRef, useState } from 'react';
import { toolLabel } from '../../../shared/lib/format';
import { IconCheck, IconChevronRight, IconShield, IconX } from '../../../shared/ui/Icons';
import { Badge } from '../../../shared/ui/primitives';
import { Select } from '../../../shared/ui/Select';
import { ArtifactCard } from '../../artifacts';
import { ApprovalCard } from '../../runs';
import type { ApprovalDecision } from '../../../shared/types/events';
import type { ApprovalItem, ArtifactItem } from '../state/workbench';
import type { ReactNode } from 'react';

/**
 * 已处理的审批：默认只留一行摘要，点开才看逐条记录。
 * 之前每条都占一张卡片，跑几次之后「生成文档 · 已批准」会刷满整个审批区。
 */
function ApprovalHistory({ items }: { items: ApprovalItem[] }) {
  const [open, setOpen] = useState(false);
  const approved = items.filter((item) => item.decision === 'approved').length;
  const rejected = items.length - approved;

  return (
    <div className="rounded-control border border-line bg-surface-soft">
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
        className="flex w-full items-center gap-1.5 rounded-control px-2.5 py-1.5 text-caption text-muted transition-colors hover:bg-surface-hover hover:text-ink"
      >
        <IconChevronRight
          size={11}
          className={`shrink-0 transition-transform ${open ? 'rotate-90' : ''}`}
        />
        <span className="shrink-0">已处理 {items.length} 条</span>
        <span className="ml-auto shrink-0 text-faint">
          批准 {approved}
          {rejected > 0 ? ` · 拒绝 ${rejected}` : ''}
        </span>
      </button>
      {open ? (
        <div className="flex flex-col gap-1 border-t border-line px-2 py-1.5">
          {items.map((approval) => (
            <div
              key={approval.approval_id}
              className="flex min-w-0 items-center gap-2 text-caption"
            >
              <span className="min-w-0 truncate text-muted">{toolLabel(approval.tool)}</span>
              <span className="ml-auto inline-flex shrink-0 items-center gap-1">
                {approval.decision === 'approved' ? (
                  <>
                    <IconCheck size={11} className="text-ok" />
                    <span className="text-ok">已批准</span>
                  </>
                ) : (
                  <>
                    <IconX size={11} className="text-danger" />
                    <span className="text-danger">已拒绝</span>
                  </>
                )}
              </span>
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
}

/** 面板窄于此宽度、或处于抽屉模式（<1024px）时，各区改为下拉切换（避免纵向堆叠 + 横向被撑宽）。
 *  阈值跟着设计令牌走：面板 `--spacing-panel: 20rem`，90% 基准下实宽 288px，取 270 留出余量。 */
const NARROW_PANEL_PX = 270;
const DRAWER_QUERY = '(max-width: 1023px)';

type SectionKey = 'approval' | 'artifact';

const SECTION_META: { key: SectionKey; label: string }[] = [
  { key: 'approval', label: '审批' },
  { key: 'artifact', label: '产物' },
];

/**
 * 一个分区 = 一块独立面板（有边框、有表头底色）。
 * 之前两个区共用右栏底色，只有一行小标签区分，用户看不出边界在哪。
 */
function SectionPanel({
  label,
  meta,
  children,
  tone = 'neutral',
  className = '',
}: {
  label: string;
  meta: ReactNode;
  children: ReactNode;
  tone?: 'neutral' | 'warn';
  className?: string;
}) {
  return (
    <section
      className={`flex min-h-0 flex-col overflow-hidden rounded-control border border-line bg-surface shadow-card ${className}`}
      data-section={label}
    >
      <header
        className={`flex h-7 shrink-0 items-center gap-2 border-b border-line px-2.5 ${
          tone === 'warn' ? 'bg-warn-soft/60' : 'bg-surface-soft'
        }`}
      >
        <span className="text-caption font-semibold text-ink-soft">{label}</span>
        <span className="ml-auto truncate text-caption text-faint">{meta}</span>
      </header>
      {/* 子项不许被压扁（上面是滚动区），空态则用 flex-1 撑满居中 */}
      <div className="flex min-h-0 flex-1 flex-col gap-2 overflow-y-auto overscroll-contain px-2 py-2 [&>*]:shrink-0">
        {children}
      </div>
    </section>
  );
}

function EmptySlot({ label, hint }: { label: string; hint: string }) {
  return (
    // 空状态也保留 hover 反馈：鼠标扫过时边框/底色要看得出来，否则像一块贴图
    <div className="flex min-h-[4.5rem] flex-1 flex-col items-center justify-center rounded-control border border-dashed border-line px-3 py-4 text-center transition-colors duration-150 hover:border-line-strong hover:bg-surface-hover">
      <div className="text-caption font-medium text-muted">{label}</div>
      <div className="mt-0.5 text-caption text-faint">{hint}</div>
    </div>
  );
}

/**
 * 右栏：只放审批与产物两块，高度按 4 : 6 分配（审批少、产物多）。
 * 两块各自是一块带边框的面板、各自内部滚动，边界一眼能分清。
 */
export function RightPanel({
  approvals,
  artifacts,
  onDecision,
}: {
  approvals: ApprovalItem[];
  artifacts: ArtifactItem[];
  onDecision: (approvalId: string, decision: ApprovalDecision) => void;
}) {
  const rootRef = useRef<HTMLDivElement>(null);
  const [narrow, setNarrow] = useState(false);
  const [activeSection, setActiveSection] = useState<SectionKey>('approval');

  // 面板宽度自适应：抽屉模式（<1024px）或面板窄于阈值时，把两区收进下拉，
  // 防止内容把框架撑高/撑宽
  useEffect(() => {
    const element = rootRef.current;
    if (!element) return;
    const isNarrow = (width: number) =>
      (width > 0 && width < NARROW_PANEL_PX) ||
      (typeof window !== 'undefined' && window.matchMedia(DRAWER_QUERY).matches);
    const measure = () => {
      const width = element.clientWidth;
      setNarrow(isNarrow(width));
    };
    measure();
    if (typeof ResizeObserver !== 'undefined') {
      const observer = new ResizeObserver(measure);
      observer.observe(element);
      window.addEventListener('resize', measure);
      return () => {
        observer.disconnect();
        window.removeEventListener('resize', measure);
      };
    }
    window.addEventListener('resize', measure);
    return () => window.removeEventListener('resize', measure);
  }, []);

  const pending = approvals.filter((approval) => approval.decision === null && !approval.error);
  const history = approvals.filter((approval) => approval.decision !== null);

  const approvalBody = (
    <>
      {pending.length === 0 && history.length === 0 ? (
        <EmptySlot label="当前无待审批动作" hint="高风险操作会先在这里等你确认" />
      ) : null}
      {pending.length === 0 && history.length > 0 ? (
        <div className="rounded-control border border-dashed border-line px-2 py-2 text-center">
          <span className="inline-flex items-center gap-1.5 text-caption text-muted">
            <IconShield size={12} />
            当前无待审批动作
          </span>
        </div>
      ) : null}
      {pending.map((approval) => (
        <ApprovalCard key={approval.approval_id} approval={approval} onDecision={onDecision} />
      ))}
      {history.length > 0 ? <ApprovalHistory items={history} /> : null}
    </>
  );

  const artifactBody =
    artifacts.length === 0 ? (
      <EmptySlot label="暂无产物" hint="文档生成完成后会出现在这里" />
    ) : (
      artifacts.map((artifact) => <ArtifactCard key={artifact.artifact_id} artifact={artifact} />)
    );

  const sectionCount: Record<SectionKey, number> = {
    approval: pending.length,
    artifact: artifacts.length,
  };

  const renderSection = (key: SectionKey) =>
    key === 'approval' ? (
      <SectionPanel
        label="审批"
        meta={pending.length > 0 ? '请尽快处理' : '高风险动作需确认'}
        tone={pending.length > 0 ? 'warn' : 'neutral'}
      >
        {approvalBody}
      </SectionPanel>
    ) : (
      <SectionPanel
        label="产物"
        meta={artifacts.length ? `${artifacts.length} 个文件` : '生成后自动出现'}
      >
        {artifactBody}
      </SectionPanel>
    );

  return (
    <div ref={rootRef} className="flex h-full min-w-0 flex-col bg-surface">
      <div className="flex h-12 shrink-0 items-center gap-2 border-b border-line px-4">
        <span className="text-regular font-semibold text-ink">审批与产物</span>
        {pending.length > 0 ? (
          <Badge tone="warn" dot>
            {pending.length} 项待确认
          </Badge>
        ) : (
          <Badge tone="neutral">无待办</Badge>
        )}
      </div>

      {narrow ? (
        <>
          {/* 窄面板：区块切下拉，一次只展示一个区，避免堆叠把框架撑高/撑宽 */}
          <div className="shrink-0 border-b border-line px-3 py-2">
            <Select
              value={activeSection}
              options={SECTION_META.map((section) => ({
                value: section.key,
                label: section.label,
                note:
                  sectionCount[section.key] > 0 ? `（${sectionCount[section.key]}）` : undefined,
              }))}
              onChange={(next) => setActiveSection(next)}
              ariaLabel="切换面板区块"
              variant="ghost"
            />
          </div>
          <div className="min-h-0 min-w-0 flex-1 overflow-y-auto px-2.5 py-2.5">
            {renderSection(activeSection)}
          </div>
        </>
      ) : (
        // 宽面板：默认审批 4 / 产物 6；有待审批时审批让出一点高度，
        // 保证「批准 / 拒绝」两个按钮完整露出来（不用先滚动才点得到）
        <div className="flex min-h-0 min-w-0 flex-1 flex-col gap-2.5 px-2.5 py-2.5">
          <div className={`flex min-h-0 flex-col ${pending.length > 0 ? 'flex-[5]' : 'flex-[4]'}`}>
            <SectionPanel
              label="审批"
              meta={pending.length > 0 ? '请尽快处理' : '高风险动作需确认'}
              tone={pending.length > 0 ? 'warn' : 'neutral'}
              className="flex-1"
            >
              {approvalBody}
            </SectionPanel>
          </div>
          <div className="flex min-h-0 flex-[6] flex-col">
            <SectionPanel
              label="产物"
              meta={artifacts.length ? `${artifacts.length} 个文件` : '生成后自动出现'}
              className="flex-1"
            >
              {artifactBody}
            </SectionPanel>
          </div>
        </div>
      )}
    </div>
  );
}
