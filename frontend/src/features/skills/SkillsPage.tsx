/**
 * 扩展页（/skills）：上面是「插件 / 技能」两个 tab，下面是同一套商店式列表。
 *
 * 两类东西的关系（页面上也要说清）：
 * - 插件 = 随应用发布的工具能力（文档生成、脚本加工、素材读取…），按能力分组，
 *   可以整组启用 / 停用（停用后这组工具不进给模型的清单）；卡片上把风险写出来，
 *   高风险工具动手前会过门控（会动已有文件才要明确授权）；
 * - 技能 = 可复用的做法包：技能库里的技能点「添加」才进 app/skills、才写进系统提示词，
 *   **添加前不占提示词**，所以技能变多也不会把上下文撑爆；
 * - 内置规范包 = 按本轮需求自动挑 1–2 段的专业规范，不常驻；入口放在顶部工具条上，
 *   点开在弹窗里读原文（目录 + 正文）；
 * - 技能 / 插件卡片都有「查看详细」：都是「左目录 + 右正文」的阅读器，左边只列框架
 *   （概览 / 适用场景 / 各节标题），点一条跳到右边对应段；正文只留用户能读懂的内容，
 *   代码与工具标识符不上界面。
 *
 * 布局取舍（用户反馈）：
 * - 两个 tab 一套排版：一行「分区标题 + 数量 + 右侧统计」，下面一片网格；
 * - 每页 12 个，底部翻页：技能再多也不把页面无限往下拉；
 * - 分类用低饱和语义色（蓝/绿/琥珀/紫/中性）区分领域，图标按技能名单独映射，
 *   不再让多个技能共用同一个灰图标；颜色只做识别，不把整张卡涂满；
 * - 不再单开「已添加」一片区域：已添加的就地变成「已添加 ✓」，省下一整块高度；
 * - 不做精选大卡：它比列表高出两倍，还只能截两行说明，跟插件页放在一起像两种风格；
 *   技能和插件都是「图标 + 标题 + 两行说明 + 右侧按钮」的条目，一排到底；
 * - 添加按钮自己说状态：点完直接变「已添加」，不再靠顶部横幅确认；
 * - 启用/停用、移除收成行内小图标（移除是软删，技能库里还能再加回来）。
 */
import { useCallback, useEffect, useMemo, useState } from 'react';
import { TONE_STYLES, toneForCategory } from '../../shared/ui/category-tone';
import type { AccentTone } from '../../shared/ui/category-tone';
import {
  IconBook,
  IconCheckCircle,
  IconClock,
  IconDoc,
  IconFile,
  IconFolder,
  IconGauge,
  IconInfo,
  IconList,
  IconMic,
  IconPuzzle,
  IconRefresh,
  IconSearch,
  IconSheet,
  IconShield,
  IconSlides,
  IconSparkle,
  IconSpinner,
  IconTerminal,
  IconText,
  IconTrash,
  IconVideo,
  IconWand,
  IconX,
} from '../../shared/ui/Icons';
import { Markdown } from '../../shared/ui/Markdown';
import { PageShell } from '../../shared/ui/PageShell';
import { useCountUp } from '../../shared/ui/useCountUp';
import {
  Button,
  CardError,
  CardLoading,
  IconButton,
  Modal,
  Tooltip,
} from '../../shared/ui/primitives';
import { promptPacksApi } from './api';
import { GithubImportDialog } from './components/GithubImportDialog';
import { ImportMenu } from './components/ImportMenu';
import { PluginDetailModal } from './components/PluginDetailModal';
import { SkillDetailModal } from './components/SkillDetailModal';
import { SkillImportGuide } from './components/SkillImportGuide';
import { toolLabel } from './toolLabels';
import { usePlugins } from './usePlugins';
import { useSkills } from './useSkills';
import type { CatalogSkill, PromptPack, SkillItem } from './api';
import type { PluginInfo } from './usePlugins';
import type { ReactNode } from 'react';

// 340px 起：1280 宽下排三列（和参考的商店列表一致），再窄自动降到两列/一列
// auto-rows-fr：所有行统一成最高那一行的高度——之前只有「行内」等高，
// 第一行 175、后面几行 183，一眼就看得出不齐（r47i 那张红蓝框指的就是这个）。
const GRID_CLASS = 'grid auto-rows-fr grid-cols-[repeat(auto-fill,minmax(340px,1fr))] gap-2.5';
const PAGE_SIZE = 12;

/** 星标只做量级展示：33,844 读成 33.8k，卡片上不铺一串数字。 */
function formatStars(stars: number): string {
  if (stars >= 10000) return `${(stars / 1000).toFixed(1)}k`;
  return stars.toLocaleString('en-US');
}

/** 图标键 → 图标组件（SKILL.md 里写 `icon: doc` 这种）。 */
const GLYPHS: Record<string, typeof IconFile> = {
  doc: IconFile,
  file: IconFile,
  sheet: IconSheet,
  slide: IconSlides,
  text: IconText,
  minutes: IconClock,
  retro: IconRefresh,
  shield: IconShield,
  book: IconBook,
  terminal: IconTerminal,
  folder: IconFolder,
  trash: IconTrash,
  list: IconList,
  puzzle: IconPuzzle,
  search: IconSearch,
  video: IconVideo,
  wand: IconWand,
  thesis: IconBook,
};

/**
 * 同名/同图标的技能在列表里会糊成一片：例如三个「需求澄清」都挂齿轮，
 * 两个「排版」都挂清单。这里按技能名做一次显式映射，图标先读名字，
 * 名字没登记才回落到 SKILL.md 的 icon 键。
 */
const SKILL_GLYPHS: Record<string, typeof IconFile> = {
  'audio-to-text': IconMic,
  'clarify-request': IconSearch,
  'clarify-request-2': IconSparkle,
  'clarify-vague-request': IconInfo,
  'data-brief': IconGauge,
  'doc-layout': IconDoc,
  'doc-qc': IconShield,
  'health-beauty-check': IconCheckCircle,
  'meeting-minutes': IconClock,
  'outline-first': IconBook,
  'ppt-layout': IconSlides,
  'project-retro': IconRefresh,
  'sheet-layout': IconSheet,
  'text-layout': IconText,
  ttt: IconList,
  'weekly-report': IconFile,
};

