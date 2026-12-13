import { useEffect, useRef, useState } from 'react';
import { saveTextFile } from '../../shared/lib/download';
import {
  IconBook,
  IconChevronDown,
  IconClock,
  IconCollapse,
  IconDownload,
  IconExpand,
  IconExternal,
  IconFile,
  IconLink,
} from '../../shared/ui/Icons';
import { Button, IconButton, Modal, SectionLabel } from '../../shared/ui/primitives';
import {
  markdownToHtml,
  packToMarkdown,
  resourceFormats,
  type KnowledgePack,
  type KnowledgeResource,
  type KnowledgeResourceFormat,
  type KnowledgeSource,
} from './knowledgePacks';
import { KnowledgeReviewBadge } from './KnowledgeReviewBadge';
import { reviewIssueText, reviewPresentation } from './reviewPresentation';
import type { KnowledgeReviewItem } from './contracts';

/**
 * 章节标题自带「1. 2. 3.」序号，组件又渲染一遍「01」，
 * 合成出来是「01. 1. 先定页面，再动文字」——双重编号。
 * 组件这一侧保留 01（它是位置提示，跟目录对得上），
 * 标题里的自带序号去掉。
 */
function stripSectionNumber(heading: string): string {
  return heading.replace(/^\d+\.\s*/, '');
}

/**
 * 找出真正会滚动的祖先容器。
 *
 * 弹窗正文外面还套着两层 overflow-y-auto 的容器，scrollIntoView 会把
 * 最外层的 window 一起卷动——用户看到的是「点了没反应」。
 * 直接找到最近的可滚动祖先、只改它的 scrollTop，行为才可控。
 */
function findScrollParent(element: HTMLElement): HTMLElement | null {
  let node = element.parentElement;
  while (node) {
    const style = window.getComputedStyle(node);
    if (/(auto|scroll)/.test(style.overflowY)) return node;
    node = node.parentElement;
  }
  return null;
}

/**
 * 知识包详情：左侧目录 + 右侧全文 + 底部资料与来源。
 *
 * 这里刻意不把全文拆成多个路由：知识库的主任务是“快速查、马上用”，
 * 弹窗能保留列表位置，Esc 一关就回到刚才那一条；需要长读时也可以整包下载。
 */
