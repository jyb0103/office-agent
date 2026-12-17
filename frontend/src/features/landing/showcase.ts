/**
 * 展示页的卡片数据。
 *
 * 这一版把「一张界面截图」换成了「一块自己会动的演示」：每张卡在 `kind` 上
 * 指向一个专门的组件（文件堆 / 多模态读数 / 分镜轨道 / 知识库检索 / 审计账本），
 * 这里只留文案与 id，视觉部分完全交给组件自己演。
 *
 * 文案里的数字是演示素材（跟进需求时用户确认过：不是真实用量），
 * 所以这里只描述「这一版展示页要讲什么」，不和 /api/v1/usage 之类的真实接口联动。
 */

export type BodyPart = string | { strong: string };

export interface StatItem {
  value: number;
  decimals?: number;
  prefix?: string;
  /** 单位后缀，比如百分号；别塞进 label，数字和单位要分开排版 */
  suffix?: string;
  label: string;
}

export type ShowcaseKind = 'docs' | 'multimodal' | 'video' | 'knowledge' | 'audit';

export interface Showcase {
  id: string;
  kind: ShowcaseKind;
  title: string;
  body: BodyPart[];
  /** 演示块顶部那行小字 */
  caption: string;
  stats?: StatItem[];
}

/** 导航锚点：每一项都真的能滚到某一段，不做点了没反应的装饰。 */
export const NAV_LINKS = [
  { id: 'capability', label: '能力' },
  { id: 'docs', label: '文件' },
  { id: 'knowledge', label: '知识库' },
  { id: 'audit', label: '审计' },
] as const;

export const SHOWCASES: readonly Showcase[] = [
  {
    id: 'docs',
    kind: 'docs',
    title: '一句话，四份能直接交的文件',
    body: [
      'Word、Excel、PPT、PDF 都能出，而且是真文件。产物仓库里按类型和会话分好，随时预览、随时下载。',
    ],
    caption: '产物仓库',
  },
  {
    id: 'multimodal',
    kind: 'multimodal',
    title: '图片、录音、文档，都能丢进来',
    body: [
      '一次能塞 20 MB 文档、200 MB 音视频。图片先读尺寸、主色和里面的字，录音转文字，文档抽段落——看懂了再动手。',
    ],
    caption: '素材解析',
  },
  {
    id: 'video',
    kind: 'video',
    title: '视频从脚本到成片',
    body: [
      '写脚本、拆分镜、渲染画面、压字幕，旁白可生成配音，首尾多余的静音自动剪。装好本机渲染运行时就能直接出片。',
    ],
    caption: '《太阳为什么东升西落》· 45s',
  },
  {
    id: 'knowledge',
    kind: 'knowledge',
    title: '知识库里存着你的规矩',
    body: [
      { strong: '122 个专题、370 个章节、125 份资料' },
      '，按 10 个领域分好。搜一个词就命中章节、来源和可下载清单，不用翻硬盘。',
    ],
    caption: '检索命中',
  },
  {
    id: 'audit',
    kind: 'audit',
    title: '花了多少，一笔一笔都有据',
    body: [
      '每次调用都留回执。近 30 天 ',
      { strong: '703 次请求、1872 万 token' },
      '，输入缓存命中 92.3%，平均一趟跑完只要 21.4 秒。',
    ],
    caption: '审计账本',
    stats: [
      { value: 5.99, decimals: 2, prefix: '¥', label: '30 天花费' },
      { value: 18727204, label: 'Token' },
      { value: 92.3, decimals: 1, suffix: '%', label: '缓存命中' },
    ],
  },
];

/** 首屏那句大标题与副标题；副标题是说明文字，字号必须明显小于标题。 */
export const HERO = {
  title: '说一句话，拿走一份成品文件',
  subtitle: '文档、表格、PPT、图片、视频、配音，都可在这台电脑上生成',
  primary: '立即体验',
  secondary: '看看它能做什么',
} as const;

/** 把 body 片段拼成纯文本：测试断言文案时不用啃 DOM。 */
export function bodyToText(parts: BodyPart[]): string {
  return parts.map((part) => (typeof part === 'string' ? part : part.strong)).join('');
}