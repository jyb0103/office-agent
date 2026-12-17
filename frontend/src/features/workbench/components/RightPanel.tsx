import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { errorMessage } from '../../../shared/lib/api';
import { saveRemoteFile } from '../../../shared/lib/download';
import {
  IconChevronRight,
  IconDownload,
  IconEye,
  IconFile,
  IconShield,
  IconSparkle,
} from '../../../shared/ui/Icons';
import { Badge, IconButton, Tooltip } from '../../../shared/ui/primitives';
import { useToast } from '../../../shared/ui/toast-context';
import {
  ArtifactCard,
  ArtifactInlinePreview,
  artifactsApi,
  artifactTypeStyle,
  type PreviewPanelWidth,
} from '../../artifacts';
import { PREVIEW_SLIDE_SETTLE_MS } from '../../artifacts/preview-width';
import { DesktopAppCard } from './DesktopAppCard';
import type { TimelineItem } from '../state/types';
import type { ArtifactItem } from '../state/workbench';

/**
 * 右栏：本会话的产物仓库与调用过的技能。
 *
 * 布局照「分组清单」的老办法做，不套卡片：
 *   组名一行（灰、小）→ 组内一行一条 → 组尾「查看更多」→ 一条极细的分组线。
 * 上一版每组挂卡片、空组写「暂无」、组名带计数，读起来像四张小报贴在一起；
 * 现在把每组压成一段清单，右栏才像一列"仓库目录"，一屏能扫完更多东西。
 *
 * 四组顺序固定：文档 / 表格 / 图片与视频 / 技能（技能来自本会话实际调用的
 * skill.open，按调用顺序去重；没有调用过就不出这一组）。
 */
const GROUPS: readonly { id: string; label: string; types: readonly string[] }[] = [
  { id: 'doc', label: '文档', types: ['docx', 'pdf', 'txt', 'md', 'html', 'pptx'] },
  { id: 'sheet', label: '表格', types: ['xlsx', 'csv'] },
  { id: 'media', label: '图片与视频', types: ['image', 'video'] },
];

const GROUPED_TYPES = new Set(GROUPS.flatMap((group) => group.types));

export interface SessionSkill {
  name: string;
  title: string;
}

/** 从时间线提取本会话实际打开过的技能（成功的 skill.open，按 name 去重保序）。 */
export function collectUsedSkills(timeline: TimelineItem[] | undefined): SessionSkill[] {
  const seen = new Set<string>();
  const skills: SessionSkill[] = [];
  for (const item of timeline ?? []) {
    if (item.kind !== 'tool') continue;
    const call = item.tool;
    if (call.tool !== 'skill.open' || !call.ok || call.skipped) continue;
    const output = (call.output ?? {}) as Record<string, unknown>;
    const input = (call.input ?? {}) as Record<string, unknown>;
    const name = String(output.name ?? input.name ?? '').trim();
    if (!name || seen.has(name)) continue;
    seen.add(name);
    const title = String(output.title ?? input.title ?? name).trim() || name;
    skills.push({ name, title });
  }
  return skills;
}

/**
 * 每组默认摊开几条。
 *
 * 5 是在小窗口下定的口径；屏幕一高，固定 5 条就会在下面留一大片空白，
 * 同一个界面在大显示器上「看着变稀了」。所以这里只是下限，
 * 真正显示几条由 render 里的 `limits` 按当前可用高度算出来。
 */
function visibleLimit(groupId: string): number {
  return groupId === 'media' ? 6 : 5;
}

/* --------------------------------------------------------------------------
 * 数据来源：真实产物（会话详情里的 artifacts，跑完一轮由 refreshAssets 对账补拉）。
 * 之前在开发模式下挂了一批示例产物，好让分组清单先有内容可看；
 * 现在接真实数据，示例整块删掉——右栏显示什么，完全由这个会话真的产出了什么决定。
 * ----------------------------------------------------------------------- */

/** 图片格用 inline 下载地址当缩略图：attachment 会让浏览器不渲染，inline 才当图片用。 */
function inlineSrc(url: string): string {
  if (!url) return '';
  return `${url}${url.includes('?') ? '&' : '?'}inline=1`;
}

