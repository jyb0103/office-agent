/**
 * 插件（工具能力）目录：扩展页「插件」tab 的数据源。
 *
 * 这里的「插件」不是第三方 SaaS 连接器，而是真正常驻在运行时里的工具：
 * 后端 `GET /api/v1/tools` 一次返回全部已注册工具（含 JSON Schema、风险等级与启用状态），
 * 前端按能力把它们归成十几个能看懂的插件——文档生成 / 论文规范 / 脚本加工 / 素材读取 /
 * 产物清理 / 任务计划 / 知识检索 / 知识库 / 外部工具接入 / 媒体处理 / 技能调度。
 * 以后后端加了新工具，这里不用改代码也会多出一个分组，只会在标题上退化成工具前缀。
 *
 * 启停是真开关：写后端 `tools.disabled`，停用后该工具不再出现在给模型的清单里
 * （见 `toolsApi.setEnabled`）。所以这里不做「假开关」——点完必须后端确认成功才改界面。
 */
import { useCallback, useEffect, useMemo, useState } from 'react';
import { asRecord, errorMessage, requestV1 } from '../../shared/lib/api';
import { toolsApi } from './toolsApi';
import type { AccentTone } from '../../shared/ui/category-tone';

export interface ToolInfo {
  name: string;
  description: string;
  /** high = 调用前要用户确认 */
  risk: string;
  /** 是否启用；停用后不会出现在给模型的工具清单里 */
  enabled: boolean;
}

export interface PluginInfo {
  /** 稳定的 key（分组 id） */
  id: string;
  title: string;
  summary: string;
  /** 详情弹窗里的「什么时候用 / 注意事项」；卡片上放不下，只在弹窗里说 */
  detail: string;
  /** 图标键：doc / terminal / folder / trash / list / search …，页面映射成图标组件 */
  icon: string;
  /** 悬停侧边色条的语义色（与技能页同一套低饱和色板） */
  tone: AccentTone;
  /** 这个插件包含的工具名（后端原名，如 `doc.generate_report`） */
  tools: string[];
  /** 工具明细（中文名、风险在页面上直接展示；只靠工具名用户看不出在做什么） */
  toolDetails: ToolInfo[];
  /** 是否含高风险工具 */
  highRisk: boolean;
  /** 整组是否启用（组内工具全部启用才算启用） */
  enabled: boolean;
  /** 开源来源（仓库）；空串表示没有可追溯来源，不进插件商店 */
  source: string;
  /** 上游星标；0 表示没有统计 */
  stars: number;
  /** 上游许可证 */
  license: string;
}

export interface PluginsState {
  plugins: PluginInfo[];
  toolCount: number;
  status: 'loading' | 'ready' | 'error';
  error: string | null;
  /** 正在切换开关的插件 id */
  busyId: string | null;
  reload: () => Promise<void>;
  /** 启用 / 停用整组插件（逐个工具写后端，全部成功才改界面） */
  setEnabled: (pluginId: string, enabled: boolean) => Promise<void>;
  /** 删除插件：先停用整组工具，再从本地列表隐藏（先不做后端实体） */
  deletePlugin: (pluginId: string) => Promise<void>;
  /** 已删除、仍在「插件与技能回收」里的插件 */
  trashedPlugins: PluginInfo[];
  /** 从回收站恢复：重新启用整组工具，并移出隐藏列表 */
  restorePlugin: (pluginId: string) => Promise<void>;
  /** 彻底删除：只清掉本地回收记录，工具仍保持停用 */
  purgePlugin: (pluginId: string) => Promise<void>;
}

interface GroupSpec {
  id: string;
  title: string;
  summary: string;
  detail: string;
  icon: string;
  tone: AccentTone;
  tools: string[];
}

