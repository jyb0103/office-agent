import { useEffect, useMemo, useRef, useState } from 'react';
import {
  IconBook,
  IconChevronRight,
  IconClock,
  IconExternal,
  IconFile,
  IconSearch,
  IconX,
} from '../../shared/ui/Icons';
import { PageShell } from '../../shared/ui/PageShell';
import {
  Card,
  CardEmpty,
  IconButton,
  SectionLabel,
  Tooltip,
} from '../../shared/ui/primitives';
import { reviewKnowledgePacks } from './api';
import { KnowledgePackModal } from './KnowledgePackModal';
import {
  KNOWLEDGE_CATEGORY_DOMAIN_FULL,
  KNOWLEDGE_EFFECTIVE_DOMAINS,
  KNOWLEDGE_DOMAIN_BY_ID,
  KNOWLEDGE_PACKS,
  KNOWLEDGE_TOTAL_PACKS,
  KNOWLEDGE_TOTAL_RESOURCES,
  KNOWLEDGE_TOTAL_SECTIONS,
  SUGGESTED_QUERIES,
  packsOfCategory,
  packsOfDomain,
  searchKnowledgePacks,
  type KnowledgeHit,
  type KnowledgePack,
} from './knowledgePacks';
import {
  KnowledgeReviewBadge,
  KnowledgeReviewSummary,
} from './KnowledgeReviewBadge';
import type { KnowledgeReviewItem } from './contracts';

/**
 * 知识库 = 给**用户**查知识的企业专题库，Agent 也从这里取。
 *
 * 每个条目不是一句“小贴士”，而是一个可以独立阅读的知识包：
 * 3 个章节、公开来源和可下载清单。卡片本身是进入详情的入口，
 * 搜索同时匹配标题、摘要、章节正文、标签和来源；页面骨架保持图书馆式两栏。
 */

/** 命中处标一下检索词，多个词时标最靠前的那一处。 */
function Highlight({ text, query }: { text: string; query: string }) {
  const terms = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  if (!terms.length) return <>{text}</>;
  const lower = text.toLowerCase();
  let at = -1;
  let length = 0;
  for (const term of terms) {
    const found = lower.indexOf(term);
    if (found >= 0 && (at < 0 || found < at)) {
      at = found;
      length = term.length;
    }
  }
  if (at < 0) return <>{text}</>;
  return (
    <>
      {text.slice(0, at)}
      <mark className="rounded-chip bg-warn-soft px-0.5 text-warn">
        {text.slice(at, at + length)}
      </mark>
      {text.slice(at + length)}
    </>
  );
}

function charCountOf(pack: KnowledgePack): number {
  return pack.sections.reduce(
    (total, section) =>
      total + section.body.join('').length + (section.bullets?.join('').length ?? 0),
    0,
  );
}

