/**
 * 技能页：按「技能商店」的形态组织——分类筛选 + 精选推荐 + 已添加 + 技能库。
 *
 * 三类东西的关系（页面上也要说清）：
 * - 已添加技能 = 已经装进 app/skills 的做法包，启用后写进 system prompt 常驻；
 * - 技能库 = 内置但还没装的技能：可以一键添加，**添加前不占提示词**，
 *   所以技能数量变多也不会把上下文撑爆；
 * - 内置规范包 = 按本轮需求自动挑 1–2 段的专业规范，不常驻；入口是列表下面一行字，
 *   点开在弹窗里读原文（目录 + 正文），不把明细铺在页面上。
 *
 * 布局取舍（用户反馈）：
 * - 卡片宽度参照右栏产物条目（≈300px），auto-fill 铺开，技能变多只是往下排；
 * - 启用/停用是按钮不是复选框：复选框只说「现在是什么」，按钮直接说「点了会怎样」；
 * - 删除确认收在卡片底部的一对小图标里（✓ / ✕ + tooltip），不再写「删除这个技能？」；
 * - 规范包不占卡片：一行小字，点开是弹窗阅读器（左目录 / 右正文）。
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  IconBook,
  IconChevronRight,
  IconClock,
  IconFile,
  IconList,
  IconPlus,
  IconRefresh,
  IconSearch,
  IconShield,
  IconSparkle,
  IconSpinner,
  IconTrash,
  IconX,
  IconCheck,
} from '../../shared/ui/Icons';
import { Markdown } from '../../shared/ui/Markdown';
import { PageShell } from '../../shared/ui/PageShell';
import {
  Badge,
  Button,
  Card,
  CardError,
  CardLoading,
  IconButton,
  Modal,
} from '../../shared/ui/primitives';
import { promptPacksApi } from './api';
import { useSkills } from './useSkills';
import type { CatalogSkill, PromptPack, SkillItem } from './api';

// 300px 起：1280 宽下是三列（和参考的商品网格一致），再窄自动降到两列/一列
const GRID_CLASS = 'grid grid-cols-[repeat(auto-fill,minmax(300px,1fr))] gap-2.5';

/** 技能图标：SKILL.md 里写 `icon: doc` 这类键，映射到项目里已有的图标组件。 */
const GLYPHS: Record<string, typeof IconFile> = {
  doc: IconFile,
  sheet: IconList,
  minutes: IconClock,
  retro: IconRefresh,
  shield: IconShield,
  book: IconBook,
};

/** 分类配色：同一类技能在整页里颜色一致，扫一眼就知道是哪一类。 */
const CATEGORY_TONES: Record<string, { tile: string; badge: 'brand' | 'ok' | 'accent' | 'warn' }> =
  {
    办公文档: { tile: 'bg-brand-soft text-brand', badge: 'brand' },
    表格数据: { tile: 'bg-ok-soft text-ok', badge: 'ok' },
    会议协作: { tile: 'bg-accent-soft text-accent', badge: 'accent' },
    内容写作: { tile: 'bg-warn-soft text-warn', badge: 'warn' },
    文件处理: { tile: 'bg-surface-sunken text-ink-soft', badge: 'brand' },
  };

/** 兜底配色：分类没写或者写了新分类时用它，避免整页出现无色图标。 */
const DEFAULT_TONE = { tile: 'bg-brand-soft text-brand', badge: 'brand' as const };

function toneOf(category: string): { tile: string; badge: 'brand' | 'ok' | 'accent' | 'warn' } {
  return CATEGORY_TONES[category] ?? DEFAULT_TONE;
}

function SkillGlyph({
  icon,
  category,
  size = 'md',
}: {
  icon: string;
  category: string;
  size?: 'md' | 'lg';
}) {
  const Glyph = GLYPHS[icon] ?? IconSparkle;
  // 圆形色块：和参考里的应用图标一个观感，比圆角方块更像「插件」
  const box = size === 'lg' ? 'h-12 w-12' : 'h-11 w-11';
  const glyphSize = size === 'lg' ? 22 : 19;
  return (
    <span
      className={`grid shrink-0 place-items-center rounded-full ${box} ${toneOf(category).tile}`}
    >
      <Glyph size={glyphSize} />
    </span>
  );
}