/** 工具名的中文短标签在 toolLabels.ts 里（卡片与详情弹窗共用）。 */
const ALL = '全部';
/** 分类的展示顺序：从「最常用」到「专项」，只看名字就能排 */
const CATEGORY_ORDER = ['办公文档', '表格数据', '会议协作', '内容写作', '文件处理'];

type StoreTab = 'plugins' | 'skills';

function Glyph({
  icon,
  skillName,
  category,
  tone,
  size = 'md',
}: {
  icon: string;
  skillName?: string;
  category?: string;
  /** 插件用分组语义色；不传就按分类取色 */
  tone?: AccentTone;
  size?: 'md' | 'lg';
}) {
  const GlyphIcon = (skillName ? SKILL_GLYPHS[skillName] : undefined) ?? GLYPHS[icon] ?? IconSparkle;
  const box = size === 'lg' ? 'h-12 w-12' : 'h-10 w-10';
  const glyphSize = size === 'lg' ? 22 : 18;
  const style = TONE_STYLES[tone ?? toneForCategory(category)];
  return (
    <span
      className={`grid shrink-0 place-items-center rounded-[10px] border transition-transform duration-200 group-hover:scale-[1.04] motion-reduce:transform-none ${box} ${style.tile}`}
    >
      <GlyphIcon size={glyphSize} />
    </span>
  );
}

/**
 * 卡片级长提示（触发词 / 工具清单）用的圆润气泡。
 *
 * 原来这里是原生 `title`：白底、直角、深色模式下背景色完全不跟主题走，
 * 鼠标一压就蹦出一块系统气泡。现在换成共享 Tooltip 的富提示 + panel 圆角（16px），
 * 底色走 --color-tooltip，浅色是纸白浮层、深色是半透明深灰，和按钮上那颗胶囊同一套。
 * 延迟 300ms：鼠标扫过整片网格时不会一路弹气泡；压到卡内按钮/子提示时自动让位。
 * 位置跟着光标落在右下方：按卡片居中定位时会从卡顶冒出来，正好盖住上面的搜索框。
 */
const CARD_TIP_GUARD = "button, a, [role='switch'], [data-tip]";

/**
 * 商店条目：图标 / 标题 + 右侧动作 / 两行说明 / 一行元信息 / 一行补充。
 *
 * 信息层比 v1 多一层，但不能靠加高整卡：元信息（分类、字数）和补充（触发词、
 * 工具清单）分两行，标题与说明仍固定高度，三列栅格才不会犬牙交错。
 *
 * 补充行用 mt-auto 钉在卡底：同一排里卡高由最高的那张决定，
 * 补充行（查看详细 + 开关）贴底后，一排卡的操作行就在同一水平线上，
 * 不会再出现「这张卡的操作在中间、那张在底下」的错位。
 */
function StoreRow({
  icon,
  skillName,
  category,
  tone,
  title,
  description,
  meta,
  footer,
  action,
  hint,
}: {
  icon: string;
  skillName?: string;
  category?: string;
  tone?: AccentTone;
  title: string;
  description: string;
  meta: ReactNode;
  footer?: ReactNode;
  action: ReactNode;
  hint?: string;
}) {
  const style = TONE_STYLES[tone ?? toneForCategory(category)];
  return (
    <Tooltip
      content={hint}
      delayMs={300}
      radius="panel"
      enabled={Boolean(hint)}
      suppressOn={CARD_TIP_GUARD}
      followPointer
      // 锚点要当网格项用：block + h-full，卡片才照旧撑满一整排的高度
      className="block h-full"
    >
      <article className="store-card card-lift content-in group relative flex h-full items-start gap-2.5 overflow-hidden rounded-[16px] border border-line bg-surface px-3.5 py-3.5">
        {/* 悬停时从左侧浮出一条分类色：像产物中心 hover 才露出的操作条，
            只做提示，不占任何布局宽度 */}
        <span
          aria-hidden="true"
          className={`pointer-events-none absolute inset-y-3 left-0 w-[2px] rounded-r-full opacity-0 transition-opacity duration-200 group-hover:opacity-100 ${style.bar}`}
        />
        <Glyph icon={icon} skillName={skillName} category={category} tone={tone} />
        <div className="flex min-w-0 flex-1 flex-col self-stretch">
          {/* 动作槽固定 28px 高：按钮 / 开关 / 状态字高度不一，不固定就会把标题顶得高低不齐 */}
          <div className="flex h-7 items-center gap-2">
            {/* 标题被截断时给全名：也换成主题气泡，位置跟着光标走 */}
            <Tooltip
              label={title}
              delayMs={300}
              followPointer
              className="min-w-0 flex-1"
            >
              <h3 className="min-w-0 flex-1 truncate text-mini font-semibold text-ink">{title}</h3>
            </Tooltip>
            {action}
          </div>
          {/* 固定两行高度：有人一行说明、有人两行，对齐后栅格才不犬牙交错 */}
          <p className="mt-0.5 line-clamp-2 min-h-[2.6em] text-caption leading-snug text-muted">
            {description}
          </p>
          {/* 元信息固定两行高：来源 chip 长短不一，有的卡一行放得下、有的折成两行，
              整排卡片的边框就差出 20 多像素。统一占两行，短卡底部留白，但卡片尺寸一致。 */}
          <div className="mt-2 flex min-h-[2.95rem] flex-wrap content-start items-center gap-1.5 overflow-hidden">{meta}</div>
          {footer ? <div className="mt-auto pt-1.5">{footer}</div> : null}
        </div>
      </article>
    </Tooltip>
  );
}

/**
 * 页头 KPI 的数字：进入页面时从 0 数到目标值。
 *
 * 这三个数是「这一屏的规模」，静止读起来像写死的贴图；滚一遍等于告诉人
 * 「它是当场算出来的，下面那排卡就是来源」。切 tab 或启停后目标变了，
 * 从当前值接着数，不会回 0 重播。
 */