export function KnowledgePackModal({
  pack,
  review,
  onClose,
}: {
  pack: KnowledgePack;
  review?: KnowledgeReviewItem;
  onClose: () => void;
}) {
  const [activeSection, setActiveSection] = useState(pack.sections[0]?.id ?? '');
  const [notice, setNotice] = useState('');
  const [openResourceId, setOpenResourceId] = useState<string | null>(null);
  /** 全屏阅读：与技能详情共用同一套「右上角放大 / 退出」入口 */
  const [fullscreen, setFullscreen] = useState(false);
  const bodyRef = useRef<HTMLDivElement>(null);
  const charCount = pack.sections.reduce(
    (total, section) =>
      total + section.body.join('').length + (section.bullets?.join('').length ?? 0),
    0,
  );

  useEffect(() => {
    setActiveSection(pack.sections[0]?.id ?? '');
    setNotice('');
    setOpenResourceId(null);
    bodyRef.current?.scrollTo?.({ top: 0 });
  }, [pack.id, pack.sections]);

  /**
   * 把目标滚到滚动容器顶部。用「目标与容器的 rect 差」算位置：
   * 全屏时正文自己就是滚动容器，offsetTop 会相对最近的定位祖先，
   * 直接减 12 在两种高度下都可能偏；rect 差在普通弹窗和全屏下都成立。
   */
  const scrollToTarget = (target: HTMLElement) => {
    const scroller = findScrollParent(target);
    if (!scroller) {
      target.scrollIntoView({ behavior: 'smooth', block: 'start' });
      return;
    }
    const top =
      target.getBoundingClientRect().top -
      scroller.getBoundingClientRect().top +
      scroller.scrollTop -
      12;
    scroller.scrollTo({ top: Math.max(0, top), behavior: 'smooth' });
  };

  const jumpTo = (sectionId: string) => {
    setActiveSection(sectionId);
    const target = bodyRef.current?.querySelector<HTMLElement>(
      `#knowledge-section-${pack.id}-${sectionId}`,
    );
    if (target) scrollToTarget(target);
  };

  /**
   * 跳到文末的资料区。
   *
   * 原来这里用 `href="#knowledge-resources"` + preventDefault + scrollIntoView，
   * 实测点了没反应：弹窗的滚动容器不是 window，而 scrollIntoView 在
   * 嵌套滚动容器里会把最外层 window 一起滚，页面跟着顶上去又被拉回，
   * 结果就是「点了像没点」。现在直接找到滚动容器改 scrollTop，位置可控。
   */
  const jumpToResources = () => {
    const target = bodyRef.current?.querySelector<HTMLElement>('#knowledge-resources');
    if (!target) return;
    scrollToTarget(target);
    setNotice('已跳到可下载资料与参考来源');
  };

  const downloadResource = (resource: KnowledgeResource, format: KnowledgeResourceFormat) => {
    const target = resourceFormats(resource).find((item) => item.format === format);
    if (!target) return;
    saveTextFile(target.filename, target.content, target.mime);
    setNotice(`已下载：${target.filename}`);
  };

  const downloadPack = () => {
    saveTextFile(`${pack.title}.md`, packToMarkdown(pack), 'text/markdown;charset=utf-8');
    setNotice('已下载整包 Markdown，可直接复制到文档或知识库');
  };

  return (
    <Modal
      title={pack.title}
      subtitle={
        <>
          <span className="inline-flex items-center gap-1 whitespace-nowrap text-ink-soft">
            <IconBook size={11} />
            {pack.category}
          </span>
          <span aria-hidden className="text-line-strong">
            ·
          </span>
          <span className="whitespace-nowrap">{pack.sections.length} 个章节</span>
          <span aria-hidden className="text-line-strong">
            ·
          </span>
          <span className="inline-flex items-center gap-1 whitespace-nowrap">
            <IconClock size={11} />
            约 {pack.readMinutes} 分钟
          </span>
          <span aria-hidden className="hidden text-line-strong sm:inline">
            ·
          </span>
          <span className="hidden whitespace-nowrap sm:inline">更新于 {pack.updatedAt}</span>
        </>
      }
      size="lg"
      fullscreen={fullscreen}
      onClose={onClose}
      actions={
        <IconButton
          label={fullscreen ? '退出全屏' : '全屏查看'}
          className="h-7 w-7"
          onClick={() => setFullscreen((value) => !value)}
        >
          {fullscreen ? <IconCollapse size={14} /> : <IconExpand size={14} />}
        </IconButton>
      }
      footer={
        <>
          <span className="mr-auto min-w-0 truncate text-caption text-faint" aria-live="polite">
            {notice || `共 ${pack.sections.length} 章 · ${pack.resources.length} 份资料 · ${pack.sources.length} 个来源`}
          </span>
          <Button
            size="sm"
            variant="secondary"
            leading={<IconDownload size={13} />}
            onClick={downloadPack}
          >
            下载整包
          </Button>
          <Button size="sm" variant="secondary" data-modal-close>
            关闭
          </Button>
        </>
      }
    >
      <div
        ref={bodyRef}
        className={
          fullscreen
            ? 'h-full overflow-y-auto overscroll-contain px-4 py-3'
            : 'px-5 py-4'
        }
      >
        {/* 摘要块改中性底：原来用领域色浅底，而色相承担不了「区分分类」，
            同一套库里多个分类撞成同一个底色，看起来像状态标记。 */}
        <div className="mb-4 rounded-control border border-line bg-surface-soft px-3.5 py-3">
          <p className="doc-indent text-[calc(13.5px*var(--font-scale))] leading-[1.8] text-muted">
            {pack.summary}
          </p>
          <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
            <span className="rounded-chip bg-surface-sunken px-1.5 py-[1px] text-[calc(11px*var(--font-scale))] text-muted">
              {pack.category}
            </span>
            <span className="text-[calc(11px*var(--font-scale))] text-faint">
              适用：{pack.audience}
            </span>
            {pack.tags.map((tag) => (
              <span
                key={tag}
                className="rounded-chip border border-line bg-surface/70 px-1.5 py-[1px] text-[calc(11px*var(--font-scale))] text-muted"
              >
                {tag}
              </span>
            ))}
          </div>
        </div>

        {/* 准入审查条：这份内容进库前过没过审，当场说清楚。
            有问题时把具体意见列出来，读者不用猜「为什么标成有提醒」。 */}
        {review ? (
          <div className="mt-2.5 flex flex-wrap items-center gap-2 rounded-control border border-line bg-surface-sunken/60 px-3 py-2">
            <KnowledgeReviewBadge review={review} showPass />
            <span className="text-[calc(11.5px*var(--font-scale))] leading-relaxed text-muted">
              {review.verdict === 'pass'
                ? reviewPresentation(review.verdict).summary
                : reviewIssueText(review)}
            </span>
          </div>
        ) : null}

        <div className="grid gap-5 lg:grid-cols-[188px_minmax(0,1fr)]">
          <aside className="min-w-0">
            <div className="lg:sticky lg:top-0">
              <SectionLabel>本包目录</SectionLabel>
              <nav aria-label={`${pack.title}目录`} className="mt-2 space-y-1">
                {pack.sections.map((section, index) => {
                  const on = section.id === activeSection;
                  return (
                    <button
                      key={section.id}
                      type="button"
                      onClick={() => jumpTo(section.id)}
                      className={`flex w-full items-start gap-2 rounded-control border px-2 py-1.5 text-left text-caption leading-snug transition-colors ${
                        on
                          ? 'border-brand-line bg-brand-soft font-medium text-brand-strong'
                          : 'border-transparent text-muted hover:bg-surface-hover hover:text-ink'
                      }`}
                    >
                      {/* 目录序号与正文标题序号同源（都用 01 / 02 / 03），
                          以前这里写 1、正文写 01，点一下就对不上号。 */}
                      <span className="mt-[1px] w-4 shrink-0 tabular-nums text-faint">
                        {String(index + 1).padStart(2, '0')}
                      </span>
                      <span className="min-w-0">{stripSectionNumber(section.heading)}</span>
                    </button>
                  );
                })}
              </nav>

              {/* 资料与来源卡上移贴住目录卡：原来中间隔着一大段空白，
                  卡片浮在半空，读者以为下面还有内容。 */}
              <div className="mt-3 rounded-control border border-line bg-surface-sunken px-2.5 py-2.5">
                <SectionLabel>资料与来源</SectionLabel>
                <p className="mt-1 text-[calc(11px*var(--font-scale))] leading-relaxed text-faint">
                  约 {charCount.toLocaleString('zh-CN')} 字 · {pack.resources.length} 份可下载资料 ·{' '}
                  {pack.sources.length} 个公开来源
                </p>
                {/* 跳转改成按钮 + 显式改滚动容器的 scrollTop。
                    原来用 <a href="#..."> 会被浏览器当成页面锚点，
                    在弹窗里点完只改地址栏、内容不动——看起来就是「点了没反应」。 */}
                <button
                  type="button"
                  onClick={jumpToResources}
                  className="mt-2 inline-flex items-center gap-1 text-caption font-medium text-brand-strong hover:underline"
                >
                  跳到资料与来源
                  <IconChevronDown size={10} />
                </button>
              </div>
            </div>
          </aside>

          <article className="min-w-0">
            {pack.sections.map((section, index) => (
              <section
                key={section.id}
                id={`knowledge-section-${pack.id}-${section.id}`}
                className="scroll-mt-3 border-b border-line pb-5 last:border-b-0 last:pb-0 [&+&]:pt-5"
              >
                <div className="flex items-baseline gap-2.5">
                  <span className="text-[calc(11px*var(--font-scale))] font-medium tabular-nums text-faint">
                    {String(index + 1).padStart(2, '0')}
                  </span>
                  {/* 章节标题 11.7px → 15px。
                      原来标题比正文（14px）还小，层级是倒的：读者在弹窗里
                      找不到章节从哪开始。标题必须大于正文。 */}
                  <h3 className="text-[calc(15px*var(--font-scale))] leading-[23px] font-semibold text-ink">
                    {stripSectionNumber(section.heading)}
                  </h3>
                </div>
                <div className="mt-2 space-y-2">
                  {section.body.map((paragraph) => (
                    <p
                      key={paragraph}
                      className="doc-indent text-[calc(13.5px*var(--font-scale))] leading-[25px] text-muted"
                    >
                      {paragraph}
                    </p>
                  ))}
                </div>
                {section.bullets?.length ? (
                  /* 项目符号块也改中性底：原来与摘要块同属一套领域色，
                     两片色块连在一起像一张大色卡；项目符号本身用品牌色，
                     强调「这些是要点」，而不是「这是一类内容」。 */
                  <ul className="mt-2.5 space-y-1.5 rounded-control border border-line bg-surface-soft px-3 py-2.5">
                    {section.bullets.map((bullet) => (
                      <li
                        key={bullet}
                        className="flex gap-2 text-[calc(13px*var(--font-scale))] leading-relaxed text-muted"
                      >
                        <span aria-hidden="true" className="mt-[7px] h-1 w-1 shrink-0 rounded-full bg-brand" />
                        <span>{bullet}</span>
                      </li>
                    ))}
                  </ul>
                ) : null}
              </section>
            ))}

            <section id="knowledge-resources" className="mt-5 scroll-mt-3">
              <div className="flex items-center gap-2">
                <SectionLabel>可下载资料</SectionLabel>
                <span className="text-[calc(11px*var(--font-scale))] text-faint">
                  打开就能用：模板直接填、速查卡直接贴
                </span>
              </div>
              <div className="mt-2 space-y-2">
                {pack.resources.map((resource) => {
                  const formats = resourceFormats(resource);
                  const expanded = openResourceId === resource.filename;
                  return (
                    <div
                      key={resource.filename}
                      className="rounded-control border border-line bg-surface px-3 py-2.5"
                    >
                      <div className="flex items-start gap-2.5">
                        <span className="mt-0.5 grid h-7 w-7 shrink-0 place-items-center rounded-[8px] border border-line bg-surface-sunken text-muted">
                          <IconFile size={13} />
                        </span>
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
                            <span className="text-caption font-medium text-ink">{resource.name}</span>
                            <span className="font-mono text-[calc(10px*var(--font-scale))] text-faint">
                              {resource.filename}
                            </span>
                          </div>
                          <p className="mt-0.5 text-[calc(11px*var(--font-scale))] leading-relaxed text-muted">
                            {resource.description}
                          </p>
                        </div>
                        <div className="flex shrink-0 items-center gap-1.5">
                          {/* 在线预览：不用下载就能看内容。用户问「这资料长什么样」时，
                              不该被迫先落一份文件到本地。 */}
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => setOpenResourceId(expanded ? null : resource.filename)}
                          >
                            {expanded ? '收起' : '预览'}
                          </Button>
                          {/* 多格式下拉：一份资料给 md / txt / html / csv 几种形态，
                              拿到的文件能直接用，不用自己再转一次。 */}
                          <ResourceFormatMenu
                            formats={formats}
                            onPick={(format) => downloadResource(resource, format)}
                          />
                        </div>
                      </div>
                      {expanded ? (
                        <div className="mt-2.5 rounded-control border border-line bg-surface-soft p-2">
                          <div className="mb-1.5 flex items-center gap-2 px-0.5">
                            <span className="text-[calc(10.5px*var(--font-scale))] text-faint">
                              下载后 Word 打开就长这样
                            </span>
                            <span className="ml-auto truncate font-mono text-[calc(10px*var(--font-scale))] text-faint">
                              {formats[0]?.filename}
                            </span>
                          </div>
                          <ResourcePreview resource={resource} />
                        </div>
                      ) : null}
                    </div>
                  );
                })}
              </div>
            </section>

            <section className="mt-5">
              <div className="flex items-center gap-2">
                <SectionLabel>参考来源</SectionLabel>
                <span className="text-[calc(11px*var(--font-scale))] text-faint">
                  只收「打开即正文」的页面；要登录、只到首页的一律不收录
                </span>
              </div>
              <SourceList sources={pack.sources} />
            </section>
          </article>
        </div>
      </div>
    </Modal>
  );
}

