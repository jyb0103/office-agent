import { IconFile, IconShield, IconSparkle } from '../../../shared/ui/Icons';
import { Badge, IconButton } from '../../../shared/ui/primitives';
import { ArtifactCard } from '../../artifacts';
import type { ArtifactItem } from '../state/workbench';

/**
 * 右栏：只放产物。
 *
 * 审批已经搬进对话流（谁在等你、批什么、按钮在哪，都在消息旁边，
 * 不用在对话与右栏之间来回看）。右栏就专心做「这次跑出来哪些文件」，
 * 与顶栏的「审计用量」互不打扰——一个是产物、一个是运行记录，各自一块。
 */
export function RightPanel({
  artifacts,
  canAudit,
  onOpenAudit,
}: {
  artifacts: ArtifactItem[];
  /** 有可审计的运行时才给入口（没有就灰掉，避免点了没反应）。 */
  canAudit: boolean;
  onOpenAudit: () => void;
}) {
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

      {/* 分区标题：与「审计用量」抽屉分工写清楚，避免用户以为产物就是全部记录 */}
      <div className="flex shrink-0 items-center gap-1.5 px-4 pt-2.5 pb-1.5 text-caption text-faint">
        <IconSparkle size={11} className="shrink-0" />
        <span>生成的文件按时间倒序排列，点卡片可预览</span>
      </div>

      <div className="flex min-h-0 flex-1 flex-col gap-2 overflow-y-auto overscroll-contain px-2.5 pb-2.5 [&>*]:shrink-0">
        {artifacts.length === 0 ? (
          <div className="flex min-h-[7rem] flex-1 flex-col items-center justify-center rounded-control border border-dashed border-line px-3 py-4 text-center transition-colors duration-150 hover:border-line-strong hover:bg-surface-hover">
            <div className="text-caption font-medium text-muted">暂无产物</div>
            <div className="mt-0.5 text-caption text-faint">文档生成完成后会出现在这里</div>
          </div>
        ) : (
          artifacts.map((artifact) => (
            <ArtifactCard key={artifact.artifact_id} artifact={artifact} />
          ))
        )}
      </div>
    </div>
  );
}