function TriggerChips({ triggers }: { triggers: string[] }) {
  if (triggers.length === 0) {
    return <span className="text-[10px] text-faint">没写触发词</span>;
  }
  return (
    <>
      {triggers.slice(0, 3).map((trigger) => (
        <span
          key={trigger}
          className="rounded-full bg-surface-sunken px-1.5 py-px text-[10px] text-muted"
        >
          {trigger}
        </span>
      ))}
      {triggers.length > 3 ? (
        <span className="px-0.5 py-px text-[10px] text-faint">+{triggers.length - 3}</span>
      ) : null}
    </>
  );
}

/** 已添加的技能：启用/停用 + 移除（移除只是从 app/skills 挪走，技能库里还能再加回来）。 */
function InstalledCard({
  skill,
  busy,
  onToggle,
  onRemove,
}: {
  skill: SkillItem;
  busy: boolean;
  onToggle: (enabled: boolean) => void;
  onRemove: () => void;
}) {
  const [confirming, setConfirming] = useState(false);

  return (
    <Card
      as="article"
      className="flex flex-col gap-2 p-3 transition-colors hover:border-line-strong"
    >
      <div className="flex items-start gap-2.5">
        <SkillGlyph icon={skill.icon} category={skill.category} />
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-1.5">
            <h3
              className="min-w-0 flex-1 truncate text-mini font-semibold text-ink"
              title={skill.title}
            >
              {skill.title}
            </h3>
            <Badge tone={skill.enabled ? 'ok' : 'neutral'} className="shrink-0">
              {skill.enabled ? '已启用' : '已停用'}
            </Badge>
          </div>
          <p className="mt-0.5 truncate font-mono text-[10px] text-faint">{skill.name}</p>
        </div>
        {confirming ? null : (
          <IconButton
            label={`移除技能 ${skill.title}`}
            className="h-6 w-6 shrink-0"
            disabled={busy}
            onClick={() => setConfirming(true)}
          >
            <IconTrash size={12} />
          </IconButton>
        )}
      </div>

      <p className="line-clamp-2 min-h-[2.5em] text-caption leading-snug text-muted">
        {skill.description || '这个技能没有写说明。'}
      </p>

      <div className="flex flex-wrap items-center gap-1">
        <TriggerChips triggers={skill.triggers} />
      </div>

      <div className="mt-auto flex items-center gap-1.5 border-t border-line pt-2">
        {confirming ? (
          <>
            <span className="text-[10px] text-muted">从已添加里移除？</span>
            <span className="ml-auto flex items-center gap-0.5">
              <IconButton
                label="确认移除技能"
                tone="danger"
                className="h-6 w-6"
                onClick={() => {
                  setConfirming(false);
                  onRemove();
                }}
              >
                <IconCheck size={12} />
              </IconButton>
              <IconButton label="取消移除" className="h-6 w-6" onClick={() => setConfirming(false)}>
                <IconX size={12} />
              </IconButton>
            </span>
          </>
        ) : (
          <>
            <span className="text-[10px] tabular-nums text-faint">
              {skill.category || '未分类'} · {skill.content_chars} 字
            </span>
            <span className="ml-auto">
              {busy ? (
                <IconSpinner size={13} className="text-muted" />
              ) : (
                <Button
                  size="sm"
                  variant={skill.enabled ? 'secondary' : 'primary'}
                  className="h-7 px-2 text-caption"
                  aria-pressed={skill.enabled}
                  onClick={() => onToggle(!skill.enabled)}
                >
                  {skill.enabled ? '停用' : '启用'}
                </Button>
              )}
            </span>
          </>
        )}
      </div>
    </Card>
  );
}

/** 技能库里的技能：还没进 app/skills，点「添加」才装进来。 */
function CatalogCard({
  skill,
  busy,
  onInstall,
}: {
  skill: CatalogSkill;
  busy: boolean;
  onInstall: () => void;
}) {
  return (
    <Card
      as="article"
      className="flex flex-col gap-2 p-3 transition-colors hover:border-line-strong"
    >
      <div className="flex items-start gap-2.5">
        <SkillGlyph icon={skill.icon} category={skill.category} />
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-1.5">
            <h3
              className="min-w-0 flex-1 truncate text-mini font-semibold text-ink"
              title={skill.title}
            >
              {skill.title}
            </h3>
            {skill.badge ? (
              <Badge tone={toneOf(skill.category).badge} className="shrink-0">
                {skill.badge}
              </Badge>
            ) : null}
          </div>
          <p className="mt-0.5 truncate font-mono text-[10px] text-faint">{skill.name}</p>
        </div>
      </div>

      <p className="line-clamp-2 min-h-[2.5em] text-caption leading-snug text-muted">
        {skill.description}
      </p>

      <div className="flex flex-wrap items-center gap-1">
        <TriggerChips triggers={skill.triggers} />
      </div>

      <div className="mt-auto flex items-center gap-1.5 border-t border-line pt-2">
        <span className="text-[10px] tabular-nums text-faint">
          {skill.category || '未分类'} · {skill.content_chars} 字
        </span>
        <span className="ml-auto">
          {busy ? (
            <IconSpinner size={13} className="text-muted" />
          ) : (
            <Button
              size="sm"
              variant="secondary"
              className="h-7 px-2.5 text-caption"
              onClick={onInstall}
            >
              添加
            </Button>
          )}
        </span>
      </div>
    </Card>
  );
}