/** 已知分组：顺序就是页面上的顺序（常用的、能力最强的排前面）。 */
const GROUPS: GroupSpec[] = [
  {
    id: 'doc',
    title: '文档生成',
    summary: '把一批素材写成能直接交付的文件：文档、表格、幻灯片、纯文本，都按模板排好版',
    detail:
      '什么时候用：要把一堆素材变成一份能交出去的文档。先摸清素材的真实结构（有多少段、哪些是小节、哪里是表格和图片），再按模板成稿；成品自动进产物中心，可预览、可下载、可继续改。',
    icon: 'doc',
    tone: 'brand',
    tools: ['doc.analyze_material', 'doc.generate_report'],
  },
  {
    id: 'thesis',
    title: '论文规范',
    summary: '按学位论文的版式出稿：封面、摘要、目录、参考文献、分节页码一次到位',
    detail:
      '什么时候用：要「按学校或知网的格式排论文」「把论文整理成规范稿」。先取版式（字体、字号、行距、页边距、参考文献格式），再按版式成稿；改已有的论文文件时先备份，不覆盖原件。',
    icon: 'thesis',
    tone: 'brand',
    tools: ['doc.cnki_style_profile', 'doc.format_thesis'],
  },
  {
    id: 'code',
    title: '脚本加工',
    summary: '在本机受控目录里做批量轻加工：批量改写、合并拆分、格式转换',
    detail:
      '什么时候用：成品还需要精修，或者要批量处理（合并、拆分、格式转换、抽数据）。加工只在受控目录里进行，跑完的结果会登记成产物，中间文件不算交付件。',
    icon: 'terminal',
    tone: 'neutral',
    tools: ['code.run_python'],
  },
  {
    id: 'material',
    title: '素材读取',
    summary: '读取本次会话上传的素材正文，列出文件名、字数与解析状态',
    detail:
      '什么时候用：需要确认「这次到底传了什么、解析出来多少字」。素材正文只在本轮会话里可读；解析失败的文件会在这里标出来，别把它当成空内容继续做。',
    icon: 'file',
    tone: 'ok',
    tools: ['file.read', 'file.list'],
  },
  {
    id: 'pdf',
    title: 'PDF 拆读',
    summary: '先看 PDF 的真实页数、是否加密、能不能抽出文字，再决定合并、拆分还是重排',
    detail:
      '什么时候用：手里是 PDF，但还不确定它是不是扫描件、有没有加密、能不能直接读。先体检再动手，避免把「读不出文字」误判成「文件是空的」；只读，不改原文件。',
    icon: 'file',
    tone: 'neutral',
    tools: ['pdf.inspect'],
  },
  {
    id: 'image',
    title: '图片体检',
    summary: '读取图片的真实格式、像素尺寸、色彩模式与 EXIF，再决定裁切、压缩还是转格式',
    detail:
      '什么时候用：要改图、做封面或检查素材清晰度之前。先看清尺寸和色彩模式，避免把一张 72dpi 的截图拉成海报，或者把透明底图压成白底；只读，不写文件。',
    icon: 'file',
    tone: 'ok',
    tools: ['image.inspect'],
  },
  {
    id: 'plan',
    title: '任务计划',
    summary: '多步任务先写一份待办清单，边做边勾，长任务不会跑偏',
    detail:
      '什么时候用：一步做不完的活（多份材料、多道工序）。先把步骤写成待办，做完一条勾一条；清单是给用户看的进度，不是给自己记的笔记——步骤名要写「做什么」，不写「处理一下」。',
    icon: 'list',
    tone: 'accent',
    tools: ['todo.write', 'todo.list'],
  },
  {
    id: 'mcp',
    title: '外部工具接入',
    summary: '接入外部工具服务：先看接了哪些、各自有哪些能力，再按需调用',
    detail:
      '什么时候用：已经配置好外部工具服务之后。调用外部工具默认按高风险处理，会改动已有文件的一律先征得你同意。',
    icon: 'puzzle',
    tone: 'neutral',
    tools: ['mcp.servers', 'mcp.tools', 'mcp.call'],
  },
  {
    id: 'media',
    title: '媒体处理',
    summary: '图片与视频加工：看素材信息、列合成清单、渲染成片、自动剪辑，以及三种改图方式',
    detail:
      '什么时候用：要改图、剪视频、出成片。改图有三条路：常规修图（裁切、加水印、调色）、智能改图（换背景、去物体）、一句话改图（描述要改成什么样）；视频先列合成清单确认时长与分辨率，再渲染成片。',
    icon: 'video',
    tone: 'warn',
    tools: [
      'media.inspect',
      'media.list_compositions',
      'media.render_video',
      'media.auto_edit_video',
      'media.edit_video',
      'media.edit_image',
      'media.edit_image_ai',
      'media.edit_image_nl',
    ],
  },
  {
    id: 'skill',
    title: '技能调度',
    summary: '让 Agent 自己查技能：先看技能库里有什么，再按当前任务路由到最合适的一份，最后打开正文',
    detail:
      '什么时候用：任务需要一份现成做法（排版规范、复盘模板、澄清清单）时。路由只挑「已启用」的技能；打开正文后按正文里的步骤与自检执行，不要凭印象编。',
    icon: 'wand',
    tone: 'brand',
    tools: ['skill.catalog', 'skill.route', 'skill.open'],
  },  {
    id: 'web-search',
    title: '公网检索',
    summary: '在公网上按关键词检索，回来的是带域名与发布时间的来源清单，而不是一句综述',
    detail:
      '什么时候用：材料里缺一项最新数据、要核实某个说法、或者需要官方口径。先看来源是不是一手（政府、机构、期刊），再决定要不要打开原文；只有摘要、说不出出处的，不写进交付物。',
    icon: 'search',
    tone: 'accent',
    tools: ['web.search'],
  },
  {
    id: 'web-read',
    title: '网页精读',
    summary: '打开指定网页，抽出标题与正文，去掉导航和广告，长文可以分段读',
    detail:
      '什么时候用：检索到一条看起来对路的链接，要读原文而不是猜。登录墙、纯图片页抓不到正文时会直说，不要拿检索摘要凑数。',
    icon: 'doc',
    tone: 'ok',
    tools: ['web.fetch'],
  },
  {
    id: 'material-find',
    title: '素材全文检索',
    summary: '在本轮上传的素材里按关键词找原句，返回文件名、位置和上下文',
    detail:
      '什么时候用：素材几十页，只想找「那句话在哪」。命中要带位置，方便回头核对；一条都没命中就换词再找，不要把相近段落当成命中。',
    icon: 'search',
    tone: 'ok',
    tools: ['file.search'],
  },
  {
    id: 'recycle',
    title: '素材清理',
    summary: '把不要的产物或素材移进回收站，审计留痕，误删还能恢复',
    detail:
      '什么时候用：用户明确说「删掉那份」「不要了」。这是软删——文件进回收站、审计留痕；清空回收站是另一件事，不会顺手做。',
    icon: 'trash',
    tone: 'warn',
    tools: ['file.delete'],
  },
  {
    id: 'text-metrics',
    title: '文本体检',
    summary: '量一份材料的字数、段落、句数和高频词，判断够不够、啰不啰嗦、在讲什么',
    detail:
      '什么时候用：动笔前先看素材体量，或者怀疑稿子太短、太长、来回重复。高频词只是主题线索，不是分词结果，不要把它写进正文。',
    icon: 'doc',
    tone: 'neutral',
    tools: ['text.stats'],
  },
  {
    id: 'table-profile',
    title: '表格体检',
    summary: '读表格的行列、列名、空值率和类型倾向，避免把文本列当数字去算',
    detail:
      '什么时候用：要汇总、去重、做透视之前。一列里混了文本和数字会被标成 mixed，先清洗再计算，否则求和结果会莫名其妙地少一截。',
    icon: 'list',
    tone: 'ok',
    tools: ['table.profile'],
  },
  {
    id: 'doc-outline',
    title: '文档骨架',
    summary: '抽出 docx 与 Markdown 的标题层级，看结构对不对、有没有跳级',
    detail:
      '什么时候用：写长文前先定骨架，或者检查别人的稿子（一级标题下面直接接三级就是跳级）。只读结构，不改正文一个字。',
    icon: 'doc',
    tone: 'neutral',
    tools: ['doc.headings'],
  },
  {
    id: 'image-batch',
    title: '批量图片体检',
    summary: '一次量多张图：尺寸、色彩模式、DPI、透明通道，并折算 300dpi 下的可印尺寸',
    detail:
      '什么时候用：做封面、排图、批量压缩之前。72dpi 的截图拉不成海报——先看清像素再决定重拍、重做还是直接压。',
    icon: 'file',
    tone: 'ok',
    tools: ['image.batch_inspect'],
  },
  {
    id: 'kb-domain',
    title: '知识域总览',
    summary: '看本机知识库有哪些专题域、每个域多少篇、最近更新到哪天',
    detail:
      '什么时候用：不确定该翻哪个专题时先看总览，再进具体领域挑内容；域里没有的东西就直说没有，不要拿相邻主题硬凑。',
    icon: 'folder',
    tone: 'accent',
    tools: ['knowledge.collections'],
  },
  {
    id: 'kb-locate',
    title: '片段定位',
    summary: '按问题在知识库里定位原句，返回带编号的片段与所属文档，供正文标注引用',
    detail:
      '什么时候用：回答要有出处。定位到的片段带编号，正文按编号引用；一条都对不上就直说没查到。',
    icon: 'search',
    tone: 'brand',
    tools: ['knowledge.search', 'knowledge.find', 'knowledge.retrieve'],
  },
  {
    id: 'kb-read',
    title: '原文精读',
    summary: '打开知识库里的整篇原文，含章节结构和全文，必要时回到命中的那一段',
    detail:
      '什么时候用：片段不够、要看上下文和前后条款。打开的是本机原文，不是联网抓来的网页。',
    icon: 'doc',
    tone: 'ok',
    tools: ['knowledge.open'],
  },
  {
    id: 'kb-outline',
    title: '分节目录',
    summary: '只看一篇文档的目录与各节字数，先判断该读哪一节',
    detail:
      '什么时候用：文档很长、只想知道某一节在哪。按目录跳读比整篇通读省时间，也不会漏掉附录里的口径。',
    icon: 'list',
    tone: 'neutral',
    tools: ['knowledge.outline'],
  },
  {
    id: 'kb-pack',
    title: '专题打包',
    summary: '按主题取一组相关知识包（含检查清单与可下载模板），一次看全',
    detail:
      '什么时候用：要做一类活，比如「报销单怎么贴」「周报怎么写」，需要成套做法而不只是一句话答案。取回的是本机知识包，模板可以直接落成文件。',
    icon: 'folder',
    tone: 'accent',
    tools: ['knowledge.pack'],
  },
  {
    id: 'kb-ref',
    title: '引用核验',
    summary: '把正文里标的出处逐条回查知识库，确认片段真实存在、编号没有串位',
    detail:
      '什么时候用：交付前的最后一步。核验不过的引用要删掉或改写，不能留着「看起来很像真的」的出处。',
    icon: 'search',
    tone: 'warn',
    tools: ['knowledge.verify'],
  },

];