function PackCard({
  item,
  query,
  index,
  review,
  onOpen,
}: {
  item: KnowledgeHit;
  query: string;
  index: number;
  review?: KnowledgeReviewItem;
  onOpen: () => void;
}) {
  const pack = item.pack;
  const source = pack.sources[0];
  const domainId = KNOWLEDGE_CATEGORY_DOMAIN_FULL[pack.category] ?? '';
  const domain = KNOWLEDGE_DOMAIN_BY_ID.get(domainId);
  /* 来源可访问性提示：读者点开前就该知道这个链接在国内能不能打开。
     优先展示国内来源；有国内来源时不必再提醒，反之才提示。 */
  const cnSource = pack.sources.find((item2) => item2.origin === 'cn');
  const showOriginHint = !cnSource && source?.origin === 'global';
  /* 悬停时给一张「章节目录」浮层：卡片上只放得下摘要，读者想知道这份包讲几章、
     从哪开始，不用先点开。气泡跟着光标落在右下方（不遮卡片本身的内容）。 */
  const chapterHint = (
    <span className="block">
      <span className="block font-medium text-tooltip-ink">本包含 {pack.sections.length} 章</span>
      <span className="mt-1 block space-y-0.5">
        {pack.sections.slice(0, 4).map((section, index) => (
          <span key={section.id} className="block">
            {String(index + 1).padStart(2, '0')} {section.heading}
          </span>
        ))}
        {pack.sections.length > 4 ? (
          <span className="block text-faint">另有 {pack.sections.length - 4} 章，点开看全文</span>
        ) : null}
      </span>
    </span>
  );
  return (
    <Tooltip
      content={chapterHint}
      delayMs={450}
      radius="panel"
      followPointer
      suppressOn="a, button"
      className="block"
    >
      <div
      role="button"
      tabIndex={0}
      aria-label={`查看知识包 ${pack.title}`}
      onClick={onOpen}
      onKeyDown={(event) => {
        if (event.currentTarget !== event.target) return;
        if (event.key === 'Enter' || event.key === ' ') {
          event.preventDefault();
          onOpen();
        }
      }}
      /* 多张卡同时入场会糊成一片：依次推迟 26ms，肉眼能看出「一张张浮起来」
         同一个 style 上挂 --pack-accent：本卡所属领域的颜色，供左侧色条与光晕共用。 */
      style={
        {
          animationDelay: `${index * 26}ms`,
          '--pack-accent': domainId
            ? `var(--knowledge-dot-${domainId}, var(--color-line-strong))`
            : 'var(--color-line-strong)',
        } as React.CSSProperties
      }
      className="knowledge-pack-card card-lift content-in group relative cursor-pointer overflow-hidden rounded-card border border-line bg-surface py-3 pr-4 pl-5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-line"
    >
      {/* 左侧色条：静止时中性，hover 浮现**本卡所属领域**的颜色。
          颜色与右侧导航圆点同源（同一个 --knowledge-dot-*），悬停哪一类、
          左边就是哪一类的颜色，比所有卡统一刷品牌蓝多一层归属感。
          4px 实条 + 14px 横向渐隐：只出现这两处，不铺底、不改字色。 */}
      <span
        aria-hidden="true"
        className="pointer-events-none absolute inset-y-0 left-0 w-3.5 opacity-0 transition-opacity duration-200 group-hover:opacity-100"
        style={{
          background:
            'linear-gradient(to right, color-mix(in srgb, var(--pack-accent) 26%, transparent), transparent)',
        }}
      />
      <span
        aria-hidden="true"
        className="pointer-events-none absolute inset-y-0 left-0 w-[3px] rounded-l-card bg-line-strong transition-[width,background-color] duration-200 group-hover:w-[4px] group-hover:bg-[var(--pack-accent)]"
      />
      <div className="flex items-start gap-3">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            {/* 卡片标题档 14px：原来用 text-mini（11.7px），和摘要几乎同号 */}
            <h3 className="min-w-0 text-card font-semibold text-ink transition-colors duration-200 group-hover:text-brand-strong">
              <Highlight text={pack.title} query={query} />
            </h3>
            {/* 分类徽标改中性 chip：色相不再重复编码分类 */}
            <span className="rounded-chip bg-surface-sunken px-1.5 py-[1px] text-micro text-muted">
              {pack.category}
            </span>
            {/* 准入徽标：只有没过审的才亮出来。全都过审时挂一圈徽标只是噪声。 */}
            <KnowledgeReviewBadge
              review={review}
              label={review?.verdict === 'fail' ? '审查未通过' : '审查有提醒'}
            />
            {/* 「知识包」chip 删掉：每张卡都是知识包，这个标签对所有卡都成立，
                没有区分作用，却占掉一行视觉预算。 */}
          </div>

          {/* 摘要（要读的内容）提到 12.5px / ink-soft：
              原来 10.8px 的 muted 是中文可读下限，眯着眼才看得清。 */}
          <p className="mt-1.5 text-body leading-relaxed text-ink-soft">
            <Highlight text={query ? item.snippet : pack.summary} query={query} />
          </p>
          {/* 「命中章节」不再单独占一行，并入元信息行 */}
          {query && item.matchedSection ? (
            <p className="mt-1 text-note text-faint">命中章节：{item.matchedSection}</p>
          ) : null}

          <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-note text-muted">
            {domain ? (
              <span className="inline-flex items-center gap-1">
                <IconBook size={11} />
                {domain.name}
              </span>
            ) : null}
            <span className="tabular-nums">{charCountOf(pack).toLocaleString('zh-CN')} 字</span>
            <span className="inline-flex items-center gap-1">
              <IconFile size={11} />
              {pack.resources.length} 份资料
            </span>
            <span className="inline-flex items-center gap-1">
              <IconClock size={11} />
              约 {pack.readMinutes} 分钟
            </span>
          </div>

          {/* 标签 chip 行删除：标签与元信息、摘要重复，而且 10px 的小字近乎不可读。
              标签在详情弹窗里仍然完整给出，信息没有丢，只是不在一张卡上挤五块。 */}

          <div className="mt-2.5 flex flex-wrap items-center gap-x-3 gap-y-1 border-t border-line/70 pt-2">
            {source ? (
              <Tooltip label={source.title} delayMs={200} followPointer className="inline-flex min-w-0">
                <a
                  href={source.url}
                  target="_blank"
                  rel="noreferrer"
                  onClick={(event) => event.stopPropagation()}
                  className="inline-flex min-w-0 items-center gap-1 text-note text-faint hover:text-brand-strong hover:underline"
                >
                  {/* 来源前圆点改中性：这是第三处重复的分类色 */}
                  <span aria-hidden="true" className="h-1.5 w-1.5 shrink-0 rounded-full bg-line-strong" />
                  <span className="truncate">来源：{source.title}</span>
                  <IconExternal size={10} className="shrink-0" />
                </a>
              </Tooltip>
            ) : null}
            {/* 全部来源都是国外站点时明确提示：读者点了打不开会怀疑知识不可靠，
                提前说明比事后解释好。 */}
            {showOriginHint ? (
              <span className="text-note text-faint">该来源为国外站点，访问可能需要网络条件</span>
            ) : null}
            <span className="ml-auto inline-flex items-center gap-0.5 text-note font-medium text-brand-strong">
              查看详情
              <IconChevronRight size={12} />
            </span>
          </div>
        </div>

        {/* 相关度：移到独立右列，量纲交给刻度条。
            原来「1.00相关度」挤成一个怪词，还跟标题抢同一条行的注意力；
            现在条形给量级、数字给精确值，颜色回到中性。 */}
        {item.score !== null ? (
          <div className="hidden w-[76px] shrink-0 flex-col items-end gap-1.5 sm:flex">
            <div className="flex h-[5px] w-11 overflow-hidden rounded-full bg-surface-sunken">
              <span
                className="block h-full rounded-full bg-brand"
                style={{ width: `${Math.round(item.score * 100)}%` }}
              />
            </div>
            <span className="text-note tabular-nums text-muted">{item.score.toFixed(2)}</span>
          </div>
        ) : null}
      </div>
    </div>
    </Tooltip>
  );
}