export function RightPanel({
  artifacts,
  timeline,
  canAudit,
  onOpenAudit,
  onOpenAllArtifacts,
  onAddArtifact,
  onOpenSkill,
  previewWidth,
  onPreviewWidthChange,
  onPreviewOpenChange,
}: {
  artifacts: ArtifactItem[];
  /** 会话时间线：用来提取本会话实际调用过的技能 */
  timeline?: TimelineItem[];
  /** 有可审计的运行时才给入口（没有就灰掉，避免点了没反应）。 */
  canAudit: boolean;
  onOpenAudit: () => void;
  onOpenAllArtifacts: () => void;
  /** 把仓库里的旧产物放回对话框：翻到一份上周的稿子，接着说「照这个再改一版」 */
  onAddArtifact?: (artifact: ArtifactItem) => Promise<boolean>;
  /** 点击技能分组里的条目：跳到技能页并打开对应详情 */
  onOpenSkill?: (name: string) => void;
  /** 预览展开宽度（受控，由 WorkbenchPage 持有并持久化） */
  previewWidth?: PreviewPanelWidth;
  onPreviewWidthChange?: (width: PreviewPanelWidth) => void;
  /** 内嵌预览开关状态通知父级：父级据此把右栏从 288px 延展到预览宽度 */
  onPreviewOpenChange?: (open: boolean) => void;
}) {
  const items = artifacts;

  /* 哪几组点了「查看更多」。默认全收起：先看见四组的头，想细看的组自己展开；
     否则文档一多，第一屏全是文档，表格和图片要往下翻才看得见。 */
  const [expandedGroups, setExpandedGroups] = useState<Record<string, boolean>>({});

  /** 当前在右栏内嵌预览的那一份（图片/视频缩略图、文档行共用） */
  const [previewing, setPreviewing] = useState<ArtifactItem | null>(null);
  /**
   * 关闭预览时先让右栏宽度动画从预览档缩回 288，动画结束再卸载预览壳露出仓库列表。
   * 如果一点关闭就立刻卸载，右栏会在收缩过程中突然从预览变成列表再缩窄，观感上像闪了一下。
   */
  const [closingPreview, setClosingPreview] = useState(false);
  const previewShellRef = useRef<HTMLDivElement | null>(null);
  const closeTimerRef = useRef<number | null>(null);
  const closeCleanupRef = useRef<(() => void) | null>(null);
  const [innerWidth, setInnerWidth] = useState<PreviewPanelWidth>(560);
  const activeWidth = previewWidth ?? innerWidth;
  const changeWidth = (width: PreviewPanelWidth) => {
    if (onPreviewWidthChange) onPreviewWidthChange(width);
    else setInnerWidth(width);
  };
  const toast = useToast();

  const clearCloseWait = useCallback(() => {
    if (closeTimerRef.current !== null) {
      window.clearTimeout(closeTimerRef.current);
      closeTimerRef.current = null;
    }
    closeCleanupRef.current?.();
    closeCleanupRef.current = null;
  }, []);

  const finishClose = useCallback(() => {
    clearCloseWait();
    setPreviewing(null);
    setClosingPreview(false);
  }, [clearCloseWait]);

  const openPreview = useCallback(
    (artifact: ArtifactItem) => {
      clearCloseWait();
      setClosingPreview(false);
      setPreviewing(artifact);
      // 和本地状态放在同一个事件批次里通知父级：父级把右栏目标宽度改成预览档，
      // 右栏与主对话在下一次布局里同时开始伸缩。
      onPreviewOpenChange?.(true);
    },
    [clearCloseWait, onPreviewOpenChange],
  );

  const closePreview = useCallback(() => {
    if (!previewing || closingPreview) return;
    setClosingPreview(true);
    onPreviewOpenChange?.(false);
    clearCloseWait();

    const reducedMotion =
      typeof window !== 'undefined' &&
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reducedMotion) {
      finishClose();
      return;
    }

    // 与右栏宽度过渡的结束事件对齐：过渡一结束，同时解除冻结并切回仓库列表，
    // 避免预览先按 288 重排一瞬再闪成列表。
    const aside = previewShellRef.current?.closest('aside') as HTMLElement | null;
    if (aside) {
      const onTransitionEnd = (event: TransitionEvent) => {
        if (event.target !== aside || event.propertyName !== 'width') return;
        finishClose();
      };
      aside.addEventListener('transitionend', onTransitionEnd);
      closeCleanupRef.current = () => aside.removeEventListener('transitionend', onTransitionEnd);
    }
    closeTimerRef.current = window.setTimeout(finishClose, PREVIEW_SLIDE_SETTLE_MS);
  }, [previewing, closingPreview, onPreviewOpenChange, clearCloseWait, finishClose]);

  useEffect(
    () => () => {
      clearCloseWait();
      onPreviewOpenChange?.(false);
    },
    [clearCloseWait, onPreviewOpenChange],
  );

  useEffect(() => {
    if (!previewing) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return;
      event.stopPropagation();
      closePreview();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [previewing, closePreview]);

  /**
   * 缩略图上的下载：跟交付行同一个做法——取一份 blob 再存，存完给一句可见的反馈。
   * 直接 `<a download>` 在同一地址上点第二次会被浏览器缓存吃掉，用户遇到的是「点了没反应」。
   */
  const saveArtifact = async (artifact: ArtifactItem) => {
    try {
      await saveRemoteFile(
        artifactsApi.artifactDownloadUrl(artifact.artifact_id),
        artifact.filename,
      );
      toast.show(`已开始下载《${artifact.filename}》`, { tone: 'ok' });
    } catch (error) {
      toast.show(`下载失败：${errorMessage(error)}`, { tone: 'danger' });
    }
  };

  /* 分组只算一次：artifacts 变化时才重排，滚动与展开不触发。
     空组不占位——四段"暂无"叠起来比没有还乱，没有东西的组直接不出。 */
  const sections = useMemo(() => {
    const buckets = GROUPS.map((group) => ({
      ...group,
      items: items.filter((artifact) => group.types.includes(artifact.type)),
    })).filter((group) => group.items.length > 0);
    const rest = items.filter((artifact) => !GROUPED_TYPES.has(artifact.type));
    if (rest.length > 0) {
      buckets.push({ id: 'other', label: '其他', types: [], items: rest });
    }
    return buckets;
  }, [items]);

  const usedSkills = useMemo(() => collectUsedSkills(timeline), [timeline]);
  const skillLimit = 5;
  const skillsExpanded = expandedGroups.skill === true;
  const visibleSkills = skillsExpanded ? usedSkills : usedSkills.slice(0, skillLimit);
  const hiddenSkillCount = usedSkills.length - visibleSkills.length;

  /* 每组摊几条是固定值：文字组 5 条、缩略图 6 格，超出的走「查看更多」。
   *
   * 不再按窗口高度算条数、也不再拉伸行高——屏幕大小由工作台外层的
   * 1280×720 设计画布统一等比缩放（见 WorkbenchPage 的 useWorkbenchScale），
   * 画布内永远是同一套密度，所以这里不需要知道视口多高。 */
  const limits = useMemo(
    () => sections.map((section) => Math.min(visibleLimit(section.id), section.items.length)),
    [sections],
  );

  // 预览态：右栏原地换成内嵌预览（宽度由父级 aside 延展），关闭后回到仓库列表。
  if (previewing) {
    return (
      <div
        ref={previewShellRef}
        className="flex h-full min-w-0 flex-col bg-surface"
        data-closing={closingPreview ? 'true' : undefined}
      >
        <ArtifactInlinePreview
          artifact={previewing}
          width={activeWidth}
          onWidthChange={changeWidth}
          onClose={closePreview}
        />
      </div>
    );
  }

  const sectionCount = sections.length + (usedSkills.length > 0 ? 1 : 0);

  return (
    <div className="flex h-full min-w-0 flex-col bg-surface">
      <div className="flex h-12 shrink-0 items-center gap-2 border-b border-line px-4">
        <IconFile size={15} className="shrink-0 text-muted" />
        <span className="text-regular font-semibold text-ink">产物仓库</span>
        <Badge tone={items.length > 0 ? 'brand' : 'neutral'}>{items.length}</Badge>
        <span className="ml-auto flex items-center gap-1">
          <span className="text-caption text-faint">本次会话</span>
          <IconButton
            label="打开审计用量"
            className="h-6 w-6"
            disabled={!canAudit}
            onClick={onOpenAudit}
          >
            <IconShield size={13} />
          </IconButton>
        </span>
      </div>

      {/* 内容区按列排：各组默认按内容高度堆叠，某一组点开「查看更多」后继续撑高，
          整栏改为滚动。滚动条走 .scroll-quiet：不滚时看不见，指针进来才浮出来。 */}
      <div className="scroll-quiet flex min-h-0 flex-1 flex-col overflow-y-auto overscroll-contain pt-2 pb-1">
        {sectionCount === 0 ? (
          /* 空仓库的这句说明放在内容区正中：贴着顶栏写一行，看起来像报错，
             居中说一句「跑完一轮才有东西」更像引导。 */
          <div className="flex flex-1 items-center justify-center px-5">
            <p className="max-w-[17rem] text-center text-note leading-relaxed text-faint">
              这个会话还没有文件。跑完一轮，产出的文档、表格、图片和调用过的技能会分组收在这里。
            </p>
          </div>
        ) : null}

        {sections.map((section, index) => {
          const limit = limits[index] ?? visibleLimit(section.id);
          const expanded = expandedGroups[section.id] === true;
          const visible = expanded ? section.items : section.items.slice(0, limit);
          const hiddenCount = section.items.length - visible.length;
          return (
            <section
              key={section.id}
              /* 高度随内容走：默认五条就占五条的高度，不在组内拉空白。
                 条目多到超出五条时由「查看更多」往下接，整栏一起滚；
                 组内不再挂第二根滚动条。 */
              className="flex shrink-0 flex-col"
            >
              {/* 分组线：1px、左右各缩进 1rem。原来是贯穿到边的实线，
                  压在浅底上像一条硬折痕；现在缩进后只作分节记号，
                  两端不再顶到栏边，就不像拿尺子划了一刀。 */}
              {index > 0 ? (
                <div aria-hidden="true" className="mx-4 my-2 h-px shrink-0 bg-line/70" />
              ) : null}

              <div className="flex h-6 shrink-0 items-center px-4">
                <span className="text-[calc(11px*var(--font-scale))] tracking-wide text-faint">
                  {section.label}
                </span>
              </div>

              <div>
                {section.id === 'media' ? (
                  /* 图片与视频按缩略图铺：一行三条。
                     为什么是三条不是四条：一条里要塞得下「预览 / 下载」两个按钮和一行
                     文件名，四条的格子只剩 61px，三个图标挤在一起谁也点不准。
                     灰底而不是类型底色：几个彩色方块并排，看着像一排按钮。 */
                  <div className="grid grid-cols-3 gap-1.5 px-3 pb-1">
                    {visible.map((artifact) => {
                      const style = artifactTypeStyle(artifact.type);
                      const Icon = style.icon;
                      // 图片用原图；视频用后端抽的封面（后端起 ffmpeg 抽帧，磁盘缓存）。
                      // 视频格不再挂 <video>：一行三格，六格就是六个解码器，只为显示一帧。
                      const thumb =
                        artifact.type === 'image'
                          ? inlineSrc(artifact.download_url)
                          : artifact.type === 'video'
                            ? artifactsApi.artifactThumbnailUrl(artifact.artifact_id)
                            : '';
                      return (
                        <div
                          key={artifact.artifact_id}
                          className="group relative aspect-square overflow-hidden rounded-control border border-line bg-surface-sunken transition-colors hover:border-line-strong"
                        >
                          {/* 整格都是预览：缩略图最自然的点击就是「看大的」 */}
                          <button
                            type="button"
                            aria-label={`预览 ${artifact.filename}`}
                            onClick={() => openPreview(artifact)}
                            className="absolute inset-0 grid place-items-center focus-visible:ring-2 focus-visible:ring-brand-line focus-visible:outline-none focus-visible:ring-inset"
                          >
                            {/* 真图片就用真缩略图；加载失败退回类型图标，格子不会留白 */}
                            {thumb ? (
                              <img
                                src={thumb}
                                alt=""
                                loading="lazy"
                                className="h-full w-full object-cover"
                                onError={(event) => {
                                  event.currentTarget.style.display = 'none';
                                }}
                              />
                            ) : (
                              <Icon size={16} className="text-faint" />
                            )}
                          </button>

                          {/* 「视频」角标平时在左上，指针进来就退场——它要让位给操作条。
                              底必须是固定黑，不能跟主题走：深色主题里 `bg-ink` 反成浅色，
                              白字压在浅底上直接糊掉。字号给到 10px（原 8px 放在天空、
                              白墙这类浅画面上读不出来）。 */}
                          {artifact.type === 'video' ? (
                            <span className="pointer-events-none absolute top-1 left-1 rounded-[5px] bg-black/70 px-1.5 font-medium text-[calc(10px*var(--font-scale))] leading-[1.55] text-white transition-opacity group-hover:opacity-0 group-focus-within:opacity-0">
                              视频
                            </span>
                          ) : null}

                          {/* 指针压上来才出现的一层：压暗 → 圆角矩形操作条 → 圆角矩形文件名。
                              文件名不再用 Tooltip 的胶囊：胶囊是「一句话提示」的形状，
                              这里要的是贴着图的一条标签，用圆角矩形才不飘。 */}
                          <span
                            aria-hidden
                            className="pointer-events-none absolute inset-0 bg-ink/22 opacity-0 transition-opacity duration-150 group-hover:opacity-100 group-focus-within:opacity-100"
                          />

                          {/* 这一层只负责显隐，不接指针：它铺满整格，一旦能接点击，
                              用户在格子中央按下去就会落在两个图标之间的空隙上，什么也不会发生。
                              能点的只有里面那两枚按钮。
                              位置贴右：有了封面之后，格子中央是画面主体（人脸、字幕、标题），
                              操作条压在那儿会挡内容；靠右一条窄带是构图上的空区。 */}
                          <span className="pointer-events-none absolute inset-y-0 right-0 flex items-center pr-1 opacity-0 transition-opacity duration-150 group-hover:opacity-100 group-focus-within:opacity-100">
                            <span
                              role="toolbar"
                              aria-label={`${artifact.filename} 的操作`}
                              className="pointer-events-none flex items-center gap-0.5 rounded-[0.4rem] border border-line bg-surface/95 p-0.5 shadow-card"
                            >
                              <button
                                type="button"
                                aria-label="预览"
                                onClick={() => openPreview(artifact)}
                                className="pointer-events-none grid h-5 w-5 place-items-center rounded-[3px] text-muted transition-colors group-hover:pointer-events-auto group-focus-within:pointer-events-auto hover:bg-surface-hover hover:text-ink"
                              >
                                <IconEye size={11} />
                              </button>
                              <button
                                type="button"
                                aria-label="下载"
                                onClick={() => void saveArtifact(artifact)}
                                className="pointer-events-none grid h-5 w-5 place-items-center rounded-[3px] text-muted transition-colors group-hover:pointer-events-auto group-focus-within:pointer-events-auto hover:bg-surface-hover hover:text-ink"
                              >
                                <IconDownload size={11} />
                              </button>
                            </span>
                          </span>

                          {/* 文件名条同样用固定黑：跟角标一个道理，压在画面上不能吃主题色 */}
                          <span className="pointer-events-none absolute inset-x-1 bottom-1 truncate rounded-[4px] bg-black/62 px-1 py-px text-[calc(8px*var(--font-scale))] leading-[1.6] text-white opacity-0 transition-opacity duration-150 group-hover:opacity-100 group-focus-within:opacity-100">
                            {artifact.filename}
                          </span>
                        </div>
                      );
                    })}
                  </div>
                ) : (
                  <div>
                    {visible.map((artifact) => (
                      <ArtifactCard
                        key={artifact.artifact_id}
                        artifact={artifact}
                        dense
                        onAddToChat={onAddArtifact}
                        onPreview={openPreview}
                      />
                    ))}
                  </div>
                )}
              </div>

              {/* 只在真有余量时出这一行：一条不多不少时下面多一个「查看更多」
                  等于告诉用户「还有」，点开却是空的。 */}
              {hiddenCount > 0 || expanded ? (
                <button
                  type="button"
                  aria-expanded={expanded}
                  onClick={() =>
                    setExpandedGroups((value) => ({ ...value, [section.id]: !expanded }))
                  }
                  className="mb-0.5 inline-flex h-6 shrink-0 items-center gap-0.5 self-start pr-3 pl-10 text-[calc(10.5px*var(--font-scale))] text-faint transition-colors hover:text-ink"
                >
                  {expanded ? '收起' : '查看更多'}
                  <IconChevronRight
                    size={10}
                    className={expanded ? '-rotate-90 transition-transform' : 'transition-transform'}
                  />
                </button>
              ) : null}
            </section>
          );
        })}

        {usedSkills.length > 0 ? (
          <section className="flex shrink-0 flex-col">
            {sections.length > 0 ? (
              <div aria-hidden="true" className="mx-4 my-2 h-px shrink-0 bg-line/70" />
            ) : null}
            <div className="flex h-6 shrink-0 items-center px-4">
              <span className="text-[calc(11px*var(--font-scale))] tracking-wide text-faint">
                技能
              </span>
            </div>
            <div>
              {visibleSkills.map((skill) => (
                <button
                  key={skill.name}
                  type="button"
                  aria-label={`查看技能 ${skill.title}`}
                  onClick={() => onOpenSkill?.(skill.name)}
                  className="group flex h-7 w-full items-center gap-2 rounded-control px-3 text-left transition-colors hover:bg-surface-hover"
                >
                  <span className="grid h-5 w-5 shrink-0 place-items-center rounded-control text-muted">
                    <IconSparkle size={12} />
                  </span>
                  <span className="min-w-0 flex-1 truncate text-note font-medium text-ink">
                    {skill.title}
                  </span>
                  <IconChevronRight
                    size={10}
                    className="shrink-0 text-faint transition-transform group-hover:translate-x-0.5"
                  />
                </button>
              ))}
            </div>
            {hiddenSkillCount > 0 || skillsExpanded ? (
              <button
                type="button"
                aria-expanded={skillsExpanded}
                onClick={() =>
                  setExpandedGroups((value) => ({ ...value, skill: !skillsExpanded }))
                }
                className="mb-0.5 inline-flex h-6 shrink-0 items-center gap-0.5 self-start pr-3 pl-10 text-[calc(10.5px*var(--font-scale))] text-faint transition-colors hover:text-ink"
              >
                {skillsExpanded ? '收起' : '查看更多'}
                <IconChevronRight
                  size={10}
                  className={
                    skillsExpanded ? '-rotate-90 transition-transform' : 'transition-transform'
                  }
                />
              </button>
            ) : null}
          </section>
        ) : null}
      </div>

      {/* 「查看本会话全部产物」做成页脚，不跟内容一起滚：
          内容多时它不会跑出视野，内容少时也不会浮在半空中。 */}
      {items.length > 0 ? (
        <Tooltip
          label="打开产物与回收，并定位到本会话的产物"
          side="top"
          delayMs={200}
          className="block w-full shrink-0 border-t border-line"
        >
          <button
            type="button"
            onClick={onOpenAllArtifacts}
            className="flex h-9 w-full items-center gap-1 px-4 text-caption text-faint transition-colors hover:text-ink"
          >
            查看本会话全部产物
            <IconChevronRight size={11} />
          </button>
        </Tooltip>
      ) : null}

      {/* 桌面端入口贴在最底下：它是「换一种更顺手的方式用这个产品」，
          不是本轮任务的一部分，所以不跟产物抢上面的位置。 */}
      <DesktopAppCard />
    </div>
  );
}