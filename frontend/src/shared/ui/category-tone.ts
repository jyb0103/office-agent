/**
 * 分类低饱和色板：技能库、知识库共用。
 *
 * 只做「识别」，不做「装饰」：每个分类一个语义色，色值全部走 tokens，
 * 浅色/深色主题自动切换。图标负责区分具体条目，颜色负责区分领域，
 * 两者不重复承担同一件事。
 */
export type AccentTone = 'brand' | 'ok' | 'warn' | 'accent' | 'neutral';

type ToneStyle = {
  /** 图标底板 */
  tile: string;
  /** 分类胶囊 */
  chip: string;
  /** 左侧细色条 / 状态点 */
  bar: string;
  /** 浅色底、文字色、描边：侧栏选中、轻量行状态用 */
  softBg: string;
  strongText: string;
  line: string;
  /** Badge 的 tone */
  badge: AccentTone;
};

export const TONE_STYLES: Record<AccentTone, ToneStyle> = {
  brand: {
    tile: 'border-brand-line bg-brand-soft text-brand-strong',
    chip: 'border-brand-line bg-brand-soft text-brand-strong',
    bar: 'bg-brand',
    softBg: 'bg-brand-soft',
    strongText: 'text-brand-strong',
    line: 'border-brand-line',
    badge: 'brand',
  },
  ok: {
    tile: 'border-ok-line bg-ok-soft text-ok',
    chip: 'border-ok-line bg-ok-soft text-ok',
    bar: 'bg-ok',
    softBg: 'bg-ok-soft',
    strongText: 'text-ok',
    line: 'border-ok-line',
    badge: 'ok',
  },
  warn: {
    tile: 'border-warn-line bg-warn-soft text-warn',
    chip: 'border-warn-line bg-warn-soft text-warn',
    bar: 'bg-warn',
    softBg: 'bg-warn-soft',
    strongText: 'text-warn',
    line: 'border-warn-line',
    badge: 'warn',
  },
  accent: {
    tile: 'border-accent-line bg-accent-soft text-accent',
    chip: 'border-accent-line bg-accent-soft text-accent',
    bar: 'bg-accent',
    softBg: 'bg-accent-soft',
    strongText: 'text-accent',
    line: 'border-accent-line',
    badge: 'accent',
  },
  neutral: {
    tile: 'border-line bg-surface-sunken text-ink-soft',
    chip: 'border-line bg-surface-soft text-muted',
    bar: 'bg-line-strong',
    softBg: 'bg-surface-sunken',
    strongText: 'text-ink-soft',
    line: 'border-line',
    badge: 'neutral',
  },
};

/** 分类 → 语义色。未知分类落到 neutral，不随便分色。 */
export function toneForCategory(category: string | undefined): AccentTone {
  switch (category) {
    case '办公文档':
    case 'Word 排版':
    case '论文格式':
    case '论文模板':
      return 'brand';
    case '表格数据':
    case 'Excel 表格':
      return 'ok';
    case '会议协作':
    case 'PPT 演示':
      return 'warn';
    case '内容写作':
    case '校对与规范':
    case '公文与汇报':
      return 'accent';
    case '文件处理':
    case 'PDF 与扫描':
      return 'neutral';
    default:
      return 'neutral';
  }
}
