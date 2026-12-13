import type { KnowledgeReviewItem, KnowledgeReviewVerdict } from './contracts';

/**
 * 准入结论的呈现规则：verdict → 语气、文案、说明。
 *
 * 单独放一个文件，是因为「规则」和「组件」要分开：
 * 混在一起时热更新会整页失效，规则也只能靠 import 组件才能用。
 */

/** 通过 / 提醒 / 不通过 → 徽标语气与文案。 */
const REVIEW_PRESENTATION: Record<
  KnowledgeReviewVerdict,
  { tone: 'ok' | 'warn' | 'danger'; label: string; summary: string }
> = {
  pass: {
    tone: 'ok',
    label: '已过审',
    summary: '结构、章节、来源、重复度与表述均已核对',
  },
  warn: {
    tone: 'warn',
    label: '有提醒',
    summary: '有可接受的小瑕疵，已记录',
  },
  fail: {
    tone: 'danger',
    label: '未通过',
    summary: '有硬伤，不应入库',
  },
};

export function reviewPresentation(verdict: KnowledgeReviewVerdict) {
  return REVIEW_PRESENTATION[verdict] ?? REVIEW_PRESENTATION.fail;
}

/** 审查问题拼成一句话：详情弹窗里直接给读者看，不用点开别处。 */
export function reviewIssueText(review: KnowledgeReviewItem): string {
  if (!review.issues.length) return '';
  return review.issues.map((issue) => issue.message).join('；');
}