function KpiNumber({ value }: { value: number }) {
  const shown = useCountUp(value);
  return <>{Math.round(shown).toLocaleString('en-US')}</>;
}

/** 开关：比「已添加 + 电源图标」更快读出当前状态，也少一行字。技能与插件共用。 */
function SkillSwitch({
  enabled,
  title,
  kind = '技能',
  onToggle,
}: {
  enabled: boolean;
  title: string;
  /** 读屏与测试用的对象名：「停用技能 周报写作」/「停用插件 文档生成」 */
  kind?: '技能' | '插件';
  onToggle: () => void;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={enabled}
      aria-label={enabled ? `停用${kind} ${title}` : `启用${kind} ${title}`}
      onClick={onToggle}
      className={`relative h-[18px] w-8 shrink-0 rounded-full transition-colors duration-150 ${
        enabled ? 'bg-brand' : 'bg-line-strong'
      }`}
    >
      <span
        className={`absolute top-0.5 h-3.5 w-3.5 rounded-full bg-white shadow-sm transition-all duration-150 ${
          enabled ? 'left-[15px]' : 'left-0.5'
        }`}
      />
    </button>
  );
}

/** 卡片底部的「查看详细」：技能和插件同一套写法、同一套位置，操作行才能对齐。 */
function DetailLink({ onClick }: { onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="inline-flex h-6 shrink-0 items-center rounded-control px-1.5 text-[calc(11px*var(--font-scale))] font-medium text-brand-strong transition-colors hover:bg-brand-soft"
    >
      查看详细
    </button>
  );
}

/** 技能行：没添加的给「添加」，添加过的用开关启停、悬停露出移除。 */
function SkillRow({
  skill,
  busy,
  onInstall,
  onToggle,
  onRemove,
  onDetail,
}: {
  skill: CatalogSkill;
  busy: boolean;
  onInstall: () => void;
  onToggle: (enabled: boolean) => void;
  onRemove: () => void;
  onDetail: () => void;
}) {
  const enabled = skill.enabled;
  const tone = TONE_STYLES[toneForCategory(skill.category)];
  // 角标说明同样走主题气泡：原生 title 在深色模式下会冒白底直角气泡
  const sourceTip = skill.source
    ? `来源：${skill.source}${skill.license ? ` · ${skill.license}` : ''}${
        skill.stars ? ` · ★ ${formatStars(skill.stars)}` : ''
      }`
    : skill.license || undefined;
  return (
    <StoreRow
      icon={skill.icon}
      skillName={skill.name}
      category={skill.category}
      title={skill.title}
      description={skill.description}
      hint={skill.triggers.join('、')}
      meta={
        <>
          <span
            className={`inline-flex items-center gap-1 rounded-chip border px-1.5 py-px text-[calc(10px*var(--font-scale))] font-medium ${tone.chip}`}
          >
            <span className={`h-1 w-1 rounded-full ${tone.bar}`} />
            {skill.category || '其他'}
          </span>
          {skill.badge ? (
            // 角标是「从哪来」，不是状态——用中性色，别染色。
            <Tooltip
              label={sourceTip}
              delayMs={200}
              followPointer
              enabled={Boolean(sourceTip)}
              className="inline-flex"
            >
              <span className="inline-flex items-center gap-1 rounded-chip border border-line bg-surface-soft px-1.5 py-px text-[calc(10px*var(--font-scale))] text-muted">
                {skill.badge}
                {skill.license ? <span className="text-faint">{skill.license}</span> : null}
              </span>
            </Tooltip>
          ) : null}
          {skill.stars ? (
            <span className="inline-flex items-center gap-0.5 rounded-chip border border-line bg-surface-soft px-1.5 py-px text-[calc(10px*var(--font-scale))] tabular-nums text-muted">
              ★ {formatStars(skill.stars)}
            </span>
          ) : null}
          <span className="text-[calc(10.5px*var(--font-scale))] tabular-nums text-faint">
            {skill.content_chars} 字
          </span>
        </>
      }
      footer={
        // 触发词与「查看详细」同一行：触发词压成一行省略号，
        // 整排卡片的操作行因此都在同一个高度
        <div className="flex h-6 items-center gap-1.5">
          <span className="min-w-0 flex-1 truncate text-[calc(10px*var(--font-scale))] text-muted">
            {skill.triggers.length > 0 ? skill.triggers.join(' · ') : '没写触发词'}
          </span>
          <DetailLink onClick={onDetail} />
        </div>
      }
      action={
        busy ? (
          <IconSpinner size={14} className="shrink-0 text-muted" />
        ) : skill.installed ? (
          <span className="flex shrink-0 items-center gap-1">
            {!enabled ? (
              <span className="text-[calc(10px*var(--font-scale))] text-faint">已停用</span>
            ) : null}
            <SkillSwitch enabled={enabled} title={skill.title} onToggle={() => onToggle(!enabled)} />
            <span className="flex opacity-0 transition-opacity group-focus-within:opacity-100 group-hover:opacity-100 max-sm:opacity-100">
              <IconButton
                label={`移除技能 ${skill.title}`}
                tone="danger"
                className="h-7 w-7 rounded-[9px] border border-transparent hover:border-danger-line"
                onClick={onRemove}
              >
                <IconTrash size={14} />
              </IconButton>
            </span>
          </span>
        ) : (
          <Button
            size="sm"
            variant="secondary"
            className="h-7 shrink-0 px-2.5 text-caption"
            onClick={onInstall}
          >
            添加
          </Button>
        )
      }
    />
  );
}

/**
 * 插件行：和技能行同一套窄卡结构（图标 / 标题 + 右侧状态 / 两行说明 / 一行元信息 / 底部操作行）。
 *
 * 之前工具 chip 全摊在卡上，媒体处理那组折成三行把卡撑高一倍，同排其它卡下面空一大片；
 * 现在工具短名压成底部一行省略号，完整清单与说明放进「查看详细」，
 * 整排卡片的底部操作行因此在同一条水平线上。
 */