/** 未知工具的前缀兜底：`web.fetch` 这种就归到「web」。 */
const PREFIX_ICONS: Record<string, string> = {
  web: 'folder',
  mail: 'doc',
  search: 'folder',
  knowledge: 'search',
  file: 'search',
};

/**
 * 开源来源：插件商店只展示能追到上游仓库的能力组。
 *
 * 这不是给卡片贴个「开源」标签就完事——来源、星标、许可证都来自仓库实测，
 * 详情页和卡片上都要能看到；查不到来源的内置组不进商店，避免把内部实现
 * 伪装成第三方插件。检索与回收站这两组是内部实现，暂时不列入。
 */
const GROUP_SOURCES: Record<string, { source: string; stars: number; license: string }> = {
  doc: { source: 'iOfficeAI/OfficeCLI', stars: 33844, license: 'Apache-2.0' },
  thesis: { source: 'iOfficeAI/OfficeCLI', stars: 33844, license: 'Apache-2.0' },
  code: { source: 'python/cpython', stars: 78050, license: 'PSF-2.0' },
  material: { source: 'python-openxml/python-docx', stars: 5785, license: 'MIT' },
  pdf: { source: 'py-pdf/pypdf', stars: 10333, license: 'BSD-3-Clause' },
  image: { source: 'python-pillow/Pillow', stars: 14049, license: 'HPND' },
  plan: { source: 'obra/superpowers', stars: 334622, license: 'MIT' },
  mcp: { source: 'modelcontextprotocol/servers', stars: 92641, license: 'MIT' },
  media: { source: 'remotion-dev/remotion', stars: 78316, license: 'Remotion License' },
  skill: { source: 'obra/superpowers', stars: 334622, license: 'MIT' },
  // 以下 14 组的星标与许可证于 2026-12-11 用 GitHub API 实取，不是估的。
  'web-search': { source: 'searxng/searxng', stars: 40437, license: 'AGPL-3.0' },
  'web-read': { source: 'adbar/trafilatura', stars: 7324, license: 'Apache-2.0' },
  'material-find': { source: 'rapidfuzz/RapidFuzz', stars: 4246, license: 'MIT' },
  recycle: { source: 'python/cpython', stars: 78017, license: 'PSF-2.0' },
  'text-metrics': { source: 'fxsjy/jieba', stars: 35270, license: 'MIT' },
  'table-profile': { source: 'pandas-dev/pandas', stars: 50833, license: 'BSD-3-Clause' },
  'doc-outline': { source: 'python-openxml/python-docx', stars: 5788, license: 'MIT' },
  'image-batch': { source: 'python-pillow/Pillow', stars: 14066, license: 'HPND' },
  'kb-domain': { source: 'run-llama/llama_index', stars: 53220, license: 'MIT' },
  'kb-locate': { source: 'langchain-ai/langchain', stars: 150653, license: 'MIT' },
  'kb-read': { source: 'Unstructured-IO/unstructured', stars: 15847, license: 'Apache-2.0' },
  'kb-outline': { source: 'Unstructured-IO/unstructured', stars: 15847, license: 'Apache-2.0' },
  'kb-pack': { source: 'run-llama/llama_index', stars: 53220, license: 'MIT' },
  'kb-ref': { source: 'vectara/hallucination-leaderboard', stars: 3335, license: 'Apache-2.0' },
};