/**
 * 领域圆点：每个领域一个低饱和度色相，只出现在 6px 圆点上。
 *
 * 之前所有分类圆点都是中性灰，读者在导航里分不清分组；
 * 但色相一旦铺成底色或文字色，就跟「颜色只表达状态」打架了。
 * 所以色相只落在这一个圆点上——够用来定位，不抢状态色。
 */
function DomainDot({ domainId, active }: { domainId: string; active: boolean }) {
  return (
    <span
      aria-hidden="true"
      className="h-1.5 w-1.5 shrink-0 rounded-full transition-colors"
      style={{
        background: active
          ? 'var(--color-brand)'
          : `var(--knowledge-dot-${domainId}, var(--color-line-strong))`,
      }}
    />
  );
}

/**
 * 可滚动清单：超出设定高度时内部滚动。
 *
 * 这一版把底部那对「上翻 / 下翻」按钮删掉了（2026-12-07 用户要求）：清单本来
 * 就能用滚轮/触控板滚，按钮反而压住最后一行、还白占一条高度。留一道很轻的
 * 底部渐隐，既提示「下面还有」，又不会盖住计数。
 */
function ScrollBox({
  children,
  className = '',
  ariaLabel,
}: {
  children: React.ReactNode;
  /** 加给滚动容器本身：高度上限或 flex-1 由调用方决定 */
  className?: string;
  ariaLabel: string;
}) {
  /* 只在真的溢出时才画底部渐隐：容器没溢出还盖一层，会把最后一行压淡，
     看着像"底下还有东西"却怎么滚也滚不出来。 */
  const ref = useRef<HTMLDivElement>(null);
  const [over, setOver] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const check = () => setOver(el.scrollHeight > el.clientHeight + 1);
    check();
    el.addEventListener('scroll', check, { passive: true });
    let ro: ResizeObserver | null = null;
    if (typeof ResizeObserver !== 'undefined') {
      ro = new ResizeObserver(check);
      ro.observe(el);
    }
    return () => {
      el.removeEventListener('scroll', check);
      ro?.disconnect();
    };
  }, []);

  return (
    <div ref={ref} aria-label={ariaLabel} className={`overscroll-contain ${className}`}>
      {children}
      {/* 渐隐 1rem 高、不接收鼠标事件：贴住可视区底部，滚到底时自然消失 */}
      {over ? (
        <div
          aria-hidden="true"
          className="pointer-events-none sticky bottom-0 -mt-4 h-4 bg-gradient-to-t from-surface to-surface/0"
        />
      ) : null}
    </div>
  );
}

