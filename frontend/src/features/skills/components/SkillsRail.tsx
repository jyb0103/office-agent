/** 左栏技能摘要：一行说清「启用了几个 / 占多少提示词」，点「管理」进技能页。 */
import { Link } from 'react-router-dom';
import { IconChevronRight, IconSparkle } from '../../../shared/ui/Icons';
import { SectionLabel } from '../../../shared/ui/primitives';
import type { SkillSummary } from '../useSkillSummary';

export function SkillsRail({ summary }: { summary: SkillSummary }) {
  const detail =
    summary.status === 'loading'
      ? '正在读取…'
      : summary.status === 'error'
        ? '读不到技能列表'
        : summary.total === 0
          ? '还没有安装技能'
          : `${summary.enabled} / ${summary.total} 启用 · 提示词 ${summary.promptChars} 字`;

  return (
    <section className="shrink-0 border-t border-line px-3 py-2" aria-label="技能">
      <div className="flex items-center justify-between">
        <SectionLabel>技能</SectionLabel>
        <Link
          to="/skills"
          className="flex items-center gap-0.5 rounded-chip px-1 py-0.5 text-caption text-muted transition-colors hover:bg-surface-hover hover:text-ink"
        >
          管理
          <IconChevronRight size={11} />
        </Link>
      </div>
      <Link
        to="/skills"
        className="mt-1 flex items-center gap-1.5 rounded-control px-1.5 py-1 text-caption text-ink-soft transition-colors hover:bg-surface-hover hover:text-ink"
      >
        <IconSparkle size={12} className="shrink-0 text-brand" />
        <span className="min-w-0 flex-1 truncate">{detail}</span>
      </Link>
    </section>
  );
}
