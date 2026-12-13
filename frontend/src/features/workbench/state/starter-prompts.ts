/**
 * 首页三张「常用提示词」卡：默认值、自动起名、落盘。
 *
 * 只存本机 localStorage：这是用户自己的起步入口，不涉及会话数据，
 * 也没必要为三张卡片开后端配置接口。
 */

export type StarterId = 'weekly' | 'meeting' | 'contract';

export interface StarterPrompt {
  id: StarterId;
  title: string;
  desc: string;
  prompt: string;
}

export const STARTER_STORAGE_KEY = 'oa:starter-prompts';

export const DEFAULT_STARTERS: readonly StarterPrompt[] = [
  {
    id: 'weekly',
    title: '整理成周报',
    desc: '进展、风险、下周计划',
    prompt:
      '把上传材料整理成一份可直接提交的周报：\n1）开头用一句话概括本周整体进展；\n2）按“已完成 / 进行中 / 风险与阻塞 / 下周计划”分组，逐项写清结果、关键数据和负责人；\n3）只写素材里有依据的内容，缺失处标“待补充”，不要编造；\n4）全文约 600 字，结论先行，结尾列 3 条下周优先事项。',
  },
  {
    id: 'meeting',
    title: '会议纪要转待办',
    desc: '决议、待办、负责人',
    prompt:
      '把会议记录整理成一份可直接执行的会议纪要：\n1）开头写会议主题、时间、参会人和一句话结论；\n2）分“已决议 / 待办 / 待确认”三栏，待办逐条写清事项、负责人、截止时间和交付物，缺失信息标“待补充”；\n3）保留关键分歧和风险，不要把讨论过程写成流水账；\n4）末尾用表格汇总待办，按截止时间排序。',
  },
  {
    id: 'contract',
    title: '合同要点与风险',
    desc: '付款、违约、期限与风险',
    prompt:
      '审阅这份合同，输出一份可直接核对的要点与风险清单：\n1）用 5 条以内概括合同标的、金额、付款节点、履行期限和双方核心义务；\n2）按“付款 / 交付与验收 / 违约责任 / 解除与争议解决”分组，逐条引用原文位置并说明风险；\n3）每条标注高/中/低风险和建议修改动作，原文没有依据的不要推测；\n4）最后列出签署前必须确认的 3 件事。',
  },
] as const;

/** 自动识别标题：只做常见办公类型的关键词归并，认不出就取提示词开头。 */
const TITLE_RULES: { pattern: RegExp; title: string }[] = [
  { pattern: /(翻译|译成|英文|英语)/i, title: '翻译并润色' },
  { pattern: /(合同|协议|条款|违约|甲方|乙方)/, title: '合同要点与风险' },
  { pattern: /(会议|纪要|参会|决议)/, title: '会议纪要转待办' },
  { pattern: /(周报|周汇报|本周工作)/, title: '整理成周报' },
  { pattern: /(PPT|幻灯片|演示文稿)/i, title: '整理成 PPT 大纲' },
  { pattern: /(简历|求职|面试)/, title: '简历优化' },
  { pattern: /(Excel|表格|数据透视|统计)/i, title: '表格数据分析' },
  { pattern: /(邮件|回信|回复客户)/, title: '起草邮件' },
  { pattern: /(方案|策划|计划书)/, title: '整理成方案' },
  { pattern: /(报告|总结|汇报)/, title: '整理成报告' },
  { pattern: /(校对|错别字|润色)/, title: '校对与润色' },
  { pattern: /(论文|文献|综述)/, title: '文献整理' },
];

/** 常见类型的卡片说明；认不出类型时退回提示词的第一句。 */
const DESC_BY_TITLE: Record<string, string> = {
  翻译并润色: '术语准确，语气自然',
  合同要点与风险: '付款、违约、期限与风险',
  会议纪要转待办: '决议、待办、负责人',
  整理成周报: '进展、风险、下周计划',
  '整理成 PPT 大纲': '页序、要点、讲稿提示',
  简历优化: '岗位匹配，量化成果',
  表格数据分析: '指标、异常、结论',
  起草邮件: '收件人、目的、行动',
  整理成方案: '目标、路径、分工',
  整理成报告: '结论先行，结构清楚',
  校对与润色: '错漏、语病、格式',
  文献整理: '主题、方法、结论',
};

export function cloneDefaultStarters(): StarterPrompt[] {
  return DEFAULT_STARTERS.map((item) => ({ ...item }));
}

export function inferStarterTitle(prompt: string): string {
  for (const rule of TITLE_RULES) {
    if (rule.pattern.test(prompt)) return rule.title;
  }

  const firstClause =
    prompt
      .replace(/\s+/g, ' ')
      .replace(/^(请|帮我|帮忙|把|将|根据|基于|读|审阅|整理|生成|写|做)\s*/u, '')
      .split(/[。；;，,：:\n]/u)[0]
      ?.trim() ?? '';
  const title = firstClause.replace(/[的了]\s*$/u, '').slice(0, 10).trim();
  return title || '自定义提示词';
}

export function inferStarterDesc(prompt: string): string {
  const title = inferStarterTitle(prompt);
  const known = DESC_BY_TITLE[title];
  if (known) return known;

  const firstClause = prompt.replace(/\s+/g, ' ').trim().split(/[。；;\n]/u)[0]?.trim() ?? '';
  if (!firstClause) return '自定义常用提示词';
  return firstClause.length > 26 ? `${firstClause.slice(0, 26)}…` : firstClause;
}

export function loadStarterPrompts(): StarterPrompt[] {
  try {
    const raw = window.localStorage.getItem(STARTER_STORAGE_KEY);
    if (!raw) return cloneDefaultStarters();
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed) || parsed.length !== DEFAULT_STARTERS.length) {
      return cloneDefaultStarters();
    }
    return DEFAULT_STARTERS.map((fallback, index) => {
      const candidate = parsed[index] as Partial<StarterPrompt> | undefined;
      const prompt = typeof candidate?.prompt === 'string' ? candidate.prompt.trim() : '';
      if (!prompt) return { ...fallback };
      return {
        id: fallback.id,
        title:
          typeof candidate?.title === 'string' && candidate.title.trim()
            ? candidate.title.trim()
            : inferStarterTitle(prompt),
        desc:
          typeof candidate?.desc === 'string' && candidate.desc.trim()
            ? candidate.desc.trim()
            : inferStarterDesc(prompt),
        prompt,
      };
    });
  } catch {
    return cloneDefaultStarters();
  }
}

export function persistStarterPrompts(starters: StarterPrompt[]): void {
  try {
    window.localStorage.setItem(STARTER_STORAGE_KEY, JSON.stringify(starters));
  } catch {
    // 隐私模式 / 存储被禁用：只影响下次打开，当前页面仍可正常用
  }
}
