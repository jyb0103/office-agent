import { formatBytes, toolLabel } from '../../../shared/lib/format';
import { IconCheck, IconFile, IconShield, IconX } from '../../../shared/ui/Icons';
import { Badge, IconButton, SectionLabel } from '../../../shared/ui/primitives';
import { ArtifactCard } from '../../artifacts';
import { ApprovalCard } from '../../runs';
import type { ApprovalDecision } from '../../../shared/types/events';
import type { ApprovalItem, ArtifactItem, UploadItem } from '../state/workbench';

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
  uploads,
  onDecision,
  onLoadArtifactMeta,
  onClose,
}: {
  approvals: ApprovalItem[];
  artifacts: ArtifactItem[];
  uploads: UploadItem[];
  onDecision: (approvalId: string, decision: ApprovalDecision) => void;
  onLoadArtifactMeta: (artifactId: string) => void;
  onClose?: () => void;
}) {
  const pending = approvals.filter((approval) => approval.decision === null && !approval.error);
  const history = approvals.filter((approval) => approval.decision !== null);
  const materialUploads = uploads.filter((upload) => upload.status !== 'uploading');

  return (
    <div className="flex h-full min-h-0 flex-col bg-surface">
      <div className="flex h-12 shrink-0 items-center gap-2 border-b border-line px-4">
        <span className="text-regular font-semibold text-ink">产物与审批</span>
        {pending.length > 0 ? (
          <Badge tone="warn" dot>
            {pending.length} 项待确认
          </Badge>
        ) : (
          <Badge tone="neutral">无待办</Badge>
        )}
        {onClose ? (
          <IconButton label="关闭面板" className="ml-auto" onClick={onClose}>
            <IconX size={16} />
          </IconButton>
        ) : null}
      </div>

      <div className="min-h-0 flex-1 space-y-5 overflow-y-auto px-3 py-3">
        <section className="space-y-2">
          <div className="flex items-center justify-between px-1">
            <SectionLabel>审批</SectionLabel>
            <span className="text-caption text-faint">高风险动作需确认</span>
          </div>

          {pending.length > 0 ? (
            pending.map((approval) => (
              <ApprovalCard
                key={approval.approval_id}
                approval={approval}
                onDecision={onDecision}
              />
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
            <div className="space-y-1">
              {history.map((approval) => (
                <div
                  key={approval.approval_id}
                  className="flex items-center gap-2 rounded-control border border-line bg-surface-soft px-2.5 py-1.5 text-caption"
                >
                  <span className="text-muted">{toolLabel(approval.tool)}</span>
                  <span className="font-mono text-faint">{approval.tool}</span>
                  <span className="ml-auto inline-flex items-center gap-1">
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

        <section className="space-y-2">
          <div className="flex items-center justify-between px-1">
            <SectionLabel>产物</SectionLabel>
            <span className="text-caption text-faint">
              {artifacts.length ? `${artifacts.length} 个文件` : '生成后自动出现'}
            </span>
          </div>
          {artifacts.length === 0 ? (
            <EmptySlot label="暂无产物" hint="文档生成完成后会出现在这里" />
          ) : (
            artifacts.map((artifact) => (
              <ArtifactCard
                key={artifact.artifact_id}
                artifact={artifact}
                onLoadMeta={onLoadArtifactMeta}
              />
            ))
          )}
        </section>

        <section className="space-y-2 pb-2">
          <div className="flex items-center justify-between px-1">
            <SectionLabel>素材</SectionLabel>
            <span className="text-caption text-faint">
              {materialUploads.length
                ? `${materialUploads.length} 个文件`
                : '支持 docx / txt / md / csv / pdf / xlsx'}
            </span>
          </div>
          {materialUploads.length === 0 ? (
            <EmptySlot label="暂无素材" hint="点击输入区回形针上传会议记录或素材" />
          ) : (
            materialUploads.map((upload) => (
              <div
                key={upload.local_id}
                className={`flex items-center gap-2 rounded-control border px-2.5 py-1.5 ${
                  upload.status === 'error'
                    ? 'border-danger-line bg-danger-soft'
                    : 'border-line bg-surface-soft'
                }`}
              >
                <IconFile
                  size={13}
                  className={upload.status === 'error' ? 'text-danger' : 'text-muted'}
                />
                <span
                  className="min-w-0 flex-1 truncate text-caption text-ink-soft"
                  title={upload.filename}
                >
                  {upload.filename}
                </span>
                <span className="shrink-0 text-caption text-faint">
                  {upload.status === 'error'
                    ? '解析失败'
                    : upload.chars != null
                      ? `${upload.chars} 字`
                      : formatBytes(upload.size)}
                </span>
              </div>
            ))
          )}
        </section>
      </div>
    </div>
  );
}