/** 精选位：技能库里带 badge 的两条，横着两张，和参考里的「必备精选 / 新功能推荐」对应。 */
function FeaturedCard({
  skill,
  busy,
  onInstall,
}: {
  skill: CatalogSkill;
  busy: boolean;
  onInstall: () => void;
}) {
  const tone = toneOf(skill.category);
  return (
    <Card
      as="article"
      className="relative overflow-hidden bg-gradient-to-br from-surface via-surface to-surface-sunken p-3.5"
    >
      <div
        aria-hidden
        className={`pointer-events-none absolute -right-10 -bottom-12 h-36 w-36 rounded-full opacity-60 blur-[2px] ${tone.tile}`}
      />
      <div className="relative flex items-start gap-3">
        <SkillGlyph icon={skill.icon} category={skill.category} size="lg" />
        <div className="min-w-0 flex-1">
          <Badge tone={tone.badge}>{skill.badge || '推荐'}</Badge>
          <h3 className="mt-1 text-title leading-tight font-semibold text-ink">{skill.title}</h3>
          <p className="mt-0.5 line-clamp-2 max-w-[42ch] text-caption leading-snug text-muted">
            {skill.description}
          </p>
        </div>
        <span className="relative shrink-0">
          {busy ? (
            <IconSpinner size={14} className="text-muted" />
          ) : (
            <Button size="sm" variant="primary" className="h-7 px-2.5" onClick={onInstall}>
              添加
            </Button>
          )}
        </span>
      </div>
    </Card>
  );
}