/**
 * 领域导航：按主题域分组，域内再列子分类。
 *
 * 域一行一条、整行可点、右侧标条目数（和下面子分类同一套行式，读起来是同一列清单）。
 * 之前域是横向换行的胶囊，两列排完只剩一小截高度，右栏卡片下面空出一大片；
 * 域总共只有 8 个，纵排也长不到哪儿去，正好把首屏这块空白吃掉。
 *
 * 高度有上限：这张卡最高 30rem，领域清单按 8 行封顶（再多就滚动 + 上下翻页按钮），
 * 子分类展开区固定 11.75rem 并内部滚动——展开/收起不会把右栏越拖越长。
 */
function DomainNav({
  activeDomain,
  activeCategory,
  onPickDomain,
  onPickCategory,
  showTitle = true,
}: {
  activeDomain: string | null;
  activeCategory: string | null;
  onPickDomain: (domainId: string | null) => void;
  onPickCategory: (category: string | null) => void;
  /** 大屏把标题提到卡片上方占位时传 false，卡内只留一句说明 */
  showTitle?: boolean;
}) {
  const navRef = useRef<HTMLDivElement>(null);
  /* 选中项跟随：领域和细分类各自是一块限高滚动区，点到靠下的行时
     滚动条必须跟着走，否则选中态落在可视区外面，看起来像“点了没反应”。
     这里用两边的视口矩形做差，不碰 offsetTop——列表的 offsetParent 不一定
     是滚动容器本身，用 offsetTop 算会把位置滚偏。只滚列表内部，不动整页。 */
  const reveal = (zone: 'domain' | 'category') => {
    const wrap = navRef.current;
    const row = wrap?.querySelector<HTMLElement>(`[data-zone="${zone}"][data-picked="true"]`);
    const scroller = row?.parentElement;
    if (!row || !scroller) return;
    const box = scroller.getBoundingClientRect();
    const rect = row.getBoundingClientRect();
    if (rect.top < box.top) scroller.scrollTop -= box.top - rect.top + 6;
    else if (rect.bottom > box.bottom) scroller.scrollTop += rect.bottom - box.bottom + 6;
  };
  useEffect(() => reveal('domain'), [activeDomain]);
  useEffect(() => reveal('category'), [activeCategory]);

  return (
    <div
      ref={navRef}
      className="rise-in flex max-h-[34rem] flex-col overflow-hidden rounded-card border border-line bg-surface px-4 py-3.5 shadow-card"
    >
      {showTitle ? <SectionLabel>按领域翻</SectionLabel> : null}
      <p className={`text-note text-faint ${showTitle ? 'mt-1' : ''}`}>选一个领域，再选细分类</p>

      {/* 域竖排成一列：每域一行，整行都是点按区，计数靠右对齐。
          高度按 6 行封顶（用户要求）：一屏先给 6 个领域，剩下的靠滚。
          列表再长也不把左栏卡片撑高——领域栏是导航，不是正文，
          它一高，下面的分类区和右栏全被推下去。
          6 行 ≈ 6×29 + 5 间隔 ≈ 192px；html 的 font-size 是「界面缩放」
          （默认 90%），1rem ≈ 14.4px，所以写 13.4rem 而不是 12rem。
          滚动条走 .scroll-quiet：不滚的时候看不见，指针进来才浮出来。 */}
      <ScrollBox
        ariaLabel="领域列表"
        className="scroll-quiet mt-2.5 max-h-[13.4rem] min-h-0 flex-1 space-y-1 overflow-y-auto pr-0.5"
      >
        {KNOWLEDGE_EFFECTIVE_DOMAINS.map((domain) => {
          const on = domain.id === activeDomain;
          const count = packsOfDomain(domain.id).length;
          return (
            <button
              key={domain.id}
              type="button"
              aria-pressed={on}
              data-zone="domain"
              data-picked={on ? 'true' : 'false'}
              onClick={() => onPickDomain(on ? null : domain.id)}
              className={`hover-lift-row flex w-full items-center gap-2 rounded-control border px-2.5 py-1.5 text-left text-note transition-colors ${
                on
                  ? 'border-brand-line bg-brand-soft font-medium text-brand-strong'
                  : 'border-transparent text-muted hover:bg-surface-hover hover:text-ink'
              }`}
            >
              <DomainDot domainId={domain.id} active={on} />
              <span className="min-w-0 flex-1 truncate">{domain.name}</span>
              <span className="tabular-nums text-faint">{count}</span>
            </button>
          );
        })}
      </ScrollBox>

      {/* 选中域后展开子分类。固定高度 + 内部滚动：子分类再多也只占这一截。 */}
      {activeDomain ? (
        <div className="mt-3 shrink-0 border-t border-line pt-3">
          <p className="text-note text-faint">
            {KNOWLEDGE_DOMAIN_BY_ID.get(activeDomain)?.summary}
          </p>
          <ScrollBox
            ariaLabel="细分类列表"
            className="mt-2 max-h-[11.75rem] space-y-0.5 overflow-y-auto pr-0.5"
          >
            {KNOWLEDGE_DOMAIN_BY_ID.get(activeDomain)?.categories.map((category) => {
              const on = category === activeCategory;
              const count = packsOfCategory(category).length;
              return (
                <button
                  key={category}
                  type="button"
                  aria-pressed={on}
                  data-zone="category"
                  data-picked={on ? 'true' : 'false'}
                  onClick={() => onPickCategory(on ? null : category)}
                  className={`hover-lift-row flex w-full items-center gap-2 rounded-control border px-2.5 py-1.5 text-left text-note transition-colors ${
                    on
                      ? 'border-brand-line bg-brand-soft font-medium text-brand-strong'
                      : 'border-transparent text-muted hover:bg-surface-hover hover:text-ink'
                  }`}
                >
                  <DomainDot domainId={activeDomain} active={on} />
                  <span className="min-w-0 flex-1 truncate">{category}</span>
                  <span className="tabular-nums text-faint">{count}</span>
                </button>
              );
            })}
          </ScrollBox>
        </div>
      ) : null}
    </div>
  );
}

