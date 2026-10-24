import { useEffect, useRef, useState } from 'react';
import { toolLabel } from '../../../shared/lib/format';
import { IconCheck, IconShield, IconX } from '../../../shared/ui/Icons';
import { Badge, SectionLabel } from '../../../shared/ui/primitives';
import { ArtifactCard } from '../../artifacts';
import { ApprovalCard } from '../../runs';
import { UsageQuotaCard } from './UsageQuotaCard';
import type { ApprovalDecision } from '../../../shared/types/events';
import type { ApprovalItem, ArtifactItem } from '../state/workbench';

/** 面板窄于此宽度、或处于抽屉模式（<1024px）时，各区改为下拉切换（避免纵向堆叠 + 横向被撑宽）。
 *  阈值跟着设计令牌走：面板 `--spacing-panel: 20rem`，90% 基准下实宽 288px，取 270 留出余量。 */
const NARROW_PANEL_PX = 270;
const DRAWER_QUERY = '(max-width: 1023px)';

type SectionKey = 'approval' | 'artifact' | 'usage';

const SECTION_META: { key: SectionKey; label: string }[] = [
  { key: 'approval', label: '审批' },
  { key: 'artifact', label: '产物' },
  { key: 'usage', label: '用量与额度' },
];

function EmptySlot({ label, hint }: { label: string; hint: string }) {
  return (
    <div className="rounded-control border border-dashed border-line px-3 py-4 text-center">
      <div className="text-caption font-medium text-muted">{label}</div>
      <div className="mt-0.5 text-caption text-faint">{hint}</div>
    </div>
  );
}

export function RightPanel({
  approvals,
  artifacts,
  onDecision,
  onLoadArtifactMeta,
}: {
  approvals: ApprovalItem[];
  artifacts: ArtifactItem[];
  onDecision: (approvalId: string, decision: ApprovalDecision) => void;
  onLoadArtifactMeta: (artifactId: string) => void;
}) {
  const rootRef = useRef<HTMLDivElement>(null);
  const [narrow, setNarrow] = useState(false);
  const [activeSection, setActiveSection] = useState<SectionKey>('approval');

  // 面板宽度自适应：抽屉模式（<1024px）或面板窄于阈值时，把三区收进下拉，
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

  const renderApprovals = () => (
    <section className="min-w-0 space-y-2">
      <div className="flex items-center justify-between gap-2 px-1">
        <SectionLabel>审批</SectionLabel>
        <span className="truncate text-caption text-faint">高风险动作需确认</span>
      </div>

      {pending.length > 0 ? (
        pending.map((approval) => (
          <ApprovalCard key={approval.approval_id} approval={approval} onDecision={onDecision} />
        ))
      ) : (
        <div className="rounded-control border border-dashed border-line px-3 py-3 text-center">
          <span className="inline-flex items-center gap-1.5 text-caption text-muted">
            <IconShield size={12} />
            当前无待审批动作
          </span>
        </div>
      )}

      {history.length > 0 ? (
        <div className="max-h-[180px] min-w-0 space-y-1 overflow-y-auto pr-0.5">
          {history.map((approval) => (
            <div
              key={approval.approval_id}
              className="flex min-w-0 items-center gap-2 rounded-control border border-line bg-surface-soft px-2.5 py-1.5 text-caption"
            >
              <span className="min-w-0 truncate text-muted">{toolLabel(approval.tool)}</span>
              <span className="hidden font-mono text-faint sm:inline">{approval.tool}</span>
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
    </section>
  );

  const renderArtifacts = () => (
    <section className="min-w-0 space-y-2">
      <div className="flex items-center justify-between gap-2 px-1">
        <SectionLabel>产物</SectionLabel>
        <span className="truncate text-caption text-faint">
          {artifacts.length ? `${artifacts.length} 个文件` : '生成后自动出现'}
        </span>
      </div>
      {artifacts.length === 0 ? (
        <EmptySlot label="暂无产物" hint="文档生成完成后会出现在这里" />
      ) : (
        <div className="max-h-[320px] space-y-2 overflow-y-auto pr-0.5">
          {artifacts.map((artifact) => (
            <ArtifactCard
              key={artifact.artifact_id}
              artifact={artifact}
              onLoadMeta={onLoadArtifactMeta}
            />
          ))}
        </div>
      )}
    </section>
  );

  const sectionCount: Record<SectionKey, number> = {
    approval: pending.length,
    artifact: artifacts.length,
    usage: 0,
  };

  const renderSection = (key: SectionKey) => {
    if (key === 'approval') return renderApprovals();
    if (key === 'artifact') return renderArtifacts();
    return <UsageQuotaCard />;
  };

  return (
    <div ref={rootRef} className="flex h-full min-w-0 flex-col bg-surface">
      <div className="flex h-12 shrink-0 items-center gap-2 border-b border-line px-4">
        <span className="text-regular font-semibold text-ink">产物与审批</span>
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
          {/* 窄面板：区块切下拉，一次只展示一个区，避免三区堆叠把框架撑高/撑宽 */}
          <div className="shrink-0 border-b border-line px-3 py-2">
            <select
              value={activeSection}
              onChange={(event) => setActiveSection(event.target.value as SectionKey)}
              aria-label="切换面板区块"
              className="h-8 w-full rounded-control border border-line bg-surface px-2 text-caption text-ink"
            >
              {SECTION_META.map((section) => (
                <option key={section.key} value={section.key}>
                  {section.label}
                  {sectionCount[section.key] > 0 ? `（${sectionCount[section.key]}）` : ''}
                </option>
              ))}
            </select>
          </div>
          <div className="min-h-0 min-w-0 flex-1 space-y-5 overflow-y-auto px-3 py-3">
            {renderSection(activeSection)}
          </div>
        </>
      ) : (
        <div className="min-h-0 min-w-0 flex-1 space-y-5 overflow-y-auto px-3 py-3">
          {renderApprovals()}
          {renderArtifacts()}
          <UsageQuotaCard />
        </div>
      )}
    </div>
  );
}
