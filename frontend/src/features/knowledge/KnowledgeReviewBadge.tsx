import { reviewIssueText, reviewPresentation } from './reviewPresentation';
import type { KnowledgeReviewItem } from './contracts';

/**
 * 准入标记：把后端审查结论摆到页面上。
 *
 * 知识库开始从公开来源批量灌资料之后，「这份东西凭什么在库里」就成了读者
 * 会问的问题。判定在后端 knowledge_review.py，与灌入脚本共用同一份规则；
 * 这里只负责把结论讲清楚——颜色只用来表达状态（通过 / 提醒 / 不通过），
 * 不承担分类编码。
 */

/**
 * 单个知识包的准入徽标。
 *
 * 卡片上默认**不显示通过态**：整库都过审时，卡片上挂一圈「已过审」只是噪声；
 * 详情弹窗里则把通过态也说出来（showPass），因为读者正是来这里确认「这份能不能信」。
 */
export function KnowledgeReviewBadge({
  review,
  className = '',
  showPass = false,
  label,
}: {
  review?: KnowledgeReviewItem;
  className?: string;
  showPass?: boolean;
  /** 覆盖默认文案：卡片上写「审查未通过」更明确，弹窗里短标签就够 */
  label?: string;
}) {
  if (!review) return null;
  if (review.verdict === 'pass' && !showPass) return null;
  const presentation = reviewPresentation(review.verdict);
  const toneClass =
    presentation.tone === 'danger'
      ? 'border-danger-line bg-danger-soft text-danger'
      : presentation.tone === 'warn'
        ? 'border-warn-line bg-warn-soft text-warn'
        : 'border-ok-line bg-ok-soft text-ok';
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-chip border px-1.5 py-[1px] text-micro font-medium whitespace-nowrap ${toneClass} ${className}`}
      title={reviewIssueText(review) || presentation.summary}
    >
      {label ?? presentation.label}
    </span>
  );
}

/**
 * 整库准入概览：放在检索工具条上，一句话说清「这批内容过没过审」。
 *
 * 没有审查结果时（后端没开、还没回来）整块不渲染——
 * 宁可没有这个标记，也不能给一个假的「全部通过」。
 */
export function KnowledgeReviewSummary({ items }: { items: KnowledgeReviewItem[] }) {
  if (!items.length) return null;
  const failed = items.filter((item) => item.verdict === 'fail').length;
  const warned = items.filter((item) => item.verdict === 'warn').length;
  const tone = failed ? 'danger' : warned ? 'warn' : 'ok';
  const label = failed
    ? `准入审查 · ${failed} 项未通过`
    : warned
      ? `准入审查 · ${warned} 项有提醒`
      : '准入审查 · 全部通过';
  const className =
    tone === 'danger'
      ? 'border-danger-line bg-danger-soft text-danger'
      : tone === 'warn'
        ? 'border-warn-line bg-warn-soft text-warn'
        : 'border-ok-line bg-ok-soft text-ok';
  return (
    <span
      className={`content-in inline-flex items-center gap-1.5 rounded-full border px-2 py-[3px] text-micro font-medium ${className}`}
      title="库内内容在入库前都要过一遍审查：结构、章节成色、来源可核、内容不重、表述干净"
    >
      <span aria-hidden="true" className="h-1.5 w-1.5 rounded-full bg-current" />
      {label}
    </span>
  );
}
