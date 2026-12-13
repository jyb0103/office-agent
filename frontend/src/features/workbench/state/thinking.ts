/**
 * 「思路」与底层动作的对应关系。
 *
 * 运行事件是顺序流：一条微输出（micro）之后、下一条微输出之前发生的工具调用，
 * 就是这一步真正做的事。这里只做只读整理，不改事件本身，也不猜没有发生的动作。
 */
import { toolLabel } from '../../skills/toolLabels';
import type { TimelineItem } from './types';

/** 工具名 → 主对话里给人看的短动作。没登记的仍走统一短标签。 */
const ACTION_LABELS: Record<string, string> = {
  'file.list': '列出素材',
  'file.read': '读取正文',
  'file.search': '检索素材',
  'doc.analyze_material': '解析素材结构',
  'doc.generate_report': '写入文档',
  'doc.format_thesis': '排版论文',
  'doc.cnki_style_profile': '核对版式规范',
  'code.run_python': '运行脚本',
  'knowledge.search': '检索知识库',
  'knowledge.retrieve': '检索知识库',
  'knowledge.collections': '查看知识库',
  'knowledge.outline': '读取知识目录',
  'knowledge.find': '定位知识片段',
  'knowledge.open': '打开知识原文',
  'knowledge.verify': '核对知识引用',
  'skill.catalog': '查看技能库',
  'skill.route': '匹配技能',
  'skill.open': '打开技能',
  'todo.write': '更新执行计划',
  'mcp.call': '调用外部工具',
  // 公开网页：过程区当前动作和「思路」下方动作必须同一套文案，
  // 否则蓝框写「读取网页」、展开后写「搜索网页」，用户会以为两步对不上。
  'web.search': '搜索网页',
  'web.fetch': '读取网页',
};

function actionLabel(name: string): string {
  // 同一件事有两个写法：事件里既出现过 `code.run_python`，也出现过
  // `code_run_python`。统一按点号查表，查不到才退回工具自带的短标签——
  // 否则「运行脚本」会以 `↳ code_run_python` 这种接口名出现在思路下面。
  const dotted = name.replace(/_/g, '.');
  return ACTION_LABELS[dotted] ?? toolLabel(dotted);
}

/** 工具名 → 主对话里的短动作；过程区当前动作与「思路」下方动作共用一套文案。 */
export function toolActionLabel(name: string): string {
  return actionLabel(name);
}

/** 是否有登记过的人话短动作；没有时当前动作应退回工具摘要，别显示原始工具 id。 */
export function hasToolActionLabel(name: string): boolean {
  return ACTION_LABELS[name.replace(/_/g, '.')] != null;
}

/** 有量可报的动作把量带上（「搜索网页 · 3 个来源」），没量就只说动作。 */
function actionPhrase(name: string, output: unknown, calls: number): string {
  const label = actionLabel(name);
  if (name.replace(/_/g, '.') !== 'web.search') return label;
  // 一次检索报来源条数；连着搜了好几次时报「N 次」：几次的结果会互相重叠，
  // 把条数加起来会报出一个比真实来源多得多的数字。
  if (calls > 1) return `${label} · ${calls} 次`;
  const record = (output ?? {}) as Record<string, unknown>;
  const raw = record.total ?? (record.data as Record<string, unknown> | undefined)?.total;
  const total = typeof raw === 'number' ? raw : Number(raw);
  if (!Number.isFinite(total) || total < 2) return label;
  return `${label} · ${Math.round(total)} 个来源`;
}

/**
 * 把工具调用挂到它前面最近的一条微输出上。
 *
 * 同一微输出下同名动作只留一次；没有微输出时不做前置归并，避免把开跑前的
 * 工具硬塞给第一条思路。
 */
export function buildMicroActions(
  items: readonly TimelineItem[],
): Record<string, string[]> {
  const actions: Record<string, string[]> = {};
  // 每条思路下同一个工具调了几次：检索类要按次数报，不能重复成三行。
  const counts: Record<string, Record<string, number>> = {};
  let currentMicroId: string | null = null;

  for (const item of items) {
    if (item.kind === 'thinking' && item.thinking.kind === 'micro') {
      currentMicroId = item.id;
      actions[currentMicroId] = [];
      counts[currentMicroId] = {};
      continue;
    }
    if (item.kind !== 'tool' || currentMicroId === null) continue;

    const key = item.tool.tool.replace(/_/g, '.');
    const perMicro = (counts[currentMicroId] ??= {});
    const tally = (perMicro[key] = (perMicro[key] ?? 0) + 1);
    const label = actionPhrase(item.tool.tool, item.tool.output, tally);
    const list = (actions[currentMicroId] ??= []);
    const at = list.findIndex((entry) => entry.split(' · ')[0] === label.split(' · ')[0]);
    if (at >= 0) list[at] = label;
    else list.push(label);
  }

  return actions;
}