/**
 * 资料预览：直接显示下载后 Word 打开的样子。
 *
 * 上一版有个分叉——表格资料给一张光秃秃的表，其他资料给正文段落——
 * 用户看到的是「一堆参数」而不是一份能交出去的文件，评价是「几乎没用」。
 * 现在统一放进 iframe，渲染的就是下载的第一项（Word 文档）；
 * 所见即所得，点下载之前就知道拿到手长什么样、能不能用。
 */
function ResourcePreview({ resource }: { resource: KnowledgeResource }) {
  const html = markdownToHtml(resource.content, resource.name, resource.table);
  return (
    <iframe
      title={`${resource.name}（下载后 Word 打开的样子）`}
      srcDoc={html}
      sandbox=""
      className="h-80 w-full rounded-[4px] border border-line bg-white"
    />
  );
}

/** 直链判定：路径里真的有内容层级（文章页 / 具体条目），不是站点首页或栏目首页。 */
function isDeepLink(url: string): boolean {
  try {
    const parsed = new URL(url);
    const segments = parsed.pathname.split('/').filter(Boolean);
    return parsed.pathname.endsWith('.html') || segments.length >= 3;
  } catch {
    return false;
  }
}

function SourceRow({ source, index }: { source: KnowledgeSource; index: number }) {
  return (
    <li className="rounded-control border border-line bg-surface-sunken/50 px-3 py-2">
      <a
        href={source.url}
        target="_blank"
        rel="noreferrer"
        className="group/link flex items-start gap-2 text-caption text-ink hover:text-brand-strong"
      >
        <span className="mt-[2px] grid h-4 w-4 shrink-0 place-items-center rounded-full bg-brand-soft text-[calc(10px*var(--font-scale))] font-medium text-brand">
          {index}
        </span>
        <span className="min-w-0 flex-1">
          <span className="flex items-center gap-1 font-medium">
            {source.title}
            <IconLink size={10} className="shrink-0 text-faint group-hover/link:text-brand" />
          </span>
          <span className="mt-0.5 block text-[calc(11px*var(--font-scale))] text-faint">
            {source.publisher}
            {source.note ? ` · ${source.note}` : ''}
          </span>
        </span>
        {/* 直达正文用中性灰小签：比「国内可访问」深半档，只留一点点对比，不抢标题 */}
        {isDeepLink(source.url) ? (
          <span className="mt-0.5 shrink-0 rounded-chip border border-line/70 bg-surface-sunken px-1.5 py-[1px] text-[calc(10px*var(--font-scale))] text-muted">
            直达正文
          </span>
        ) : source.origin === 'cn' ? (
          <span className="mt-0.5 shrink-0 rounded-chip border border-line/50 bg-surface px-1.5 py-[1px] text-[calc(10px*var(--font-scale))] text-faint">
            国内可访问
          </span>
        ) : null}
        <IconExternal size={11} className="mt-1 shrink-0 text-faint group-hover/link:text-brand" />
      </a>
    </li>
  );
}