export function KnowledgePage() {
  const [query, setQuery] = useState('');
  const [domain, setDomain] = useState<string | null>(null);
  const [category, setCategory] = useState<string | null>(null);
  const [page, setPage] = useState(0);
  const [selected, setSelected] = useState<KnowledgePack | null>(null);
  /* 准入结论：按知识包 id 存。判定在后端，页面只展示，不自己下结论。 */
  const [reviews, setReviews] = useState<Record<string, KnowledgeReviewItem>>({});
  const result = useMemo(
    () => searchKnowledgePacks(query, category, page, domain),
    [query, category, page, domain],
  );
  const browsing = result.level === 'browsing';

  /**
   * 整库一次审完。
   *
   * 一个包发一次请求会把列表加载拖垮，所以批量提交；
   * 拿不到结论时整块不渲染——宁可没有「已过审」标记，
   * 也不能给读者一个假的「全部通过」。
   */
  useEffect(() => {
    let cancelled = false;
    reviewKnowledgePacks(KNOWLEDGE_PACKS)
      .then((response) => {
        if (cancelled) return;
        const next: Record<string, KnowledgeReviewItem> = {};
        for (const item of response.items) {
          const key = item.pack_id || item.subject;
          if (key) next[key] = item;
        }
        setReviews(next);
      })
      .catch(() => {
        /* 后端没开就安静跳过，不在页面上报错 */
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const reviewItems = useMemo(() => Object.values(reviews), [reviews]);

  const reset = () => {
    setQuery('');
    setDomain(null);
    setCategory(null);
    setPage(0);
  };

  /**
   * 选域时清掉子分类：子分类属于某个域，换域后留着旧域的分类会筛出空列表。
   */
  const pickDomain = (domainId: string | null) => {
    setDomain(domainId);
    setCategory(null);
    setQuery('');
    setPage(0);
  };

  const pickCategory = (next: string | null) => {
    setCategory(next);
    setQuery('');
    setPage(0);
  };

  return (
    <PageShell
      title="知识库"
      description="面向企业文档办公与论文写作的专题知识库：搜一个词就能命中章节、来源与可下载清单。"
    >
      {/* 页面级总概括框：整页最顶上、铺满一整栏，描边走 summary-frame 的彩色渐变。
          原来那条 1px 顶边渐变线换掉了——它只在顶边有一道，浅色下几乎看不见。 */}
      <Card className="summary-frame mb-5 px-4 py-3.5">
        {/* 搜索框：满宽 1199px → 620px，h36 → h44，底色改 surface。
            原来它和同页的 chip 一样高，又是凹陷底，看着像一个普通输入框；
            这是这一页唯一的主控件，现在给它该有的体量。 */}
        <label className="search-glow flex h-11 w-full max-w-[620px] items-center gap-2.5 rounded-control border border-line-strong bg-surface px-3">
          <span className="grid h-7 w-7 shrink-0 place-items-center rounded-[8px] bg-brand-soft text-brand-strong">
            <IconSearch size={14} />
          </span>
          <input
            value={query}
            onChange={(event) => {
              setQuery(event.target.value);
              setDomain(null);
              setCategory(null);
              setPage(0);
            }}
            placeholder="搜索知识包、章节或来源，比如：论文格式、参考文献、简历模板…"
            aria-label="检索知识库"
            /* placeholder 从 faint 提到 muted：原来 3.81:1 不达 AA，
               页面最重要的引导语反而是最不可读的那行。 */
            className="min-w-0 flex-1 bg-transparent text-regular text-ink placeholder:text-muted focus:outline-none"
          />
          {query ? (
            <IconButton
              label="清空检索"
              tip={false}
              className="h-6 w-6"
              onClick={reset}
            >
              <IconX size={12} />
            </IconButton>
          ) : null}
        </label>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <span className="mr-0.5 text-note text-faint">大家常搜</span>
          {SUGGESTED_QUERIES.map((word) => (
            <button
              key={word}
              type="button"
              onClick={() => {
                setQuery(word);
                setDomain(null);
                setCategory(null);
                setPage(0);
              }}
              data-on={query === word ? '1' : undefined}
              className={`pill-surface rounded-full border px-3 py-1 text-note transition-[color,background-color,border-color,transform,box-shadow] duration-150 ease-out hover:-translate-y-px hover:shadow-card ${
                query === word
                  ? 'border-brand-line bg-brand-soft font-medium text-brand-strong hover:bg-brand-soft/80'
                  : 'border-line bg-surface text-muted hover:border-line-strong hover:bg-surface-soft hover:text-ink'
              }`}
            >
              {word}
            </button>
          ))}
          {/* 「企业知识库」状态标签从顶栏挪到这里：
              顶栏那枚品牌蓝实心 chip 说的是「这是什么」，不是「你能做什么」，
              状态不该占操作位。改成中性 chip + 语料统计，位置也归到它该在的工具条上。 */}
          <span className="ml-auto flex items-center gap-2.5 text-note text-faint">
            {/* 准入概览：读者一进来就知道这批内容不是随手塞进来的。 */}
            <KnowledgeReviewSummary items={reviewItems} />
            <span className="inline-flex items-center gap-1.5 rounded-full border border-line bg-surface-sunken px-2 py-[3px] text-micro font-medium text-muted">
              <span aria-hidden="true" className="h-1.5 w-1.5 rounded-full bg-warn" />
              企业知识库
            </span>
            <span className="tabular-nums">
              收录 {KNOWLEDGE_TOTAL_PACKS} 个专题 · {KNOWLEDGE_TOTAL_SECTIONS} 个章节 ·{' '}
              {KNOWLEDGE_TOTAL_RESOURCES} 份资料
            </span>
          </span>
        </div>
      </Card>

      <div className="grid gap-x-6 lg:grid-cols-[minmax(0,1fr)_288px]">
        {/* 第一行：左列工具条 / 右栏标题。两行网格让右栏卡片的上沿自动跟左列首卡齐平，
            标题正好落进原来那截 36px 的空白里。 */}
        <div className="mb-2.5 flex items-baseline gap-2.5">
          <SectionLabel>
            {category
              ? `分类 · ${category}`
              : domain
                ? `领域 · ${KNOWLEDGE_DOMAIN_BY_ID.get(domain)?.name ?? domain}`
                : browsing
                  ? '随便翻翻'
                  : '检索结果'}
          </SectionLabel>
          <span className="text-note tabular-nums text-faint">{result.hits.length} 条</span>
          <div className="ml-auto flex items-center gap-2.5 text-note text-muted">
            {browsing ? (
              <>
                <span className="tabular-nums">
                  第 {result.page + 1} / {result.pageCount} 批 · 共 {result.matched} 条
                </span>
                {result.pageCount > 1 ? (
                  <button
                    type="button"
                    onClick={() => setPage((current) => current + 1)}
                    className="rounded-full border border-line bg-surface px-2.5 py-1 text-note text-muted transition-colors hover:border-line-strong hover:text-ink"
                  >
                    换一批
                  </button>
                ) : null}
              </>
            ) : (
              <span>
                {result.matched > result.hits.length
                  ? `共命中 ${result.matched} 条，先看前 ${result.hits.length} 条`
                  : '按相关度排序'}
              </span>
            )}
          </div>
        </div>

        {/* 右栏标题：只在宽屏外置（小屏仍留在卡片里，避免多出一行孤零零的标题）。
            这里只放标题与领域数——「选一个领域，再选细分类」留在卡内说一次就够，
            两处都写会在同一屏重复同一句话。 */}
        <div className="mb-2.5 hidden items-baseline gap-2 lg:flex">
          <SectionLabel>按领域翻</SectionLabel>
          <span className="text-note text-faint">{KNOWLEDGE_EFFECTIVE_DOMAINS.length} 个领域</span>
        </div>

        <div>
          {result.hits.length ? (
            <div className="space-y-2.5">
              {result.hits.map((item, index) => (
                <PackCard
                  key={item.pack.id}
                  item={item}
                  query={query}
                  index={index}
                  review={reviews[item.pack.id]}
                  onOpen={() => setSelected(item.pack)}
                />
              ))}
            </div>
          ) : (
            <Card>
              <CardEmpty label="没找到相关的内容" hint="换个更常见的说法试试，或点上面的常用词" />
            </Card>
          )}
        </div>

        {/* 右栏：sticky 吸顶、宽度 288px（原来 300px），主栏与右栏间距 14.4 → 24px。
            「关于这个库」这个模块整块删掉了：它讲的是「这个库是什么」，
            而这件事页面描述、工具条统计和「按领域翻」三处都已经在讲，
            留着只是把右栏撑到超出视口。现在右栏只留一个真正有用的入口。 */}
        <aside className="mt-6 flex flex-col gap-4 lg:col-start-2 lg:row-start-2 lg:mt-0">
          <DomainNav
            showTitle={false}
            activeDomain={domain}
            activeCategory={category}
            onPickDomain={pickDomain}
            onPickCategory={pickCategory}
          />
        </aside>
      </div>
      {selected ? (
        <KnowledgePackModal
          pack={selected}
          review={reviews[selected.id]}
          onClose={() => setSelected(null)}
        />
      ) : null}
    </PageShell>
  );
}