/** 规范包入口：一行小字，点开在弹窗里读，不再把明细铺在页面上。 */
function PacksEntry({ packs, onOpen }: { packs: PromptPack[]; onOpen: () => void }) {
  return (
    <div className="mt-3">
      <button
        type="button"
        onClick={onOpen}
        aria-haspopup="dialog"
        className="inline-flex max-w-full items-center gap-1.5 rounded-control px-1.5 py-1 text-caption text-muted transition-colors hover:bg-surface-hover hover:text-ink"
      >
        <IconBook size={12} className="shrink-0 text-faint" />
        <span className="shrink-0">内置规范包</span>
        <span className="shrink-0 tabular-nums text-faint">{packs.length} 段</span>
        <span className="hidden truncate text-faint sm:inline">
          · 每轮按需求自动匹配 1–2 段，不常驻
        </span>
        <IconChevronRight size={11} className="shrink-0 text-faint" />
      </button>
    </div>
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

/**
 * 规范包阅读器：左边目录、右边原文。
 * 之前是把明细两列铺在技能列表下面——7 段一起展开，页面上多出一大片细碎文字，
 * 既看不清内容也把技能列表挤下去了；收进弹窗后页面保持干净，想看原文点一下就有。
 */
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
            只读 · 由 prompts/packs 目录维护
          </span>
          <Button variant="secondary" size="sm" onClick={onClose}>
            关闭
          </Button>
        </>
      }
    >
      <p className="text-caption leading-snug text-muted">
        共 {packs.length} 段，每轮按需求自动匹配 1–2 段注入，不常驻上下文。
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
                    className={`flex w-full items-baseline gap-2 rounded-[6px] px-2 py-1.5 text-left transition-colors ${
                      on
                        ? 'bg-brand-soft text-brand-strong'
                        : 'text-ink-soft hover:bg-surface-hover'
                    }`}
                  >
                    <span
                      className={`min-w-0 flex-1 truncate text-caption ${on ? 'font-semibold' : ''}`}
                      title={pack.title}
                    >
                      {pack.title}
                    </span>
                    <span className="shrink-0 text-[10px] tabular-nums text-faint">
                      {pack.chars} 字
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>

          {active ? (
            <div className="min-w-0 max-h-[54vh] overflow-y-auto rounded-control border border-line bg-surface-sunken/30 px-4 py-3">
              <div className="flex items-baseline gap-2">
                <h3 className="min-w-0 flex-1 text-mini font-semibold text-ink">{active.title}</h3>
                <span className="shrink-0 text-[10px] tabular-nums text-faint">
                  {active.chars} 字
                </span>
              </div>
              {active.keywords.length > 0 ? (
                <div className="mt-1.5 flex flex-wrap gap-1">
                  {active.keywords.slice(0, 10).map((keyword) => (
                    <span
                      key={keyword}
                      className="rounded-full bg-surface px-1.5 py-px text-[10px] text-muted"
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

const ALL = '全部';
/** 分类的展示顺序：从「最常用」到「专项」，只看名字就能排 */
const CATEGORY_ORDER = ['办公文档', '表格数据', '会议协作', '内容写作', '文件处理'];

export function SkillsPage() {
  const skills = useSkills();
  const [packs, setPacks] = useState<PromptPack[]>([]);
  const [packsOpen, setPacksOpen] = useState(false);
  const [keyword, setKeyword] = useState('');
  const [category, setCategory] = useState(ALL);
  const fileRef = useRef<HTMLInputElement>(null);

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

  const enabledCount = skills.items.filter((item) => item.enabled).length;

  /**
   * 分类筛选项：按固定的办公场景顺序排（后端给的是目录名字母序，读起来跳），
   * 没列进顺序表的新分类排在后面，避免以后加技能时被吞掉。
   */
  const categories = useMemo(() => {
    const merged = [...skills.categories];
    for (const item of skills.items) {
      if (item.category && !merged.includes(item.category)) merged.push(item.category);
    }
    const ordered = [...merged].sort((a, b) => {
      const left = CATEGORY_ORDER.indexOf(a);
      const right = CATEGORY_ORDER.indexOf(b);
      return (left < 0 ? 99 : left) - (right < 0 ? 99 : right);
    });
    return [ALL, ...ordered];
  }, [skills.categories, skills.items]);

  const query = keyword.trim().toLowerCase();
  const matches = useCallback(
    (item: {
      title: string;
      name: string;
      description: string;
      triggers: string[];
      category: string;
    }) => {
      if (category !== ALL && item.category !== category) return false;
      if (!query) return true;
      return [item.title, item.name, item.description, ...item.triggers].some((text) =>
        text.toLowerCase().includes(query),
      );
    },
    [category, query],
  );

  const installed = skills.items.filter(matches);
  const available = skills.catalog.filter((item) => !item.installed && matches(item));
  // 精选位：带角标的优先，且「必备精选」要排在「新功能推荐」前面（参考图也是这个顺序）
  const featured = skills.catalog
    .filter((item) => Boolean(item.badge) && !item.installed)
    .sort((a, b) => Number(a.badge !== '必备精选') - Number(b.badge !== '必备精选'))
    .slice(0, 2);
  const filtering = category !== ALL || query.length > 0;

  const loading = skills.status === 'loading' && skills.catalogStatus === 'loading';
  const failed = skills.status === 'error' && skills.catalogStatus === 'error';

  return (
    <PageShell
      title="技能"
      description="技能是可复用的做法包：添加后默认启用，写进系统提示词，Agent 按需参考。技能库里没添加的技能不占提示词，用到再加。"
      actions={
        <span className="flex items-center gap-2">
          <input
            ref={fileRef}
            type="file"
            accept=".md,.markdown"
            className="hidden"
            onChange={(event) => {
              const file = event.target.files?.[0];
              event.target.value = '';
              if (file) void skills.importFile(file);
            }}
          />
          <Button
            variant="secondary"
            size="sm"
            onClick={() => fileRef.current?.click()}
            leading={<IconPlus size={13} />}
          >
            导入技能
          </Button>
          <Button
            variant="secondary"
            size="sm"
            onClick={skills.reload}
            leading={<IconRefresh size={13} />}
          >
            刷新
          </Button>
        </span>
      }
    >
      {skills.notice ? (
        <p className="mb-3 rounded-control border border-brand-line bg-brand-soft px-3 py-1.5 text-caption text-brand-strong">
          {skills.notice}
        </p>
      ) : null}

      {/* 工具条：搜索 + 分类筛选，数字放右边当「库存」提示 */}
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <label className="flex h-8 w-full items-center gap-1.5 rounded-control border border-line bg-surface px-2 sm:w-56">
          <IconSearch size={13} className="shrink-0 text-faint" />
          <input
            value={keyword}
            onChange={(event) => setKeyword(event.target.value)}
            placeholder="搜索技能、触发词"
            aria-label="搜索技能"
            className="min-w-0 flex-1 bg-transparent text-caption text-ink placeholder:text-faint focus:outline-none"
          />
          {keyword ? (
            <IconButton
              label="清空搜索"
              className="h-5 w-5"
              tip={false}
              onClick={() => setKeyword('')}
            >
              <IconX size={11} />
            </IconButton>
          ) : null}
        </label>

        <div className="flex flex-wrap items-center gap-1">
          {categories.map((name) => (
            <button
              key={name}
              type="button"
              onClick={() => setCategory(name)}
              aria-pressed={category === name}
              className={`rounded-full px-2.5 py-1 text-caption font-medium transition-colors ${
                category === name
                  ? 'bg-ink text-surface'
                  : 'text-muted hover:bg-surface-hover hover:text-ink'
              }`}
            >
              {name}
            </button>
          ))}
        </div>

        <span className="ml-auto text-caption text-faint">
          已添加 {skills.items.length} · 可添加 {skills.catalog.filter((i) => !i.installed).length}
        </span>
      </div>

      {loading ? (
        <CardLoading label="正在读取技能…" />
      ) : failed ? (
        <CardError message={skills.error ?? '读取失败'} onRetry={skills.reload} />
      ) : (
        <>
          {featured.length > 0 && !filtering ? (
            <div
              className={`mb-4 grid gap-2.5 ${featured.length === 2 ? 'md:grid-cols-2' : ''}`}
              data-testid="skills-featured"
            >
              {featured.map((item) => (
                <FeaturedCard
                  key={item.name}
                  skill={item}
                  busy={skills.busyName === item.name}
                  onInstall={() => void skills.install(item.name)}
                />
              ))}
            </div>
          ) : null}

          <section>
            <div className="mb-2 flex items-center gap-2">
              <h2 className="text-mini font-semibold text-ink">已添加</h2>
              <Badge tone="neutral">
                {enabledCount} / {skills.items.length} 启用
              </Badge>
              <span className="ml-auto text-caption text-faint">
                系统提示词共 {skills.promptChars} 字
              </span>
            </div>

            <div className={GRID_CLASS} data-testid="skills-grid">
              {installed.length === 0 ? (
                <Card className="[grid-column:1/-1] px-4 py-5 text-center">
                  <p className="text-mini font-medium text-ink">
                    {filtering ? '没有匹配的已添加技能' : '还没有添加技能'}
                  </p>
                  <p className="mt-1 text-caption text-muted">
                    {filtering
                      ? '换个关键词，或把分类切回「全部」。'
                      : '从下面的技能库里点「添加」，或右上角「导入技能」上传自己的 SKILL.md。'}
                  </p>
                </Card>
              ) : (
                installed.map((skill) => (
                  <InstalledCard
                    key={skill.name}
                    skill={skill}
                    busy={skills.busyName === skill.name}
                    onToggle={(enabled) => void skills.toggle(skill.name, enabled)}
                    onRemove={() => void skills.remove(skill.name)}
                  />
                ))
              )}
            </div>
          </section>

          <section className="mt-5">
            <div className="mb-2 flex items-center gap-2">
              <h2 className="text-mini font-semibold text-ink">技能库</h2>
              <Badge tone="brand">
                {skills.catalog.filter((i) => !i.installed).length} 个可添加
              </Badge>
              <span className="ml-auto text-caption text-faint">添加后才进系统提示词</span>
            </div>

            <div className={GRID_CLASS} data-testid="skills-catalog">
              {skills.catalogStatus === 'error' ? (
                <Card className="[grid-column:1/-1] px-4 py-4">
                  <p className="text-caption text-danger">
                    技能库读取失败：{skills.catalogError ?? '未知原因'}
                  </p>
                  <Button variant="secondary" size="sm" className="mt-2" onClick={skills.reload}>
                    重试
                  </Button>
                </Card>
              ) : available.length === 0 ? (
                <p className="[grid-column:1/-1] px-1 py-2 text-caption text-faint">
                  {filtering
                    ? '没有匹配的技能。'
                    : '技能库里的技能都已经添加了；想加自定义做法就用右上角「导入技能」。'}
                </p>
              ) : (
                available.map((skill) => (
                  <CatalogCard
                    key={skill.name}
                    skill={skill}
                    busy={skills.busyName === skill.name}
                    onInstall={() => void skills.install(skill.name)}
                  />
                ))
              )}
            </div>
          </section>

          <PacksEntry packs={packs} onOpen={() => setPacksOpen(true)} />

          {packsOpen ? <PacksModal packs={packs} onClose={() => setPacksOpen(false)} /> : null}
        </>
      )}
    </PageShell>
  );
}