/**
 * 来源清单：国内可访问的排在前面。
 *
 * 之前所有知识包的来源都是微软 / Adobe，国内点开经常加载不出来，
 * 读者会以为知识本身不可靠。现在按可访问性排序并标注，
 * 国内来源作为核对原文的首选入口。
 */
function SourceList({ sources }: { sources: KnowledgeSource[] }) {
  const ordered = [...sources].sort((left, right) => {
    const leftCn = left.origin === 'cn' ? 0 : 1;
    const rightCn = right.origin === 'cn' ? 0 : 1;
    return leftCn - rightCn;
  });
  return (
    <ul className="mt-2 space-y-2">
      {ordered.map((source, index) => (
        <SourceRow key={`${source.url}-${index}`} source={source} index={index + 1} />
      ))}
    </ul>
  );
}

/**
 * 资料下载菜单：一份资料给几种能直接打开的文件。
 *
 * 原来给 md / txt / html / csv，四种里有三种普通用户打不开或打开是源码。
 * 现在只剩 Word / Excel / 纯文本，每一项都写明「双击之后会发生什么」。
 */
function ResourceFormatMenu({
  formats,
  onPick,
}: {
  formats: { format: KnowledgeResourceFormat; label: string; filename: string; mime: string; content: string }[];
  onPick: (format: KnowledgeResourceFormat) => void;
}) {
  const [open, setOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDocClick = (event: MouseEvent) => {
      if (!menuRef.current?.contains(event.target as Node)) setOpen(false);
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', onDocClick);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDocClick);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  if (formats.length <= 1) {
    const only = formats[0];
    return (
      <Button
        size="sm"
        variant="ghost"
        leading={<IconDownload size={12} />}
        onClick={() => only && onPick(only.format)}
      >
        下载
      </Button>
    );
  }

  return (
    <div ref={menuRef} className="relative">
      <Button
        size="sm"
        variant="ghost"
        leading={<IconDownload size={12} />}
        trailing={<IconChevronDown size={11} />}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
      >
        下载
      </Button>
      {open ? (
        <div
          role="menu"
          className="absolute bottom-full right-0 z-20 mb-1 w-56 overflow-hidden rounded-control border border-line bg-surface py-1 shadow-pop"
        >
          {formats.map((item) => (
            <button
              key={item.format}
              type="button"
              role="menuitem"
              onClick={() => {
                setOpen(false);
                onPick(item.format);
              }}
              className="flex w-full flex-col items-start gap-0.5 px-3 py-1.5 text-left transition-colors hover:bg-surface-hover"
            >
              <span className="text-caption font-medium text-ink">{item.label}</span>
              <span className="font-mono text-[calc(10px*var(--font-scale))] text-faint">
                {item.filename}
              </span>
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}
