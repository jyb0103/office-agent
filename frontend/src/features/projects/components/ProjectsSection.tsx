/**
 * 侧栏「项目」区：把用户自己的文档文件夹挂在这里，点一下就是本次任务的项目。
 *
 * 高度分配（第五十五轮 / R32）：项目区既不能把会话列表挤没，也不能被裁掉。
 * 默认固定收起：标题行永远在（添加按钮也就永远点得到），点击后内容区用
 * grid-rows 0fr/1fr 展开；列表自己 `max-h:[min(9.5rem,24vh)]` 内滚。
 * 不再按窗口高度自动展开/收起，避免 1366 / 1920 / 矮窗口的左侧结构漂移。
 */
import { useLayoutEffect, useRef, useState } from 'react';
import { timeAgo } from '../../../shared/lib/format';
import { FloatingMenu } from '../../../shared/ui/FloatingMenu';
import {
  IconChevronDown,
  IconChevronRight,
  IconDots,
  IconFolder,
  IconPlus,
  IconTrash,
  IconX,
} from '../../../shared/ui/Icons';
import { IconButton, SectionLabel, Skeleton, Tooltip } from '../../../shared/ui/primitives';
import { DirPickerModal } from '../../settings';
import type { ProjectSummary } from '../types';

function ProjectRowMenu({
  onOpenPage,
  onReveal,
  onRename,
  onRemove,
}: {
  onOpenPage: () => void;
  onReveal: () => void;
  onRename: () => void;
  onRemove: () => void;
}) {
  const [open, setOpen] = useState(false);
  const anchorRef = useRef<HTMLSpanElement>(null);

  const itemClass =
    'flex w-full items-center gap-2 px-2.5 py-1.5 text-left text-caption text-ink-soft transition-colors hover:bg-surface-hover';

  return (
    <>
      <span ref={anchorRef} className="inline-flex">
        <IconButton
          label="项目操作"
          tip={!open}
          className={`h-6 w-6 ${open ? 'bg-surface-sunken text-ink' : ''}`}
          onClick={() => setOpen((value) => !value)}
        >
          <IconDots size={13} />
        </IconButton>
      </span>
      <FloatingMenu
        open={open}
        onClose={() => setOpen(false)}
        anchorRef={anchorRef}
        width={152}
        label="项目操作"
      >
        {[
          { label: '打开项目', run: onOpenPage },
          { label: '在文件夹中显示', run: onReveal },
          { label: '重命名', run: onRename },
        ].map((item) => (
          <button
            key={item.label}
            type="button"
            role="menuitem"
            className={itemClass}
            onClick={() => {
              setOpen(false);
              item.run();
            }}
          >
            {item.label}
          </button>
        ))}
        <div className="my-1 border-t border-line" />
        <button
          type="button"
          role="menuitem"
          className={`${itemClass} text-danger hover:bg-danger-soft`}
          onClick={() => {
            setOpen(false);
            onRemove();
          }}
        >
          <IconTrash size={12} />
          移除（不删文件）
        </button>
      </FloatingMenu>
    </>
  );
}

/** 手动折叠偏好：'1' 展开 / '0' 收起 / 缺省固定收起。
 * 不再按窗口高度自动展开/收起：否则同一台机器换窗口大小，左侧结构就变了。 */
const PROJECTS_PREF_KEY = 'oa:rail-projects-open';

function readProjectsPref(): boolean | null {
  try {
    const raw = window.localStorage.getItem(PROJECTS_PREF_KEY);
    return raw === null ? null : raw === '1';
  } catch {
    // 隐私模式 / 禁用存储：读不到就当「没表过态」，交给窗口高度决定
    return null;
  }
}

function writeProjectsPref(open: boolean) {
  try {
    window.localStorage.setItem(PROJECTS_PREF_KEY, open ? '1' : '0');
  } catch {
    // 写不进去只影响下次的默认值，本次交互照常
  }
}

/** 左栏项目浮层最多完整露出三行；第 4 个开始只在浮层内部滚动。 */
const PROJECT_VISIBLE_ROWS = 3;