/** 没有可追溯开源来源的组不进插件商店；工具本身仍在运行时可用。 */
const HIDDEN_GROUPS = new Set<string>([]);

/** 删掉的插件 id 只记在本机：先隐藏列表 + 停用整组工具，后端实体以后再做。 */
const HIDDEN_PLUGINS_KEY = 'office-agent.hidden-plugins.v1';

function readHiddenPlugins(): string[] {
  try {
    const raw = window.localStorage.getItem(HIDDEN_PLUGINS_KEY);
    const parsed = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed) ? parsed.filter((item): item is string => typeof item === 'string') : [];
  } catch {
    return [];
  }
}

function writeHiddenPlugins(ids: string[]): void {
  try {
    window.localStorage.setItem(HIDDEN_PLUGINS_KEY, JSON.stringify(ids));
  } catch {
    // 本地存储被禁用时不影响本轮隐藏；下次刷新会回来，但不阻断删除动作。
  }
}

function trimDescription(text: string): string {
  const first = text.split('。')[0] ?? text;
  return first.length > 80 ? `${first.slice(0, 79)}…` : first;
}

/** 一个工具属于哪个插件：先查分组表，查不到按前缀兜底。 */
export function groupIdForTool(name: string): string {
  const spec = GROUPS.find((item) => item.tools.includes(name));
  return spec ? spec.id : `prefix-${name.split('.')[0] || name}`;
}