function PluginRow({
  plugin,
  busy,
  onToggle,
  onRemove,
  onDetail,
}: {
  plugin: PluginInfo;
  busy: boolean;
  onToggle: (enabled: boolean) => void;
  onRemove: () => void;
  onDetail: () => void;
}) {
  const sourceTip = plugin.source
    ? `来源：${plugin.source}${plugin.license ? ` · ${plugin.license}` : ''}${
        plugin.stars ? ` · ★ ${formatStars(plugin.stars)}` : ''
      }`
    : undefined;
  return (
    <StoreRow
      icon={plugin.icon}
      tone={plugin.tone}
      title={plugin.title}
      description={plugin.summary}
      hint={plugin.tools.join('、')}
      meta={
        /* 分两行：上面是工具数与风险，下面整行留给来源。
           之前三项挤一行，来源胶囊为了塞进去被限制了 13rem 并 truncate，
           长仓库名（python-openxml/python-docx ★ 5.7k）直接被切成「★ 5.」，
           星标也被裁掉——星标是判断来源分量的关键，不能省。 */
        <div className="flex w-full min-w-0 flex-col gap-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-[calc(10.5px*var(--font-scale))] tabular-nums text-faint">
              {plugin.tools.length} 个工具
            </span>
            <span
              className={`inline-flex items-center gap-1 rounded-chip border px-1.5 py-px text-[calc(10px*var(--font-scale))] ${
                plugin.highRisk
                  ? 'border-warn-line bg-warn-soft text-warn'
                  : 'border-line bg-surface-soft text-muted'
              }`}
            >
              <span className={`h-1 w-1 rounded-full ${plugin.highRisk ? 'bg-warn' : 'bg-ok'}`} />
              {plugin.highRisk ? '高风险 · 需确认' : '低风险 · 直接执行'}
            </span>
          </div>
          {plugin.source ? (
            <Tooltip
              label={sourceTip ?? ''}
              delayMs={200}
              followPointer
              enabled={Boolean(sourceTip)}
              className="flex w-full min-w-0"
            >
              <span className="flex w-full min-w-0 items-center gap-1 rounded-chip border border-line bg-surface-soft px-1.5 py-px text-[calc(10px*var(--font-scale))] text-muted">
                <span className="min-w-0 truncate">开源 · {plugin.source}</span>
                {plugin.stars ? (
                  <span className="shrink-0 whitespace-nowrap text-faint">
                    ★ {formatStars(plugin.stars)}
                  </span>
                ) : null}
              </span>
            </Tooltip>
          ) : null}
        </div>
      }
      footer={
        <div className="flex h-6 items-center gap-1.5">
          <span className="min-w-0 flex-1 truncate text-[calc(10px*var(--font-scale))] text-muted">
            {plugin.toolDetails.map((tool) => toolLabel(tool.name)).join(' · ')}
          </span>
          <DetailLink onClick={onDetail} />
        </div>
      }
      action={
        <span className="flex shrink-0 items-center gap-1.5">
          {busy ? <IconSpinner size={13} className="text-muted" /> : null}
          <span className="text-[calc(10px*var(--font-scale))] text-faint">
            {plugin.enabled ? '已启用' : '已停用'}
          </span>
          <SkillSwitch
            enabled={plugin.enabled}
            title={plugin.title}
            kind="插件"
            onToggle={() => onToggle(!plugin.enabled)}
          />
          <span className="flex opacity-0 transition-opacity group-focus-within:opacity-100 group-hover:opacity-100 max-sm:opacity-100">
            <IconButton
              label={`删除插件 ${plugin.title}`}
              tone="danger"
              className="h-7 w-7 rounded-[9px] border border-transparent hover:border-danger-line"
              onClick={onRemove}
            >
              <IconTrash size={14} />
            </IconButton>
          </span>
        </span>
      }
    />
  );
}

/**
 * 规范包正文去重：文件开头一般就是 `## 同名标题`，弹窗里已经有标题了，
 * 直接渲染会连着出现两行一样的大标题。
 */
function packBody(pack: PromptPack): string {
  const text = pack.body.trim();
  const firstLine = text.split('\n')[0] ?? '';
  const heading = /^#{1,3}\s+(.*)$/.exec(firstLine);
  if (heading && (heading[1] ?? '').trim() === pack.title.trim()) {
    return text.slice(firstLine.length).trim();
  }
  return text;
}