export interface ProjectsSectionProps {
  projects: ProjectSummary[];
  status: 'idle' | 'loading' | 'ready' | 'error';
  error: string | null;
  activeId: string | null;
  onSelect: (project: ProjectSummary | null) => void;
  onOpenPage: (project: ProjectSummary) => void;
  onAdd: (path: string) => Promise<ProjectSummary | null>;
  onRemove: (projectId: string) => Promise<boolean>;
  onRename: (projectId: string, name: string) => Promise<boolean>;
  onReveal: (projectId: string) => Promise<{ opened: boolean; error: string | null }>;
  onNotice: (tone: 'info' | 'error', message: string) => void;
}

export function ProjectsSection({
  projects,
  status,
  activeId,
  onSelect,
  onOpenPage,
  onAdd,
  onRemove,
  onRename,
  onReveal,
  onNotice,
}: ProjectsSectionProps) {
  const [picking, setPicking] = useState(false);
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [draft, setDraft] = useState('');
  const [confirmRemoveId, setConfirmRemoveId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  /** 列表滚动区的精确高度：按前三行实测，而不是写死一档 rem 猜行高。 */
  const listRef = useRef<HTMLUListElement>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const [listMaxHeight, setListMaxHeight] = useState<number | null>(null);
  /** 浮层底部要不要压一层渐隐：还有没露出来的项目时，给一个「下面还有」的暗示。 */
  const [moreBelow, setMoreBelow] = useState(false);

  /*
   * 折叠状态：`openPref === null` 表示「没表过态」，默认收起，把高度留给
   * 会话列表；一旦用户点过，就永远听用户的。
   * 不用 window.innerHeight 自动切换，保证 1366/1920/矮窗口结构一致。
   */
  const [openPref, setOpenPref] = useState<boolean | null>(() => readProjectsPref());
  const open = openPref ?? false;

  const toggleOpen = () => {
    const next = !open;
    setOpenPref(next);
    writeProjectsPref(next);
  };

  /**
   * 项目行的高度不是固定值：名称一行、元信息一行，文件夹路径长一点还会换行。
   * 与其写死“三行约多少 rem”把第四行切一半，不如量前三行的真实 offsetHeight，
   * 再把滚动区卡在这个高度；超过三个时内部滚动，收起时仍是原来的固定标题行。
   *
   * 只露出前三行：第 4 个起在浮层内部滚。多量 1px 余量，避免缩放/小数行高
   * 让第 3 行底部被切出一条、无端冒出一根滚动条。
   */
  useLayoutEffect(() => {
    const list = listRef.current;
    if (!list || projects.length <= PROJECT_VISIBLE_ROWS) {
      setListMaxHeight(null);
      setMoreBelow(false);
      return;
    }
    const measure = () => {
      const items = Array.from(list.querySelectorAll<HTMLLIElement>(':scope > li'));
      if (items.length <= PROJECT_VISIBLE_ROWS) {
        setListMaxHeight(null);
        setMoreBelow(false);
        return;
      }
      const firstThree = items
        .slice(0, PROJECT_VISIBLE_ROWS)
        .reduce((sum, item) => sum + item.offsetHeight, 0);
      // space-y-0.5 是 2px 行距、pb-3 是列表底部 12px（专门留给渐隐提示，不压正文），
      // 再留 1px 防小数裁切。
      setListMaxHeight(Math.ceil(firstThree + 2 * 2 + 12 + 1));
      syncMoreBelow();
    };
    const syncMoreBelow = () => {
      const node = scrollRef.current;
      if (!node) return;
      setMoreBelow(node.scrollHeight - node.scrollTop - node.clientHeight > 3);
    };
    measure();
    const watcher = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(measure);
    watcher?.observe(list);
    return () => watcher?.disconnect();
  }, [projects.length, open]);

  const submitAdd = async (path: string) => {
    setBusy(true);
    try {
      const created = await onAdd(path);
      setPicking(false);
      if (created) {
        onSelect(created);
        onNotice('info', `已添加项目「${created.name}」，本次任务会带上其中的文档`);
      }
    } catch {
      // 具体原因由 useProjects 写进 error，这里不弹第二个提示
      setPicking(false);
    } finally {
      setBusy(false);
    }
  };

  return (
    <section
      className="mt-[2px] shrink-0 border-t border-line pt-[2px]"
      aria-label="项目"
      data-open={open ? 'true' : 'false'}
    >
      {/* 标题行常驻：折叠时「添加项目」也还点得到，功能不随折叠丢失 */}
      <div className="flex h-[30px] items-center justify-between gap-1 px-3">
        <button
          type="button"
          onClick={toggleOpen}
          aria-expanded={open}
          aria-controls="rail-projects-body"
          title={open ? '收起项目，把高度让给会话列表' : '展开项目'}
          className="-ml-1 flex min-w-0 items-center gap-1 rounded-chip px-1 py-0.5 transition-colors hover:bg-surface-hover"
        >
          <SectionLabel>
            项目
            {projects.length > 0 ? (
              <span className="ml-1 font-normal text-faint">{projects.length}</span>
            ) : null}
          </SectionLabel>
          <IconChevronDown
            size={12}
            className={`shrink-0 text-faint transition-transform duration-[var(--dur-feedback)] ease-[var(--ease-out)] ${
              open ? '' : '-rotate-90'
            }`}
          />
        </button>
        <Tooltip label="添加本地文档文件夹" side="top">
          <IconButton label="添加项目" className="h-6 w-6" onClick={() => setPicking(true)}>
            <IconPlus size={13} />
          </IconButton>
        </Tooltip>
      </div>

      {/*
       * 折叠用 grid-rows 0fr→1fr：不需要预先知道内容高度，过渡也不会跳。
       * 收起时补 aria-hidden + inert，键盘 Tab 不会跑进看不见的项目行里。
       */}
      <div
        id="rail-projects-body"
        aria-hidden={open ? undefined : true}
        inert={!open}
        className={`grid transition-[grid-template-rows] duration-[var(--dur-enter)] ease-[var(--ease-out)] ${
          open ? 'grid-rows-[1fr]' : 'grid-rows-[0fr]'
        }`}
      >
        <div className="relative min-h-0 overflow-hidden">
          {/* 列表最多完整露出三行；第 4 个开始在浮层内部滚动，不把会话区继续往下推 */}
          <div
            ref={scrollRef}
            onScroll={() => {
              const node = scrollRef.current;
              if (!node) return;
              setMoreBelow(node.scrollHeight - node.scrollTop - node.clientHeight > 3);
            }}
            className={`rail-project-scroll mt-1 px-2 ${
              projects.length > PROJECT_VISIBLE_ROWS
                ? 'overflow-y-auto overscroll-contain'
                : 'overflow-hidden'
            }`}
            style={listMaxHeight ? { maxHeight: `${listMaxHeight}px` } : undefined}
          >
            {status === 'loading' && projects.length === 0 ? (
              <div className="space-y-1.5 px-1 py-1">
                {[0, 1].map((index) => (
                  <Skeleton key={index} className="h-3 w-3/4" />
                ))}
              </div>
            ) : status === 'error' ? (
              <p className="rounded-control border border-warn-line bg-warn-soft px-2 py-1.5 text-caption text-warn">
                项目文件夹还没有同步好，稍后刷新即可继续
              </p>
            ) : projects.length === 0 ? (
              <button
                type="button"
                onClick={() => setPicking(true)}
                className="flex w-full items-center gap-2 rounded-control border border-dashed border-line px-2 py-1.5 text-left text-caption text-muted transition-colors hover:border-brand-line hover:text-ink"
              >
                <IconFolder size={13} className="shrink-0" />
                <span className="min-w-0 flex-1">添加文档文件夹</span>
                <IconPlus size={12} className="shrink-0" />
              </button>
            ) : (
              <ul ref={listRef} className="space-y-0.5 pb-3">
                {projects.map((project) => {
                  const active = project.id === activeId;
                  const renaming = renamingId === project.id;
                  const confirming = confirmRemoveId === project.id;
                  return (
                    <li key={project.id} className="group relative">
                      {renaming ? (
                        <div className="flex items-center gap-1 rounded-control border border-brand-line bg-surface px-1.5 py-1">
                          <input
                            value={draft}
                            onChange={(event) => setDraft(event.target.value)}
                            onKeyDown={(event) => {
                              if (event.key === 'Enter') {
                                void onRename(project.id, draft).then((ok) => {
                                  if (ok) setRenamingId(null);
                                });
                              }
                              if (event.key === 'Escape') setRenamingId(null);
                            }}
                            aria-label="项目名称"
                            className="h-6 min-w-0 flex-1 rounded-control border border-line px-1.5 text-caption text-ink focus:border-brand focus:outline-none"
                          />
                          <IconButton
                            label="取消重命名"
                            className="h-6 w-6"
                            onClick={() => setRenamingId(null)}
                          >
                            <IconX size={12} />
                          </IconButton>
                        </div>
                      ) : (
                        <button
                          type="button"
                          onClick={() => onSelect(active ? null : project)}
                          className={`hover-lift-row flex w-full items-center gap-1.5 rounded-control px-2 py-1 pr-7 text-left transition-colors ${
                            active
                              ? 'bg-brand-soft text-brand-strong'
                              : 'text-ink-soft hover:bg-surface-hover'
                          }`}
                          title={project.missing ? '文件夹已不存在，点右侧菜单移除' : project.path}
                        >
                          <IconFolder
                            size={13}
                            className={`shrink-0 ${active ? 'text-brand' : 'text-muted'}`}
                          />
                          <span className="min-w-0 flex-1">
                            <span className="block truncate text-mini font-medium">
                              {project.name}
                            </span>
                            <span className="mt-0.5 flex items-center gap-1 text-caption text-faint">
                              {project.missing ? (
                                <span className="text-danger">文件夹不在了</span>
                              ) : (
                                <>
                                  <span>{project.file_count} 个文档</span>
                                  {project.modified_at ? (
                                    <>
                                      <span>·</span>
                                      <span>{timeAgo(project.modified_at)}</span>
                                    </>
                                  ) : null}
                                </>
                              )}
                            </span>
                          </span>
                          <IconChevronRight size={11} className="shrink-0 text-faint" />
                        </button>
                      )}

                      {renaming ? null : (
                        <div className="absolute top-1/2 right-0.5 -translate-y-1/2">
                          {confirming ? (
                            <div className="flex items-center gap-0.5 rounded-chip bg-surface/95 px-1 py-0.5 shadow-card">
                              {/* 不再写「移除？」：红色提示字把这一行撑宽，还和下面的项目名挤在一起；
                                  两个图标的安全含义交给 tooltip（确认移除项目 / 取消移除）。 */}
                              <IconButton
                                label="确认移除项目"
                                tone="danger"
                                className="h-6 w-6"
                                onClick={() => {
                                  void onRemove(project.id).then((ok) => {
                                    if (ok && project.id === activeId) onSelect(null);
                                    setConfirmRemoveId(null);
                                  });
                                }}
                              >
                                <IconTrash size={12} />
                              </IconButton>
                              <IconButton
                                label="取消移除"
                                className="h-6 w-6"
                                onClick={() => setConfirmRemoveId(null)}
                              >
                                <IconX size={12} />
                              </IconButton>
                            </div>
                          ) : (
                            <div className="opacity-0 transition-opacity group-hover:opacity-100 focus-within:opacity-100 max-sm:opacity-100">
                              <ProjectRowMenu
                                onOpenPage={() => onOpenPage(project)}
                                onReveal={() => {
                                  void onReveal(project.id).then((result) => {
                                    if (!result.opened) {
                                      onNotice('error', result.error ?? '打不开这个文件夹');
                                    }
                                  });
                                }}
                                onRename={() => {
                                  setRenamingId(project.id);
                                  setDraft(project.name);
                                }}
                                onRemove={() => setConfirmRemoveId(project.id)}
                              />
                            </div>
                          )}
                        </div>
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
          {/* 还有项目藏在下面：压一层极浅的渐隐，告诉用户还能往下滚 */}
          {moreBelow ? (
            <span
              aria-hidden
              className="pointer-events-none absolute inset-x-2 bottom-0 h-3 rounded-b-control bg-gradient-to-t from-surface to-transparent"
            />
          ) : null}
        </div>
      </div>

      {picking ? (
        <DirPickerModal
          title="添加文档文件夹"
          initialPath=""
          confirmLabel={busy ? '正在添加…' : '添加这个文件夹'}
          note="这里只把你自己的文档文件夹登记成项目，不会移动或修改里面的文件。"
          onClose={() => setPicking(false)}
          onPick={(path) => void submitAdd(path)}
        />
      ) : null}
    </section>
  );
}
