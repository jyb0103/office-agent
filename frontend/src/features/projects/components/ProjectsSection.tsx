/**
 * 左栏「项目」区：把用户自己的文档文件夹挂在这里，点一下就是本次任务的项目。
 *
 * 布局取舍（用户反馈：最近会话把整栏占满了）：
 * 项目区固定高度、最多滚动展示，最近会话区自己滚动，技能区常驻一行 —— 三段各占一块，
 * 谁也不会把别人挤没。
 */
import { useEffect, useRef, useState } from 'react';
import { timeAgo } from '../../../shared/lib/format';
import {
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
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: MouseEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', onPointerDown, true);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onPointerDown, true);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [open]);

  const itemClass =
    'flex w-full items-center gap-2 px-2.5 py-1.5 text-left text-caption text-ink-soft transition-colors hover:bg-surface-hover';

  return (
    <div ref={rootRef} className="relative">
      <IconButton
        label="项目操作"
        className={`h-6 w-6 ${open ? 'bg-surface-sunken text-ink' : ''}`}
        onClick={() => setOpen((value) => !value)}
      >
        <IconDots size={13} />
      </IconButton>
      {open ? (
        <div
          role="menu"
          className="absolute top-7 right-0 z-20 w-[9.5rem] overflow-hidden rounded-control border border-line bg-surface py-1 shadow-pop"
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
        </div>
      ) : null}
    </div>
  );
}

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
  error,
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
    <section className="mt-3 shrink-0 border-t border-line pt-2" aria-label="项目">
      <div className="flex items-center justify-between px-3">
        <SectionLabel>
          项目
          {projects.length > 0 ? (
            <span className="ml-1 font-normal text-faint">{projects.length}</span>
          ) : null}
        </SectionLabel>
        <Tooltip label="添加本地文档文件夹" side="top">
          <IconButton label="添加项目" className="h-6 w-6" onClick={() => setPicking(true)}>
            <IconPlus size={13} />
          </IconButton>
        </Tooltip>
      </div>

      <div className="mt-1 max-h-[9.5rem] overflow-y-auto px-2">
        {status === 'loading' && projects.length === 0 ? (
          <div className="space-y-1.5 px-1 py-1">
            {[0, 1].map((index) => (
              <Skeleton key={index} className="h-3 w-3/4" />
            ))}
          </div>
        ) : status === 'error' ? (
          <p className="rounded-control border border-warn-line bg-warn-soft px-2 py-1.5 text-caption text-warn">
            {error ?? '项目加载失败'}
          </p>
        ) : projects.length === 0 ? (
          <button
            type="button"
            onClick={() => setPicking(true)}
            className="flex w-full items-center gap-2 rounded-control border border-dashed border-line px-2 py-2 text-left text-caption text-muted transition-colors hover:border-brand-line hover:text-ink"
          >
            <IconFolder size={13} className="shrink-0" />
            <span className="min-w-0 flex-1">添加文档文件夹</span>
            <IconPlus size={12} className="shrink-0" />
          </button>
        ) : (
          <ul className="space-y-0.5 pb-1">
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
                        className="h-6 min-w-0 flex-1 rounded-[4px] border border-line px-1.5 text-caption text-ink focus:border-brand focus:outline-none"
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
                      className={`flex w-full items-center gap-1.5 rounded-control px-2 py-1.5 pr-7 text-left transition-colors ${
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
                        <span className="block truncate text-mini font-medium">{project.name}</span>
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
                    <div className="absolute top-1 right-0.5">
                      {confirming ? (
                        <div className="flex items-center gap-0.5 rounded-chip bg-surface/95 px-1 py-0.5 shadow-card">
                          <span className="px-0.5 text-caption text-danger">移除？</span>
                          <IconButton
                            label="确认移除项目"
                            className="h-6 w-6 text-danger"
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
                        <div className="opacity-0 transition-opacity group-hover:opacity-100 focus-within:opacity-100">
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