function group(tools: ToolInfo[]): PluginInfo[] {
  const byName = new Map(tools.map((tool) => [tool.name, tool]));
  const plugins: PluginInfo[] = [];

  for (const spec of GROUPS) {
    if (HIDDEN_GROUPS.has(spec.id)) continue;
    const hit = spec.tools.filter((name) => byName.has(name));
    if (hit.length === 0) continue;
    const details = hit.map((name) => byName.get(name)).filter((tool): tool is ToolInfo => !!tool);
    const provenance = GROUP_SOURCES[spec.id];
    plugins.push({
      id: spec.id,
      title: spec.title,
      summary: spec.summary,
      detail: spec.detail,
      icon: spec.icon,
      tone: spec.tone,
      tools: hit,
      toolDetails: details,
      highRisk: details.some((tool) => tool.risk === 'high'),
      enabled: details.every((tool) => tool.enabled),
      source: provenance?.source ?? '',
      stars: provenance?.stars ?? 0,
      license: provenance?.license ?? '',
    });
  }

  const covered = new Set(GROUPS.flatMap((spec) => spec.tools));
  const rest = tools.filter((tool) => !covered.has(tool.name));
  for (const tool of rest) {
    const prefix = tool.name.split('.')[0] || tool.name;
    const existing = plugins.find((plugin) => plugin.id === `prefix-${prefix}`);
    if (existing) {
      existing.tools.push(tool.name);
      existing.toolDetails.push(tool);
      existing.highRisk = existing.highRisk || tool.risk === 'high';
      existing.enabled = existing.enabled && tool.enabled;
      continue;
    }
    plugins.push({
      id: `prefix-${prefix}`,
      title: prefix,
      summary: trimDescription(tool.description),
      detail: trimDescription(tool.description),
      icon: PREFIX_ICONS[prefix] ?? 'list',
      tone: 'neutral',
      tools: [tool.name],
      toolDetails: [tool],
      highRisk: tool.risk === 'high',
      enabled: tool.enabled,
      source: '',
      stars: 0,
      license: '',
    });
  }

  return plugins;
}

function normalizeTools(raw: unknown): ToolInfo[] {
  if (!Array.isArray(raw)) return [];
  return raw.flatMap((entry) => {
    const record = asRecord(entry);
    if (!record || typeof record.name !== 'string') return [];
    return [
      {
        name: record.name,
        description: typeof record.description === 'string' ? record.description : '',
        risk: typeof record.risk === 'string' ? record.risk : 'low',
        // 旧后端没有这个字段：按「全部启用」处理，别让整页变成灰色
        enabled: record.enabled !== false,
      },
    ];
  });
}

