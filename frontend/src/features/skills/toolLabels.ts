/**
 * 工具名的中文短标签：卡片与详情弹窗共用。
 *
 * 工具名是 `group.verb` 这种内部标识（`doc.cnki_style_profile`），直接摆在界面上
 * 用户读不出它在做什么；这里给全部已注册工具配一个中文短名，新增工具时补一行即可，
 * 没登记的仍回落到动词段（`name.split('.').pop()`）。
 */
export const TOOL_LABELS: Record<string, string> = {
  // 文档生成
  'doc.analyze_material': '解析素材',
  'doc.generate_report': '生成文档',
  // 论文规范
  'doc.cnki_style_profile': '知网版式档案',
  'doc.format_thesis': '论文排版成稿',
  // 脚本加工
  'code.run_python': '运行脚本',
  // 素材读取
  'file.read': '读取文件',
  'file.list': '列出文件',
  // 产物清理
  'file.delete': '删除文件',
  // 任务计划
  'todo.write': '写待办',
  'todo.list': '看待办',
  // 知识检索 / 片段定位
  'file.search': '检索素材',
  'knowledge.search': '知识库全文检索',
  // 知识库
  'knowledge.collections': '知识库清单',
  'knowledge.find': '定位片段',
  'knowledge.open': '打开原文',
  'knowledge.outline': '读目录',
  'knowledge.retrieve': '检索装配',
  'knowledge.pack': '取知识包',
  'knowledge.verify': '核对引用',
  // 文本体检
  'text.stats': '统计文本',
  // 表格体检
  'table.profile': '表格结构',
  // 文档骨架
  'doc.headings': '抽取标题',
  // 图片批量体检
  'image.batch_inspect': '批量查看图片',
  // 外部工具接入（MCP）
  'mcp.servers': '已接服务',
  'mcp.tools': '外部工具清单',
  'mcp.call': '调用外部工具',
  // 公开网页
  'web.search': '搜索网页',
  'web.fetch': '读取网页',
  // 媒体处理
  'media.inspect': '查看素材信息',
  'media.list_compositions': '合成清单',
  'media.render_video': '渲染视频',
  'media.auto_edit_video': '自动剪辑',
  'media.edit_video': '编辑视频',
  'media.edit_image': '编辑图片',
  'media.edit_image_ai': '智能改图',
  'media.edit_image_nl': '一句话改图',
  // 技能调度
  'skill.catalog': '技能库清单',
  'skill.route': '技能路由',
  'skill.open': '打开技能',
};

export function toolLabel(name: string): string {
  return TOOL_LABELS[name] ?? name.split('.').pop() ?? name;
}

/** 风险等级的中文说法：卡片与详情里统一用这一套。 */
export function riskLabel(risk: string): string {
  return risk === 'high' ? '高风险 · 执行前需确认' : '低风险 · 直接执行';
}
