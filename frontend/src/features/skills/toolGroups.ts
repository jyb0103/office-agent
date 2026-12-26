/**
 * 能力分组（职责）：插件详情「能力清单」按用途把工具分堆，给每组一个中文小标题。
 *
 * 一个插件常常带 6–8 个工具，平铺成 8 张卡片就是一堵卡片墙，用户既看不出
 * 这些能力之间的从属关系，也找不到自己关心的那一类。这里按「读 / 写 / 查 / 加工」
 * 这类用途归堆，界面上用一枚胶囊标签当分隔，组内再用小标题 + 一句说明展开。
 *
 * 只做展示分组，不改后端注册的工具与启停；没登记的工具落到「其他能力」，
 * 新增工具时在表里补一行即可。
 */
export interface ToolGroupMeta {
  key: string;
  /** 分组小标题：两个字到四个字，能一眼看出这堆是干什么的 */
  label: string;
  /** 一句话说明这一组的用途，跟在标签后面，弱化成辅助文字 */
  blurb: string;
}

const OTHER_GROUP_META: ToolGroupMeta = {
  key: 'other',
  label: '其他能力',
  blurb: '还没归类的零散能力',
};

export const TOOL_GROUP_META: Record<string, ToolGroupMeta> = {
  read: { key: 'read', label: '读素材', blurb: '先把手上有什么看清楚，后面才谈得上加工' },
  build: { key: 'build', label: '出成稿', blurb: '按模板把内容落成能直接交付的文件' },
  style: { key: 'style', label: '版式规范', blurb: '决定成品长什么样的那套规矩' },
  process: { key: 'process', label: '加工转换', blurb: '在受控目录里做批量、重复的细活' },
  cleanup: { key: 'cleanup', label: '清理', blurb: '把不要的收走，记录留着还能找回' },
  plan: { key: 'plan', label: '任务计划', blurb: '多步任务先拆开，做一步勾一步' },
  search: { key: 'search', label: '查资料', blurb: '从素材或知识库里取回原文片段' },
  index: { key: 'index', label: '看目录', blurb: '先弄清有哪些、各是什么，再决定深入哪一处' },
  verify: { key: 'verify', label: '核对引用', blurb: '交付前把出处逐条对回原文' },
  connect: { key: 'connect', label: '接外部工具', blurb: '外部服务怎么接、有哪些能力、怎么调' },
  video: { key: 'video', label: '视频', blurb: '从合成清单到成片的一整条线' },
  image: { key: 'image', label: '图片', blurb: '三种改图方式，按需要挑一种' },
  dispatch: { key: 'dispatch', label: '技能调度', blurb: '由系统替你挑技能，不用自己翻目录' },
  other: OTHER_GROUP_META,
};

/** 工具名 → 分组。按用途归类，不按插件归属，跨插件同名能力落在同一组。 */
const TOOL_GROUP: Record<string, string> = {
  'doc.analyze_material': 'read',
  'doc.generate_report': 'build',
  'doc.cnki_style_profile': 'style',
  'doc.format_thesis': 'build',

  'code.run_python': 'process',

  'file.read': 'read',
  'file.list': 'read',
  'file.delete': 'cleanup',

  'todo.write': 'plan',
  'todo.list': 'plan',

  'file.search': 'search',
  'knowledge.search': 'search',
  'knowledge.find': 'search',
  'knowledge.open': 'search',
  'knowledge.retrieve': 'search',
  'knowledge.collections': 'index',
  'knowledge.outline': 'index',
  'knowledge.verify': 'verify',

  'mcp.servers': 'connect',
  'mcp.tools': 'connect',
  'mcp.call': 'connect',

  'media.inspect': 'read',
  'media.list_compositions': 'read',
  'media.render_video': 'video',
  'media.auto_edit_video': 'video',
  'media.edit_video': 'video',
  'media.edit_image': 'image',
  'media.edit_image_ai': 'image',
  'media.edit_image_nl': 'image',

  'skill.catalog': 'index',
  'skill.route': 'dispatch',
  'skill.open': 'dispatch',
};

export interface ToolGroup<T> {
  meta: ToolGroupMeta;
  tools: T[];
}

/** 按首次出现的顺序分组：插件自己排的工具顺序就是它想强调的顺序 */
export function groupTools<T extends { name: string }>(tools: T[]): ToolGroup<T>[] {
  const order: string[] = [];
  const buckets = new Map<string, T[]>();
  for (const tool of tools) {
    const key = TOOL_GROUP[tool.name] ?? 'other';
    if (!buckets.has(key)) {
      buckets.set(key, []);
      order.push(key);
    }
    buckets.get(key)?.push(tool);
  }
  return order.map((key) => ({
    meta: TOOL_GROUP_META[key] ?? OTHER_GROUP_META,
    tools: buckets.get(key) ?? [],
  }));
}