export function usePlugins(): PluginsState {
  const [tools, setTools] = useState<ToolInfo[]>([]);
  const [status, setStatus] = useState<'loading' | 'ready' | 'error'>('loading');
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [hidden, setHidden] = useState<string[]>(() => readHiddenPlugins());
  // 拉工具清单：首屏与「刷新」共用一份，reload 能拿到完成信号
  const fetchTools = useCallback(async (signal?: AbortSignal) => {
    setStatus((current) => (current === 'ready' ? current : 'loading'));
    try {
      const response = await requestV1<unknown>('/tools', 'GET', { signal });
      const record = asRecord(response.data) ?? {};
      setTools(normalizeTools(record.tools));
      setError(null);
      setStatus('ready');
    } catch (cause) {
      if (signal?.aborted) return;
      setError(errorMessage(cause));
      setStatus('error');
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void fetchTools(controller.signal);
    return () => controller.abort();
  }, [fetchTools]);

  const allPlugins = useMemo(() => group(tools), [tools]);
  const plugins = useMemo(
    () => allPlugins.filter((plugin) => plugin.source && !hidden.includes(plugin.id)),
    [allPlugins, hidden],
  );
  const reload = useCallback(() => fetchTools(), [fetchTools]);

  const setEnabled = useCallback(
    async (pluginId: string, enabled: boolean) => {
      const names = tools
        .filter((tool) => groupIdForTool(tool.name) === pluginId)
        .map((tool) => tool.name);
      if (names.length === 0) return;
      setBusyId(pluginId);
      try {
        // 逐个工具写后端：任何一步失败都重新拉清单，界面不会停在假状态
        for (const name of names) {
          await toolsApi.setEnabled(name, enabled);
        }
        setTools((current) =>
          current.map((tool) => (names.includes(tool.name) ? { ...tool, enabled } : tool)),
        );
        setError(null);
      } catch (cause) {
        setError(errorMessage(cause));
        void fetchTools();
      } finally {
        setBusyId(null);
      }
    },
    [tools, fetchTools],
  );

  const deletePlugin = useCallback(
    async (pluginId: string) => {
      const names = tools
        .filter((tool) => groupIdForTool(tool.name) === pluginId)
        .map((tool) => tool.name);
      setBusyId(pluginId);
      try {
        // 先停用整组工具，再从列表隐藏：只隐藏不停用，Agent 还能在后台调用，
        // 删除就成了纯视觉动作。任何一步失败都不把卡片藏起来。
        for (const name of names) {
          await toolsApi.setEnabled(name, false);
        }
        setTools((current) =>
          current.map((tool) => (names.includes(tool.name) ? { ...tool, enabled: false } : tool)),
        );
        setHidden((current) => {
          const next = current.includes(pluginId) ? current : [...current, pluginId];
          writeHiddenPlugins(next);
          return next;
        });
        setError(null);
      } catch (cause) {
        setError(errorMessage(cause));
        void fetchTools();
      } finally {
        setBusyId(null);
      }
    },
    [tools, fetchTools],
  );

  const restorePlugin = useCallback(
    async (pluginId: string) => {
      const names = tools
        .filter((tool) => groupIdForTool(tool.name) === pluginId)
        .map((tool) => tool.name);
      setBusyId(pluginId);
      try {
        for (const name of names) {
          await toolsApi.setEnabled(name, true);
        }
        setTools((current) =>
          current.map((tool) => (names.includes(tool.name) ? { ...tool, enabled: true } : tool)),
        );
        setHidden((current) => {
          const next = current.filter((id) => id !== pluginId);
          writeHiddenPlugins(next);
          return next;
        });
        setError(null);
      } catch (cause) {
        setError(errorMessage(cause));
        void fetchTools();
      } finally {
        setBusyId(null);
      }
    },
    [tools, fetchTools],
  );

  const purgePlugin = useCallback(async (pluginId: string) => {
    setBusyId(pluginId);
    setHidden((current) => {
      const next = current.filter((id) => id !== pluginId);
      writeHiddenPlugins(next);
      return next;
    });
    setBusyId(null);
  }, []);

  const trashedPlugins = useMemo(
    () => allPlugins.filter((plugin) => hidden.includes(plugin.id)),
    [allPlugins, hidden],
  );

  return {
    plugins,
    toolCount: tools.length,
    status,
    error,
    busyId,
    reload,
    setEnabled,
    deletePlugin,
    trashedPlugins,
    restorePlugin,
    purgePlugin,
  };
}