/** 规范包阅读器：左边目录、右边原文。 */
function PacksModal({ packs, onClose }: { packs: PromptPack[]; onClose: () => void }) {
  const [activeId, setActiveId] = useState(packs[0]?.id ?? '');
  const active = packs.find((pack) => pack.id === activeId) ?? packs[0];

  return (
    <Modal
      title="内置规范包"
      size="lg"
      onClose={onClose}
      footer={
        <>
          <span className="mr-auto min-w-0 truncate text-caption text-faint">
            只读 · 随应用内置
          </span>
          <Button variant="secondary" size="sm" data-modal-close onClick={onClose}>
            关闭
          </Button>
        </>
      }
    >
      <p className="text-caption leading-snug text-muted">
        共 {packs.length} 段。写作时按需要取用其中一两段，不会一直占着对话的篇幅。
      </p>

      {packs.length === 0 ? (
        <p className="mt-3 rounded-control border border-dashed border-line px-3 py-6 text-center text-caption text-faint">
          没有读到规范包（检查后端 prompts/packs 目录）。
        </p>
      ) : (
        <div className="mt-2.5 grid gap-2.5 sm:grid-cols-[12.5rem_1fr]">
          <ul
            className="max-h-[10rem] space-y-0.5 overflow-y-auto rounded-control border border-line p-1 sm:max-h-[54vh]"
            aria-label="规范包目录"
          >
            {packs.map((pack) => {
              const on = pack.id === active?.id;
              return (
                <li key={pack.id}>
                  <button
                    type="button"
                    onClick={() => setActiveId(pack.id)}
                    aria-current={on ? 'true' : undefined}
                    className={`flex w-full items-baseline gap-2 rounded-control px-2 py-1.5 text-left transition-colors ${
                      on
                        ? 'bg-brand-soft text-brand-strong'
                        : 'text-ink-soft hover:bg-surface-hover'
                    }`}
                  >
                    {/* 目录项被截断时给全名：主题气泡，不用原生 title */}
                    <Tooltip
                      label={pack.title}
                      side="top"
                      delayMs={300}
                      className={`min-w-0 flex-1 ${on ? 'font-semibold' : ''}`}
                    >
                      <span className="block truncate text-caption">{pack.title}</span>
                    </Tooltip>
                    <span className="shrink-0 text-[calc(10px*var(--font-scale))] tabular-nums text-faint">
                      {pack.chars} 字
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>

          {active ? (
            <div className="min-h-0 max-h-[54vh] overflow-y-auto rounded-control border border-line bg-surface-sunken/30 px-4 py-3">
              <div className="flex items-baseline gap-2">
                <h3 className="min-w-0 flex-1 text-mini font-semibold text-ink">{active.title}</h3>
                <span className="shrink-0 text-[calc(10px*var(--font-scale))] tabular-nums text-faint">
                  {active.chars} 字
                </span>
              </div>
              {active.keywords.length > 0 ? (
                <div className="mt-1.5 flex flex-wrap gap-1">
                  {active.keywords.slice(0, 10).map((keyword) => (
                    <span
                      key={keyword}
                      className="rounded-full bg-surface px-1.5 py-px text-[calc(10px*var(--font-scale))] text-muted"
                    >
                      {keyword}
                    </span>
                  ))}
                </div>
              ) : null}
              <div className="mt-2.5 text-body text-ink-soft">
                {active.body ? (
                  <Markdown text={packBody(active)} />
                ) : (
                  <p className="text-faint">
                    这段规范没有正文（检查 prompts/packs 里的 md 文件）。
                  </p>
                )}
              </div>
            </div>
          ) : null}
        </div>
      )}
    </Modal>
  );
}

/**
 * 技能行数据：技能库（catalog）里的全部技能 + 本地导入的技能。
 * catalog 的 installed 标记只作参考——以「已安装列表里有没有这个名字」为准，
 * 这样添加/移除之后不用等接口刷新也不会出现两边状态打架。
 */
interface StoreSkill extends CatalogSkill {
  enabled: boolean;
}

function buildSkillRows(items: SkillItem[], catalog: CatalogSkill[]): StoreSkill[] {
  const installedByName = new Map(items.map((item) => [item.name, item]));
  const rows: StoreSkill[] = catalog.map((entry) => ({
    ...entry,
    installed: installedByName.has(entry.name),
    enabled: installedByName.get(entry.name)?.enabled ?? false,
  }));
  const known = new Set(rows.map((row) => row.name));
  for (const item of items) {
    if (known.has(item.name)) continue;
    // 用户自己导入的技能：技能库里没有它，但已经装好、可以启停/移除
    rows.push({ ...item, slug: item.name, installed: true });
  }
  return rows;
}

/** 列表底部翻页：每页 12 个，页码只报当前位置，不把页数堆成一排按钮。 */
function Pagination({
  page,
  totalPages,
  total,
  onPage,
}: {
  page: number;
  totalPages: number;
  total: number;
  onPage: (page: number) => void;
}) {
  if (total <= PAGE_SIZE) return null;
  return (
    <nav
      data-testid="skills-pagination"
      aria-label="插件与技能分页"
      className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-line pt-3"
    >
      <span className="text-caption text-faint">
        每页 {PAGE_SIZE} 个 · 共 {total} 个
      </span>
      <div className="flex items-center gap-1.5">
        <Button
          variant="secondary"
          size="sm"
          className="hover-lift-pill"
          disabled={page <= 1}
          onClick={() => onPage(page - 1)}
        >
          上一页
        </Button>
        <span className="min-w-[3.5rem] text-center text-caption tabular-nums text-muted">
          {page} / {totalPages}
        </span>
        <Button
          variant="secondary"
          size="sm"
          className="hover-lift-pill"
          disabled={page >= totalPages}
          onClick={() => onPage(page + 1)}
        >
          下一页
        </Button>
      </div>
    </nav>
  );
}

export function SkillsPage() {
  const skills = useSkills();
  const plugins = usePlugins();
  const [packs, setPacks] = useState<PromptPack[]>([]);
  const [packsOpen, setPacksOpen] = useState(false);
  const [tab, setTab] = useState<StoreTab>('skills');
  const [keyword, setKeyword] = useState('');
  const [category, setCategory] = useState(ALL);
  const [page, setPage] = useState(1);
  const [importOpen, setImportOpen] = useState(false);
  const [githubOpen, setGithubOpen] = useState(false);
  /** 详情弹窗只记身份：内容每次从最新列表里取，装完/停用完弹窗里跟着变 */
  const [detailSkillName, setDetailSkillName] = useState<string | null>(null);
  const [detailPluginId, setDetailPluginId] = useState<string | null>(null);

  const loadPacks = useCallback(async () => {
    try {
      const response = await promptPacksApi.list();
      setPacks(response.data);
    } catch {
      // 规范包只是展示用，读失败不影响技能管理
      setPacks([]);
    }
  }, []);

  useEffect(() => {
    void loadPacks();
  }, [loadPacks]);

  /**
   * 页头「刷新」：技能、插件、提示词包三处一起重读。
   *
   * 之前只发请求、不给任何反馈——数据没变时页面一模一样，点下去像没反应。
   * 现在按钮转圈到三个请求回来，再回一句「已重新读取」，让人知道这一下确实打到了后端。
   */
  const [refreshing, setRefreshing] = useState(false);
  const refreshAll = async () => {
    if (refreshing) return;
    setRefreshing(true);
    try {
      await Promise.all([skills.reload(), plugins.reload(), loadPacks()]);
      skills.notify('已重新读取：技能、插件与提示词包');
    } finally {
      setRefreshing(false);
    }
  };

  const rows = useMemo(
    () => buildSkillRows(skills.items, skills.catalog),
    [skills.items, skills.catalog],
  );

  /**
   * 分类筛选项：按固定的办公场景顺序排（后端给的是目录名字母序，读起来跳），
   * 没列进顺序表的新分类排在后面，避免以后加技能时被吞掉。
   */
  const categories = useMemo(() => {
    const merged: string[] = [];
    for (const row of rows) {
      if (row.category && !merged.includes(row.category)) merged.push(row.category);
    }
    const ordered = merged.sort((a, b) => {
      const left = CATEGORY_ORDER.indexOf(a);
      const right = CATEGORY_ORDER.indexOf(b);
      return (left < 0 ? 99 : left) - (right < 0 ? 99 : right);
    });
    return [ALL, ...ordered];
  }, [rows]);

  const query = keyword.trim().toLowerCase();

  const visibleSkills = rows.filter((row) => {
    if (category !== ALL && row.category !== category) return false;
    if (!query) return true;
    return [row.title, row.name, row.description, ...row.triggers].some((text) =>
      text.toLowerCase().includes(query),
    );
  });

  const visiblePlugins = plugins.plugins.filter((plugin) => {
    if (category !== ALL && plugin.title !== category) return false;
    if (!query) return true;
    return [plugin.title, plugin.summary, ...plugin.tools].some((text) =>
      text.toLowerCase().includes(query),
    );
  });

  const installedCount = rows.filter((row) => row.installed).length;
  const availableCount = rows.length - installedCount;
  const enabledCount = rows.filter((row) => row.installed && row.enabled).length;
  const enabledPluginCount = plugins.plugins.filter((plugin) => plugin.enabled).length;
  const detailSkill = detailSkillName
    ? (rows.find((row) => row.name === detailSkillName) ?? null)
    : null;
  const detailPlugin = detailPluginId
    ? (plugins.plugins.find((plugin) => plugin.id === detailPluginId) ?? null)
    : null;
  const allCategories = categories;

  /** 分类 chip 上的数量：先让人知道点下去会剩几个，再决定要不要点。 */
  const categoryCounts = useMemo(() => {
    const counts = new Map<string, number>();
    for (const row of rows) {
      const key = row.category || '其他';
      counts.set(key, (counts.get(key) ?? 0) + 1);
    }
    return counts;
  }, [rows]);

  const loading =
    tab === 'skills'
      ? skills.status === 'loading' && skills.catalogStatus === 'loading'
      : plugins.status === 'loading';
  const failed =
    tab === 'skills'
      ? skills.status === 'error' && skills.catalogStatus === 'error'
      : plugins.status === 'error';

  const switchTab = (next: StoreTab) => {
    setTab(next);
    // 两个 tab 的筛选不是一套（分类不同、搜索对象也不同），切过去就回到干净状态，
    // 免得带着上一个 tab 的关键词进来看到一片空
    setCategory(ALL);
    setKeyword('');
    setPage(1);
  };

  /**
   * 技能按分类顺序排（办公文档 → 表格数据 → …），同类里按名字；
   * 一排到底、不插分类小标题、不留精选位——跟插件 tab 一样的一片网格，
   * 分类靠上面的 chip 筛，页面上只有一种排版节奏。
   */
  const sortedSkills = [...visibleSkills].sort((a, b) => {
    const left = CATEGORY_ORDER.indexOf(a.category);
    const right = CATEGORY_ORDER.indexOf(b.category);
    const diff = (left < 0 ? 99 : left) - (right < 0 ? 99 : right);
    return diff !== 0 ? diff : a.title.localeCompare(b.title, 'zh-Hans-CN');
  });

  /** 每页 12 个：列表不再随着技能变多无限往下长，翻页只换当前这一屏。 */
  const activeItems = tab === 'skills' ? sortedSkills : visiblePlugins;
  const totalPages = Math.max(1, Math.ceil(activeItems.length / PAGE_SIZE));
  const currentPage = Math.min(page, totalPages);
  const pageStart = (currentPage - 1) * PAGE_SIZE;
  const pagedSkills = sortedSkills.slice(pageStart, pageStart + PAGE_SIZE);
  const pagedPlugins = visiblePlugins.slice(pageStart, pageStart + PAGE_SIZE);

  useEffect(() => {
    setPage((current) => Math.min(current, totalPages));
  }, [totalPages]);

  // 页头总览：先给「有多少、多少在生效、占多少提示词」，再进列表。
  // 之前这些数字缩在列表标题右边的一行小字里，用户要读完 15 张卡才知道全貌。
  const summaryStats =
    tab === 'skills'
      ? [
          {
            key: '技能',
            raw: rows.length,
            unit: '个',
            note: `已添加 ${installedCount} · 可添加 ${availableCount}`,
            accent: 'brand',
          },
          {
            key: '已启用',
            raw: enabledCount,
            unit: '个',
            note: enabledCount === rows.length ? '全部写进提示词' : '停用的不占提示词',
            accent: 'ok',
          },
          {
            key: '提示词占用',
            raw: skills.promptChars,
            unit: '字',
            // 全关时这个数字是基础提示词本身，别让人误读成「技能占了 7 千字」
            note: enabledCount === 0 ? '基础提示词 · 技能未启用' : '启用后写入系统提示词',
            // 原来是 accent（紫）。这三个统计是同一组规模数字，不是三种状态，
            // 紫色不承载任何状态含义，只是把色相预算浪费掉——改成中性。
            accent: 'neutral',
          },
        ]
      : [
          {
            key: '插件',
            raw: plugins.plugins.length,
            unit: '组',
            note: '开源来源可追溯 · 可整组启停',
            accent: 'brand',
          },
          {
            key: '工具',
            raw: plugins.toolCount,
            unit: '个',
            note:
              enabledPluginCount === plugins.plugins.length
                ? '全部启用中'
                : `${enabledPluginCount} 组启用 · 其余已停用`,
            accent: 'ok',
          },
          {
            key: '需确认',
            raw: plugins.plugins.filter((plugin) => plugin.highRisk).length,
            unit: '组',
            note: '高风险工具执行前过门控',
            accent: 'warn',
          },
        ];

  return (
    <PageShell
      title="插件与技能"
      description="插件只收录能追到 GitHub / MCP 开源仓库的工具能力，可整组启停；技能是可复用的做法包，启用后才写进系统提示词——停用就不占上下文。"
      actions={
        <span className="flex items-center gap-2">
          {/* 本地包与 GitHub 合成一个入口：右侧只剩「导入技能 / 刷新」两个控件，
              不会再跟「返回首页」挤成一排。 */}
          <ImportMenu onLocal={() => setImportOpen(true)} onGithub={() => setGithubOpen(true)} />
          <Button
            variant="secondary"
            size="sm"
            loading={refreshing}
            onClick={() => void refreshAll()}
            leading={<IconRefresh size={13} />}
          >
            {refreshing ? '刷新中' : '刷新'}
          </Button>
        </span>
      }
    >
      {skills.notice ? (
        <p className="mb-3 rounded-control border border-brand-line bg-brand-soft px-3 py-1.5 text-caption text-brand-strong">
          {skills.notice}
        </p>
      ) : null}

      {/* 页头总览：技能看「生效多少 / 占多少提示词」，插件看「几组 / 几个要确认」 */}
      <section className="relative mb-4 flex flex-wrap items-stretch overflow-hidden rounded-card border border-line bg-surface">
        <span
          aria-hidden="true"
          className="pointer-events-none absolute inset-x-0 top-0 h-px bg-[linear-gradient(90deg,transparent,var(--color-brand-line),var(--color-line-strong),transparent)]"
        />
        {summaryStats.map((stat, index) => (
          <div
            key={stat.key}
            className={`flex min-w-[9.5rem] flex-1 flex-col px-4 py-3 ${
              index < summaryStats.length - 1 ? 'border-r border-line' : ''
            }`}
          >
            <span className="flex items-center gap-1.5 text-[calc(10px*var(--font-scale))] font-medium tracking-wide text-faint">
              <span
                aria-hidden="true"
                className={`h-1.5 w-1.5 rounded-full ${
                  TONE_STYLES[stat.accent as keyof typeof TONE_STYLES].bar
                }`}
              />
              {stat.key}
            </span>
            <span className="mt-0.5 text-[calc(19px*var(--font-scale))] font-semibold tabular-nums text-ink">
              <KpiNumber value={stat.raw} />
              <span className="ml-1 text-[calc(10px*var(--font-scale))] font-normal text-muted">
                {stat.unit}
              </span>
            </span>
            <span className="mt-0.5 text-[calc(10.5px*var(--font-scale))] text-faint">
              {stat.note}
            </span>
          </div>
        ))}
        <div className="ml-auto flex min-w-[15rem] items-center gap-2 border-l border-line px-4 py-3">
          <button
            type="button"
            onClick={() => setPacksOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-control text-mini font-medium text-ink-soft transition-colors hover:text-brand"
          >
            <IconBook size={14} className="text-brand" />
            内置规范包
            <span className="rounded-full bg-brand-soft px-1.5 py-px text-[calc(10px*var(--font-scale))] tabular-nums text-brand">
              {packs.length} 段
            </span>
          </button>
          <span className="hidden text-[calc(10.5px*var(--font-scale))] text-faint xl:inline">
            每轮按需取 1–2 段
          </span>
        </div>
      </section>

      {/* 一级切换：插件 / 技能（下划线 tab，右边放搜索） */}
      <div className="mb-3 flex flex-wrap items-end gap-x-4 gap-y-2 border-b border-line">
        <div role="tablist" aria-label="扩展分类" className="-mb-px flex items-center gap-4">
          {(
            [
              { key: 'plugins', label: '插件', count: plugins.plugins.length },
              { key: 'skills', label: '技能', count: rows.length },
            ] as { key: StoreTab; label: string; count: number }[]
          ).map((entry) => {
            const on = tab === entry.key;
            return (
              <button
                key={entry.key}
                type="button"
                role="tab"
                aria-selected={on}
                onClick={() => switchTab(entry.key)}
                className={`border-b-2 px-0.5 pb-2 text-regular font-semibold transition-colors ${
                  on ? 'border-ink text-ink' : 'border-transparent text-muted hover:text-ink'
                }`}
              >
                {entry.label}
                {/* 数量对读屏是冗余的：tab 的名字就是「技能」「插件」，数字只做视觉提示 */}
                <span
                  aria-hidden="true"
                  className="ml-1.5 text-[calc(10.5px*var(--font-scale))] font-normal tabular-nums text-faint"
                >
                  {entry.count}
                </span>
              </button>
            );
          })}
        </div>

        <div className="mb-1.5 ml-auto flex items-center gap-2">
          <label className="flex h-8 w-full items-center gap-1.5 rounded-control border border-line bg-surface px-2 sm:w-52">
            <IconSearch size={13} className="shrink-0 text-faint" />
            <input
              value={keyword}
              onChange={(event) => {
                setKeyword(event.target.value);
                setPage(1);
              }}
              placeholder={tab === 'skills' ? '搜索技能、触发词' : '搜索插件、工具'}
              aria-label={tab === 'skills' ? '搜索技能' : '搜索插件'}
              className="min-w-0 flex-1 bg-transparent text-caption text-ink placeholder:text-faint focus:outline-none"
            />
            {keyword ? (
              <IconButton
                label="清空搜索"
                className="h-5 w-5"
                tip={false}
                onClick={() => {
                  setKeyword('');
                  setPage(1);
                }}
              >
                <IconX size={11} />
              </IconButton>
            ) : null}
          </label>
        </div>
      </div>

      {/*
        两个 tab 用同一套排版：上面一行「分区标题 + 数量 + 右侧统计」，下面一片网格。
        技能多一排分类 chip（插件只有 5 个，筛起来反而碍事），除此之外不另起结构。
      */}
      {tab === 'skills' ? (
        <div className="mb-1.5 flex flex-wrap items-center gap-1">
          {allCategories.map((name) => {
            const tone =
              name === ALL
                ? { chip: 'border-ink bg-ink text-surface', bar: 'bg-surface/70' }
                : TONE_STYLES[toneForCategory(name)];
            const on = category === name;
            return (
              <button
                key={name}
                type="button"
                onClick={() => {
                  setCategory(name);
                  setPage(1);
                }}
                aria-pressed={on}
                data-on={on ? '1' : undefined}
                className={`pill-surface inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-caption font-medium transition-colors ${
                  on
                    ? tone.chip
                    : 'border-transparent text-muted hover:bg-surface-hover hover:text-ink'
                }`}
              >
                <span aria-hidden="true" className={`h-1.5 w-1.5 rounded-full ${tone.bar}`} />
                {name}
                <span
                  aria-hidden="true"
                  className={`tabular-nums ${on ? 'opacity-70' : 'text-faint'}`}
                >
                  {name === ALL ? rows.length : (categoryCounts.get(name) ?? 0)}
                </span>
              </button>
            );
          })}
        </div>
      ) : null}

      <div className="mb-1 flex items-baseline gap-2">
        <h2 className="text-mini font-semibold text-ink">
          {tab === 'skills' ? '技能库' : '开源插件'}
        </h2>
        <span className="text-[calc(11px*var(--font-scale))] tabular-nums text-faint">
          {tab === 'skills' ? sortedSkills.length : visiblePlugins.length}
        </span>
        <span className="ml-auto text-caption text-faint">
          {tab === 'skills'
            ? enabledCount === 0
              ? '已启用 0 · 停用的不占提示词'
              : `已启用 ${enabledCount} · 提示词 ${skills.promptChars.toLocaleString('en-US')} 字`
            : `${plugins.toolCount} 个工具 · 已启用 ${enabledPluginCount} 组`}
        </span>
      </div>

      {loading ? (
        <CardLoading label={tab === 'skills' ? '正在读取技能…' : '正在读取插件…'} />
      ) : failed ? (
        <CardError
          message={
            (tab === 'skills' ? skills.error : plugins.error) ??
            (tab === 'skills' ? '技能读取失败' : '插件读取失败')
          }
          onRetry={tab === 'skills' ? skills.reload : plugins.reload}
        />
      ) : tab === 'plugins' ? (
        plugins.plugins.length === 0 ? (
          <p className="px-1 py-6 text-center text-caption text-faint">
            后端没有注册工具（检查 app/tools/builtin）。
          </p>
        ) : visiblePlugins.length === 0 ? (
          <p className="px-2 py-4 text-center text-caption text-faint">
            没有匹配的插件，换个关键词试试。
          </p>
        ) : (
          <div className={GRID_CLASS} data-testid="skills-catalog">
            {pagedPlugins.map((plugin) => (
              <PluginRow
                key={plugin.id}
                plugin={plugin}
                busy={plugins.busyId === plugin.id}
                onToggle={(enabled) => void plugins.setEnabled(plugin.id, enabled)}
                onRemove={() => void plugins.deletePlugin(plugin.id)}
                onDetail={() => setDetailPluginId(plugin.id)}
              />
            ))}
          </div>
        )
      ) : (
        <>
          {visibleSkills.length === 0 ? (
            <p className="px-2 py-6 text-center text-caption text-faint">
              没有匹配的技能，换个关键词或切回「全部」。
            </p>
          ) : (
            <div className={GRID_CLASS} data-testid="skills-grid">
              {pagedSkills.map((skill) => (
                <SkillRow
                  key={skill.name}
                  skill={skill}
                  busy={skills.busyName === skill.name}
                  onInstall={() => void skills.install(skill.slug || skill.name)}
                  onToggle={(enabled) => void skills.toggle(skill.name, enabled)}
                  onRemove={() => void skills.remove(skill.name)}
                  onDetail={() => setDetailSkillName(skill.name)}
                />
              ))}
            </div>
          )}
        </>
      )}

      {!loading && !failed ? (
        <Pagination
          page={currentPage}
          totalPages={totalPages}
          total={activeItems.length}
          onPage={setPage}
        />
      ) : null}

      {packsOpen ? <PacksModal packs={packs} onClose={() => setPacksOpen(false)} /> : null}

      {/* 技能详情：左目录 + 右正文，和规范包 / 知识库详情同一套读法 */}
      {detailSkill ? (
        <SkillDetailModal
          skill={detailSkill}
          installing={skills.busyName === detailSkill.name}
          onInstall={
            detailSkill.installed
              ? undefined
              : () => void skills.install(detailSkill.slug || detailSkill.name)
          }
          onClose={() => setDetailSkillName(null)}
        />
      ) : null}

      {/* 插件详情：什么时候用 + 工具清单（中文名、原名、风险、说明） */}
      {detailPlugin ? (
        <PluginDetailModal
          plugin={detailPlugin}
          busy={plugins.busyId === detailPlugin.id}
          onToggle={(enabled) => void plugins.setEnabled(detailPlugin.id, enabled)}
          onClose={() => setDetailPluginId(null)}
        />
      ) : null}

      {/* 从 GitHub 导入开源技能：先看审查结论，再决定装不装 */}
      {githubOpen ? (
        <GithubImportDialog
          onClose={() => setGithubOpen(false)}
          onImported={(message) => {
            skills.reload();
            skills.notify(message);
          }}
        />
      ) : null}

      {/* 导入技能：不再是「直接弹系统文件框」，先给三步引导 + 可下载的模板 */}
      {importOpen ? (
        <SkillImportGuide
          importing={skills.busyName === '__import__'}
          notice={skills.notice}
          onImport={(file) => void skills.importFile(file)}
          onDraft={skills.draft}
          onUseDraft={(draft) => void skills.importDraft(draft)}
          drafting={skills.drafting}
          draftError={skills.draftError}
          onClose={() => {
            setImportOpen(false);
            skills.dismissNotice();
          }}
        />
      ) : null}
    </PageShell>
  );
}

