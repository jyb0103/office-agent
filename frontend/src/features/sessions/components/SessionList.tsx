import { useEffect, useMemo, useRef, useState } from 'react';
import { NavLink } from 'react-router-dom';
import { FEATURE_FLAGS, NAV_ITEMS } from '../../../shared/config/feature-flags';
import { TASK_TEMPLATES } from '../../../shared/config/templates';
import { timeAgo } from '../../../shared/lib/format';
import {
  hideTemplates,
  loadHiddenTemplates,
  restoreTemplates,
} from '../../../shared/lib/template-prefs';
import {
  addUserTemplate,
  loadUserTemplates,
  MAX_LABEL_LENGTH,
  MAX_PROMPT_LENGTH,
  removeUserTemplate,
} from '../../../shared/lib/user-templates';
import { FloatingMenu } from '../../../shared/ui/FloatingMenu';
import {
  IconBook,
  IconCheck,
  IconChevronLeft,
  IconChevronRight,
  IconDoc,
  IconDots,
  IconFile,
  IconList,
  IconPencil,
  IconPin,
  IconPlus,
  IconRefresh,
  IconRotate,
  IconSearch,
  IconSettings,
  IconSparkle,
  IconText,
  IconTrash,
  IconWand,
  IconX,
} from '../../../shared/ui/Icons';
import {
  Badge,
  Button,
  CardError,
  IconButton,
  SectionLabel,
  Skeleton,
  Tooltip,
} from '../../../shared/ui/primitives';
import { useToast } from '../../../shared/ui/toast-context';
import { ExportMenu } from './ExportMenu';
import type { TaskTemplate } from '../../../shared/config/templates';
import type { UserTemplate } from '../../../shared/lib/user-templates';
import type { ThreadSummary } from '../../../shared/types/api';
import type { ReactNode } from 'react';

const TEMPLATE_ICON = {
  doc: IconDoc,
  meeting: IconList,
  summary: IconText,
  user: IconWand,
} as const;

const NAV_ICON = {
  settings: IconSettings,
  knowledge: IconBook,
  skills: IconSparkle,
  artifacts: IconFile,
  audit: IconList,
} as const;

export interface SessionListProps {
  sessions: ThreadSummary[];
  sessionsStatus: 'idle' | 'loading' | 'ready' | 'error';
  sessionsError: string | null;
  activeThreadId: string | null;
  total: number;
  page: number;
  pageSize: number;
  onNew: () => void;
  onSelect: (threadId: string) => void;
  onRetry: () => void;
  /** 点模板：把模板的提示词填进输入框（不直接发送，用户还得补素材/改措辞）。 */
  onTemplate: (template: TaskTemplate) => void;
  onRename: (threadId: string, title: string) => void;
  onTogglePin: (threadId: string, pinned: boolean) => void;
  onDelete: (threadId: string) => void;
  onPage: (page: number) => void;
  /** 批量清理：一次删一串，返回是否成功（成功后组件退出选择模式）。 */
  onBulkDelete: (threadIds: string[]) => Promise<boolean>;
  /** 「选中全部 N 个」用：跨页把整个会话列表的 ID 取回来（分页只给了当前页）。 */
  onLoadAllIds: () => Promise<string[]>;
  /** 项目区插槽：放在「新建会话」与「最近会话」之间，由工作台注入。 */
  projectsSlot?: ReactNode;
  /** 技能摘要插槽：放在会话列表与底部导航之间。 */
}

/** 会话条目操作菜单（⋮）：置顶 / 重命名 / 复制标题 / 删除，portal 浮层，点面板外自动收起。 */
function SessionRowMenu({
  title,
  pinned,
  onTogglePin,
  onRename,
  onDelete,
}: {
  title: string;
  pinned: boolean;
  onTogglePin: () => void;
  onRename: () => void;
  onDelete: () => void;
}) {
  const [open, setOpen] = useState(false);
  const anchorRef = useRef<HTMLSpanElement>(null);
  const toast = useToast();

  // 复制以前是静默的：点了根本不知道成没成（浏览器还可能直接拒掉剪贴板权限）
  const copyTitle = async () => {
    try {
      await navigator.clipboard.writeText(title);
      toast.show('已复制会话标题', { tone: 'ok' });
    } catch {
      toast.show('复制失败：浏览器拒绝了剪贴板权限', { tone: 'warn' });
    }
  };

  const itemClass =
    'flex w-full items-center gap-2 px-2.5 py-1.5 text-left text-caption text-ink-soft transition-colors hover:bg-surface-hover';
  const shortcutClass = 'ml-auto shrink-0 font-mono text-[10px] text-faint';

  return (
    <>
      <span ref={anchorRef} className="inline-flex">
        <IconButton
          label="更多操作"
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
        width={168}
        label="会话操作"
      >
        <button
          type="button"
          role="menuitem"
          className={itemClass}
          onClick={() => {
            setOpen(false);
            onTogglePin();
          }}
        >
          <IconPin size={12} className={pinned ? 'text-warn' : 'text-muted'} />
          {pinned ? '取消置顶' : '置顶'}
          <span className={shortcutClass}>Ctrl+Shift+P</span>
        </button>
        <button
          type="button"
          role="menuitem"
          className={itemClass}
          onClick={() => {
            setOpen(false);
            onRename();
          }}
        >
          <IconPencil size={12} className="text-muted" />
          重命名
          <span className={shortcutClass}>Ctrl+Shift+R</span>
        </button>
        <button
          type="button"
          role="menuitem"
          className={itemClass}
          onClick={() => {
            setOpen(false);
            void copyTitle();
          }}
        >
          <IconFile size={12} className="text-muted" />
          复制标题
        </button>
        <div className="my-1 border-t border-line" />
        <button
          type="button"
          role="menuitem"
          className={`${itemClass} text-danger hover:bg-danger-soft`}
          onClick={() => {
            setOpen(false);
            onDelete();
          }}
        >
          <IconTrash size={12} />
          删除
        </button>
      </FloatingMenu>
    </>
  );
}

/** 用户自定义模板：行内添加表单（名称 + 提示词），存本地，不进后端。 */
function AddTemplateForm({
  onCancel,
  onSave,
}: {
  onCancel: () => void;
  onSave: (label: string, prompt: string) => void;
}) {
  const [label, setLabel] = useState('');
  const [prompt, setPrompt] = useState('');
  const valid = label.trim().length > 0 && prompt.trim().length > 0;

  return (
    <div className="space-y-1.5 rounded-control border border-brand-line bg-surface p-2">
      <input
        value={label}
        onChange={(event) => setLabel(event.target.value)}
        placeholder={`模板名称（${MAX_LABEL_LENGTH} 字内）`}
        maxLength={MAX_LABEL_LENGTH}
        aria-label="模板名称"
        className="h-7 w-full rounded-control border border-line bg-surface-soft px-2 text-caption text-ink placeholder:text-faint focus:border-brand focus:outline-none"
      />
      <textarea
        value={prompt}
        onChange={(event) => setPrompt(event.target.value)}
        placeholder="提示词，如：把这份材料整理成…"
        rows={2}
        maxLength={MAX_PROMPT_LENGTH}
        aria-label="模板提示词"
        className="w-full resize-none rounded-control border border-line bg-surface-soft px-2 py-1 text-caption text-ink placeholder:text-faint focus:border-brand focus:outline-none"
      />
      <div className="flex items-center justify-end gap-1">
        <Button variant="ghost" size="sm" onClick={onCancel}>
          取消
        </Button>
        <Button variant="primary" size="sm" disabled={!valid} onClick={() => onSave(label, prompt)}>
          保存
        </Button>
      </div>
    </div>
  );
}

export function SessionList({
  sessions,
  sessionsStatus,
  sessionsError,
  activeThreadId,
  total,
  page,
  pageSize,
  onNew,
  onSelect,
  onRetry,
  onTemplate,
  onRename,
  onTogglePin,
  onDelete,
  onPage,
  onBulkDelete,
  onLoadAllIds,
  projectsSlot,
}: SessionListProps) {
  const toast = useToast();
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameDraft, setRenameDraft] = useState('');
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [moreOpen, setMoreOpen] = useState(false);
  /** 批量清理模式：勾选 + 一次删一串。选中集合跨页保留（翻页不丢），这才叫「整个清理」。 */
  const [selecting, setSelecting] = useState(false);
  const [selected, setSelected] = useState<ReadonlySet<string>>(() => new Set());
  const [confirmBulk, setConfirmBulk] = useState(false);
  const [bulkBusy, setBulkBusy] = useState(false);
  /** 会话搜索：只过滤标题，条数一多（26+）靠翻页找太慢 */
  const [query, setQuery] = useState('');
  const [userTemplates, setUserTemplates] = useState<UserTemplate[]>(() => loadUserTemplates());
  /** 内置模板的隐藏名单：删掉只是加进名单，不动物理文件 */
  const [hiddenTemplates, setHiddenTemplates] = useState<string[]>(() => loadHiddenTemplates());
  /** 哪条模板正在二次确认删除（单条删除用） */
  const [confirmTemplateId, setConfirmTemplateId] = useState<string | null>(null);
  /** 模板多选：与最近会话的批量清理同一套语言，一次删一批 */
  const [templateSelecting, setTemplateSelecting] = useState(false);
  const [selectedTemplates, setSelectedTemplates] = useState<ReadonlySet<string>>(() => new Set());
  const [confirmTemplateBulk, setConfirmTemplateBulk] = useState(false);
  const [addingTemplate, setAddingTemplate] = useState(false);
  const moreRef = useRef<HTMLDivElement>(null);

  const keyword = query.trim().toLowerCase();
  const visibleSessions = useMemo(
    () =>
      keyword
        ? sessions.filter((session) =>
            (session.title || '未命名会话').toLowerCase().includes(keyword),
          )
        : sessions,
    [sessions, keyword],
  );

  useEffect(() => {
    if (!moreOpen) return;
    const onPointerDown = (event: MouseEvent) => {
      if (!moreRef.current?.contains(event.target as Node)) setMoreOpen(false);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setMoreOpen(false);
    };
    document.addEventListener('mousedown', onPointerDown, true);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onPointerDown, true);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [moreOpen]);

  const pageCount = Math.max(1, Math.ceil(total / Math.max(1, pageSize)));
  const activeSession = sessions.find((session) => session.thread_id === activeThreadId);
  const allPageSelected =
    sessions.length > 0 && sessions.every((item) => selected.has(item.thread_id));

  const startSelecting = () => {
    setMoreOpen(false);
    setConfirmDeleteId(null);
    setRenamingId(null);
    setSelected(new Set());
    setConfirmBulk(false);
    setSelecting(true);
  };

  const exitSelecting = () => {
    setSelecting(false);
    setSelected(new Set());
    setConfirmBulk(false);
  };

  const toggleSelected = (threadId: string) => {
    setConfirmBulk(false);
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(threadId)) next.delete(threadId);
      else next.add(threadId);
      return next;
    });
  };

  /** 全选/取消本页：跨页选中是刻意的，翻页再点一次就是「整页 4 页都选上」。 */
  const togglePageSelection = () => {
    setConfirmBulk(false);
    setSelected((prev) => {
      const next = new Set(prev);
      for (const item of sessions) {
        if (allPageSelected) next.delete(item.thread_id);
        else next.add(item.thread_id);
      }
      return next;
    });
  };

  /** 选中全部（跨页）：分页只给了当前页，这里让上层把整份列表的 ID 捞回来。 */
  const selectEverywhere = async () => {
    setConfirmBulk(false);
    const ids = await onLoadAllIds();
    setSelected(new Set(ids));
  };

  /**
   * 批量删除：第一次点只把按钮变成「确认删除 N 个」，第二次才真删。
   * 批量是不可撤销的（软删虽然能捞回，但界面没有回收站），所以必须留一步。
   */
  const runBulkDelete = async () => {
    if (selected.size === 0 || bulkBusy) return;
    if (!confirmBulk) {
      setConfirmBulk(true);
      return;
    }
    setBulkBusy(true);
    const ok = await onBulkDelete([...selected]);
    setBulkBusy(false);
    setConfirmBulk(false);
    if (ok) {
      setSelecting(false);
      setSelected(new Set());
    }
  };

  // 选择模式下 Esc 退出（此时 Ctrl+D 不再删当前会话，否则「删的」和「选的」对不上）
  useEffect(() => {
    if (!selecting) return;
    const onKeyDown = (event: globalThis.KeyboardEvent) => {
      if (event.key !== 'Escape') return;
      setSelecting(false);
      setSelected(new Set());
      setConfirmBulk(false);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [selecting]);

  /**
   * 会话快捷键（只有置顶/重命名在菜单里标了，删除不标——见下）：
   * Ctrl+Shift+P 置顶 / Ctrl+Shift+R 重命名 / Ctrl+D 直接删除。
   * 焦点在输入框里时一律不拦，否则会抢掉用户打字时的按键。
   *
   * Ctrl+D 不再弹「删除？✓✕」：用户按快捷键就是为了「快」，中间再插一道确认等于按了没用；
   * 鼠标走菜单点「删除」才需要确认（那条路径容易误点）。
   * 删除项不在菜单里标 Ctrl+D：这个键位用户不会主动去按，标出来只是一行噪声（用户反馈）。
   */
  useEffect(() => {
    if (!activeSession || selecting) return;
    const onKeyDown = (event: globalThis.KeyboardEvent) => {
      if (!event.ctrlKey || event.altKey) return;
      const target = event.target as HTMLElement | null;
      const tag = target?.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || target?.isContentEditable) return;

      const key = event.key.toLowerCase();
      if (event.shiftKey && key === 'p') {
        event.preventDefault();
        onTogglePin(activeSession.thread_id, !activeSession.pinned);
        return;
      }
      if (event.shiftKey && key === 'r') {
        event.preventDefault();
        setRenamingId(activeSession.thread_id);
        setRenameDraft(activeSession.title);
        return;
      }
      if (!event.shiftKey && key === 'd') {
        event.preventDefault();
        setConfirmDeleteId(null);
        onDelete(activeSession.thread_id);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [activeSession, onTogglePin, onDelete, selecting]);

  const navItems = NAV_ITEMS.filter((item) => FEATURE_FLAGS[item.key]);
  // 底部工具条按参考软件排成一行：产物 / 用量 / 设置 + 「更多」收剩下的入口。
  // 主题不在这一行：它是「切外观」不是「去哪」，跟这几个入口并排会被当成页面入口，
  // 已挪回对话区标题行右侧，和右栏开关做成一排图标。
  const dockKeys = ['artifacts', 'audit', 'settings'] as const;
  const dockItems = dockKeys
    .map((key) => navItems.find((item) => item.key === key))
    .filter((item): item is (typeof navItems)[number] => Boolean(item));
  const moreItems = navItems.filter((item) => !(dockKeys as readonly string[]).includes(item.key));

  const submitRename = (threadId: string) => {
    const title = renameDraft.trim();
    if (title) onRename(threadId, title);
    setRenamingId(null);
  };

  const visibleTemplates = useMemo(
    () => TASK_TEMPLATES.filter((template) => !hiddenTemplates.includes(template.id)),
    [hiddenTemplates],
  );

  const exitTemplateSelecting = () => {
    setTemplateSelecting(false);
    setSelectedTemplates(new Set());
    setConfirmTemplateBulk(false);
  };

  const startTemplateSelecting = () => {
    setConfirmTemplateId(null);
    setConfirmTemplateBulk(false);
    setSelectedTemplates(new Set());
    setTemplateSelecting(true);
  };

  const toggleTemplate = (id: string) => {
    setConfirmTemplateBulk(false);
    setSelectedTemplates((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const selectAllTemplates = () => {
    setConfirmTemplateBulk(false);
    const all = [...visibleTemplates.map((t) => t.id), ...userTemplates.map((t) => t.id)];
    setSelectedTemplates((current) => (current.size === all.length ? new Set() : new Set(all)));
  };

  /** 批量删除：内置进隐藏名单、个人直接移出存储，一次处理完再退出多选。 */
  const deleteSelectedTemplates = () => {
    const ids = [...selectedTemplates];
    const builtinIds = visibleTemplates.filter((t) => ids.includes(t.id)).map((t) => t.id);
    const userIds = userTemplates.filter((t) => ids.includes(t.id)).map((t) => t.id);

    if (builtinIds.length > 0) setHiddenTemplates(hideTemplates(builtinIds));
    if (userIds.length > 0) {
      let next = userTemplates;
      for (const id of userIds) next = removeUserTemplate(id);
      setUserTemplates(next);
    }
    exitTemplateSelecting();
    toast.show(`已删除 ${ids.length} 个模板`, { tone: 'info' });
  };

  /** 模板行：图标 + 名称 + 一句说明；右边 hover 才出现的删除键（两步确认）。 */
  const renderTemplateRow = (
    key: string,
    icon: (typeof TEMPLATE_ICON)[keyof typeof TEMPLATE_ICON],
    label: string,
    hint: string,
    onClick: () => void,
    onDelete?: () => void,
    deleteLabel?: string,
  ) => {
    const Icon = icon;
    const confirming = confirmTemplateId === key;
    const checkedTpl = selectedTemplates.has(key);
    return (
      <div key={key} className="group relative">
        {/* 包整行按钮必须给 `block w-full`：Tooltip 默认是 inline-flex，
            里面的 w-full 会退化成「文字那么宽」，悬停底色就短一截、盖不满整行。 */}
        <Tooltip
          label={templateSelecting ? (checkedTpl ? '取消选择' : '选中这个模板') : hint}
          side="top"
          className="block w-full"
        >
          <button
            type="button"
            // 多选模式下整行就是复选框，不再承担「填提示词」——和最近会话的批量清理同一套
            role={templateSelecting ? 'checkbox' : undefined}
            aria-checked={templateSelecting ? checkedTpl : undefined}
            aria-label={templateSelecting ? `选择模板「${label}」` : undefined}
            onClick={templateSelecting ? () => toggleTemplate(key) : onClick}
            className={`flex w-full items-center gap-2 rounded-control py-1 pl-2 text-left transition-colors ${
              templateSelecting
                ? checkedTpl
                  ? 'bg-brand-soft text-brand-strong'
                  : 'hover:bg-surface-hover'
                : 'pr-8 hover:bg-surface-hover'
            }`}
          >
            {templateSelecting ? (
              <span
                aria-hidden
                className={`grid h-3.5 w-3.5 shrink-0 place-items-center rounded-[4px] border transition-colors ${
                  checkedTpl
                    ? 'border-brand-border bg-brand-solid text-white'
                    : 'border-line-strong bg-surface'
                }`}
              >
                {checkedTpl ? <IconCheck size={9} /> : null}
              </span>
            ) : null}
            <span
              className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-[4px] ${
                templateSelecting && checkedTpl
                  ? 'bg-brand-soft text-brand'
                  : 'bg-surface-sunken text-muted group-hover:bg-brand-soft group-hover:text-brand'
              }`}
            >
              <Icon size={12} />
            </span>
            <span className="min-w-0 flex-1">
              <span
                className={`block text-mini font-medium ${
                  templateSelecting && checkedTpl
                    ? 'text-brand-strong'
                    : 'text-ink-soft group-hover:text-ink'
                }`}
              >
                {label}
              </span>
              <span className="block truncate text-caption text-faint">{hint}</span>
            </span>
          </button>
        </Tooltip>

        {/* 删除：跟最近会话同一种形态——hover 才出现，点开先问一句，✓ 才真删。
            多选模式下藏起来，避免和复选框抢点击。 */}
        {onDelete && !templateSelecting ? (
          <div className="absolute top-1/2 right-1 -translate-y-1/2">
            {confirming ? (
              <div className="flex items-center gap-0.5 rounded-chip bg-surface/95 px-0.5 py-0.5 shadow-card">
                <IconButton
                  label={`确认删除模板「${label}」`}
                  tone="danger"
                  className="h-6 w-6"
                  onClick={() => {
                    onDelete();
                    setConfirmTemplateId(null);
                  }}
                >
                  <IconCheck size={11} />
                </IconButton>
                <IconButton
                  label="取消删除"
                  className="h-6 w-6"
                  onClick={() => setConfirmTemplateId(null)}
                >
                  <IconX size={11} />
                </IconButton>
              </div>
            ) : (
              <IconButton
                label={deleteLabel ?? `删除模板「${label}」`}
                className="h-6 w-6 opacity-0 transition-opacity group-hover:opacity-100 focus-within:opacity-100 hover:text-danger max-sm:opacity-100"
                onClick={() => setConfirmTemplateId(key)}
              >
                <IconTrash size={11} />
              </IconButton>
            )}
          </div>
        ) : null}
      </div>
    );
  };

  return (
    /* 卡片式布局：左栏是浮在画布上的一块独立圆角面板（边框 + 细阴影），
       不再用一条竖线与对话区硬拼——三块面板各自成卡片，靠间隙分段。 */
    <aside className="window-inset-top flex h-full w-rail shrink-0 flex-col overflow-hidden rounded-panel border border-line bg-surface shadow-panel">
      <div className="space-y-2 px-3 pt-2 pb-1">
        <Button
          variant="primary"
          size="sm"
          className="w-full"
          onClick={onNew}
          leading={<IconPlus size={14} />}
        >
          新建会话
        </Button>

        {/* 会话搜索：只在标题里找，本地过滤，不占后端 */}
        <label className="flex h-7 items-center gap-1.5 rounded-control border border-line bg-surface-soft px-2 focus-within:border-brand">
          <IconSearch size={12} className="shrink-0 text-faint" />
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="搜索会话或对话内容…"
            aria-label="搜索会话"
            className="min-w-0 flex-1 bg-transparent text-caption text-ink placeholder:text-faint focus:outline-none"
          />
          {query ? (
            <button
              type="button"
              aria-label="清空搜索"
              onClick={() => setQuery('')}
              className="shrink-0 rounded-chip p-0.5 text-faint transition-colors hover:text-ink"
            >
              <IconX size={10} />
            </button>
          ) : null}
        </label>
      </div>

      <div className="px-3 pt-2">
        <div className="mb-1 flex items-center justify-between gap-1">
          {templateSelecting ? (
            <SectionLabel>
              已选
              <span className="ml-1 font-normal text-brand">{selectedTemplates.size}</span>
            </SectionLabel>
          ) : (
            <SectionLabel>模板</SectionLabel>
          )}

          <div className="flex items-center gap-1">
            {templateSelecting ? (
              <>
                {/* 恢复默认只在多选工具条里出现：平时不占标题行、不刺眼，
                    删狠了还找得到回来的路 */}
                {hiddenTemplates.length > 0 ? (
                  <IconButton
                    label={`恢复默认模板（${hiddenTemplates.length}）`}
                    className="h-6 w-6"
                    onClick={() => {
                      setHiddenTemplates(restoreTemplates());
                      exitTemplateSelecting();
                      toast.show('已恢复默认模板', { tone: 'ok' });
                    }}
                  >
                    <IconRotate size={12} />
                  </IconButton>
                ) : null}
                <IconButton label="全选模板" className="h-6 w-6" onClick={selectAllTemplates}>
                  <IconList size={12} />
                </IconButton>
                {confirmTemplateBulk ? (
                  <div className="flex items-center gap-0.5 rounded-chip bg-surface/95 px-0.5 py-0.5 shadow-card">
                    <IconButton
                      label={`确认删除选中的 ${selectedTemplates.size} 个模板`}
                      tone="danger"
                      className="h-6 w-6"
                      onClick={deleteSelectedTemplates}
                    >
                      <IconCheck size={12} />
                    </IconButton>
                    <IconButton
                      label="取消删除"
                      className="h-6 w-6"
                      onClick={() => setConfirmTemplateBulk(false)}
                    >
                      <IconX size={12} />
                    </IconButton>
                  </div>
                ) : (
                  <IconButton
                    label="删除选中模板"
                    className="h-6 w-6"
                    disabled={selectedTemplates.size === 0}
                    onClick={() => setConfirmTemplateBulk(true)}
                  >
                    <IconTrash size={12} />
                  </IconButton>
                )}
                <IconButton
                  label="退出模板多选"
                  className="h-6 w-6"
                  onClick={exitTemplateSelecting}
                >
                  <IconX size={12} />
                </IconButton>
              </>
            ) : (
              <IconButton
                label="批量管理模板"
                className="h-6 w-6 text-faint"
                onClick={startTemplateSelecting}
              >
                <IconList size={12} />
              </IconButton>
            )}
          </div>
        </div>
        <div className="space-y-0.5">
          {/* 删光了不能是死路：给一句话 + 一个恢复入口，不用先猜「多选」在哪 */}
          {visibleTemplates.length === 0 && userTemplates.length === 0 ? (
            <div className="rounded-control border border-dashed border-line px-2 py-2">
              <p className="text-caption text-faint">
                {hiddenTemplates.length > 0 ? '模板都删掉了' : '还没有模板'}
              </p>
              {hiddenTemplates.length > 0 ? (
                <button
                  type="button"
                  onClick={() => {
                    setHiddenTemplates(restoreTemplates());
                    exitTemplateSelecting();
                    toast.show('已恢复默认模板', { tone: 'ok' });
                  }}
                  className="mt-1 inline-flex items-center gap-1 rounded-chip px-1 py-0.5 text-[10px] text-muted transition-colors hover:bg-surface-hover hover:text-ink"
                >
                  <IconRotate size={10} />
                  恢复默认模板（{hiddenTemplates.length}）
                </button>
              ) : null}
            </div>
          ) : null}

          {visibleTemplates.map((template) =>
            renderTemplateRow(
              template.id,
              TEMPLATE_ICON[template.icon],
              template.label,
              template.hint,
              () => onTemplate(template),
              () => {
                setHiddenTemplates(hideTemplates([template.id]));
                toast.show(`已删除模板「${template.label}」`, { tone: 'info' });
              },
            ),
          )}

          {userTemplates.map((template) =>
            renderTemplateRow(
              template.id,
              TEMPLATE_ICON.user,
              template.label,
              template.prompt,
              () =>
                onTemplate({
                  id: template.id,
                  label: template.label,
                  hint: template.prompt,
                  icon: 'user',
                  prompt: template.prompt,
                }),
              () => {
                setUserTemplates(removeUserTemplate(template.id));
                toast.show(`已删除模板「${template.label}」`, { tone: 'info' });
              },
            ),
          )}

          {addingTemplate ? (
            <AddTemplateForm
              onCancel={() => setAddingTemplate(false)}
              onSave={(label, prompt) => {
                setUserTemplates(addUserTemplate(label, prompt));
                setAddingTemplate(false);
              }}
            />
          ) : (
            <button
              type="button"
              onClick={() => setAddingTemplate(true)}
              className="flex w-full items-center gap-2 rounded-control border border-dashed border-line-strong py-1 pr-2 pl-2 text-left transition-colors hover:border-brand-line hover:bg-brand-soft/40"
            >
              <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-[4px] bg-surface-sunken text-muted">
                <IconPlus size={12} />
              </span>
              <span className="text-caption text-muted">添加个人模板</span>
            </button>
          )}
        </div>
      </div>

      {projectsSlot}

      <div className="mt-3 flex min-h-0 flex-1 flex-col">
        <div className="flex items-center justify-between px-3">
          {selecting ? (
            <SectionLabel>
              已选
              <span className="ml-1 font-normal text-brand">{selected.size}</span>
              <span className="ml-1 font-normal text-faint">/ 本页 {sessions.length}</span>
            </SectionLabel>
          ) : (
            <SectionLabel>
              最近会话
              {total > 0 ? <span className="ml-1 font-normal text-faint">{total}</span> : null}
            </SectionLabel>
          )}
          <div className="flex items-center gap-0.5">
            {selecting ? (
              <IconButton label="退出批量清理" className="h-6 w-6" onClick={exitSelecting}>
                <IconX size={12} />
              </IconButton>
            ) : (
              <>
                {/* 批量清理入口常驻（不藏 hover）：26 个会话要一个个点 ⋮ 删太累了 */}
                <IconButton
                  label="批量清理会话"
                  className="h-6 w-6"
                  onClick={startSelecting}
                  disabled={total === 0}
                >
                  <IconTrash size={12} />
                </IconButton>
                <IconButton label="刷新会话列表" className="h-6 w-6" onClick={onRetry}>
                  <IconRefresh size={12} />
                </IconButton>
              </>
            )}
          </div>
        </div>

        <div className="mt-1 min-h-0 flex-1 overflow-y-auto px-2 pb-2">
          {sessionsStatus === 'loading' && sessions.length === 0 ? (
            <div className="space-y-2 px-1 py-1">
              {[0, 1, 2].map((index) => (
                <div key={index} className="space-y-1">
                  <Skeleton className="h-3 w-4/5" />
                  <Skeleton className="h-2.5 w-2/5" />
                </div>
              ))}
            </div>
          ) : sessionsStatus === 'error' ? (
            <CardError message={sessionsError ?? '会话加载失败'} onRetry={onRetry} />
          ) : sessions.length === 0 ? (
            <div className="rounded-control border border-dashed border-line px-2.5 py-4 text-center">
              <div className="text-caption text-muted">还没有会话</div>
              <div className="mt-1 text-caption text-faint">发送第一条任务即可创建</div>
            </div>
          ) : visibleSessions.length === 0 ? (
            <div className="rounded-control border border-dashed border-line px-2.5 py-4 text-center">
              <div className="text-caption text-muted">没有匹配的会话</div>
              <button
                type="button"
                onClick={() => setQuery('')}
                className="mt-1 text-caption text-brand underline underline-offset-2"
              >
                清空搜索
              </button>
            </div>
          ) : (
            <ul className="space-y-0.5">
              {visibleSessions.map((session) => {
                const active = session.thread_id === activeThreadId;
                const renaming = renamingId === session.thread_id;
                const confirming = confirmDeleteId === session.thread_id;
                const checked = selected.has(session.thread_id);
                return (
                  <li key={session.thread_id} className="group relative">
                    {renaming ? (
                      <div className="flex items-center gap-1 rounded-control border border-brand-line bg-surface px-1.5 py-1">
                        <input
                          value={renameDraft}
                          onChange={(event) => setRenameDraft(event.target.value)}
                          onKeyDown={(event) => {
                            if (event.key === 'Enter') submitRename(session.thread_id);
                            if (event.key === 'Escape') setRenamingId(null);
                          }}
                          aria-label="会话标题"
                          className="h-6 min-w-0 flex-1 rounded-[4px] border border-line px-1.5 text-caption text-ink focus:border-brand focus:outline-none"
                        />
                        <IconButton
                          label="保存标题"
                          className="h-6 w-6 text-ok"
                          onClick={() => submitRename(session.thread_id)}
                        >
                          <IconCheck size={12} />
                        </IconButton>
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
                        // 选择模式下整行就是复选框（可勾可选、键盘可操作），不再承担「切会话」
                        role={selecting ? 'checkbox' : undefined}
                        aria-checked={selecting ? checked : undefined}
                        onClick={() =>
                          selecting
                            ? toggleSelected(session.thread_id)
                            : onSelect(session.thread_id)
                        }
                        className={`w-full rounded-control px-2.5 py-2 text-left transition-colors ${
                          selecting ? 'pr-2.5' : 'pr-12'
                        } ${
                          selecting
                            ? checked
                              ? 'bg-brand-soft text-brand-strong'
                              : 'text-ink-soft hover:bg-surface-hover'
                            : active
                              ? 'bg-brand-soft text-brand-strong'
                              : 'text-ink-soft hover:bg-surface-hover'
                        }`}
                      >
                        {active && !selecting ? (
                          <span className="absolute top-1.5 bottom-1.5 left-0 w-[3px] rounded-full bg-brand" />
                        ) : null}
                        <div className="flex items-center gap-1.5">
                          {selecting ? (
                            <span
                              aria-hidden
                              className={`grid h-3.5 w-3.5 shrink-0 place-items-center rounded-[4px] border transition-colors ${
                                checked
                                  ? 'border-brand-border bg-brand-solid text-white'
                                  : 'border-line-strong bg-surface'
                              }`}
                            >
                              {checked ? <IconCheck size={9} /> : null}
                            </span>
                          ) : null}
                          {session.pinned ? (
                            <IconPin size={11} className="shrink-0 text-warn" />
                          ) : null}
                          <div className="truncate text-mini font-medium">
                            {session.title || '未命名会话'}
                          </div>
                        </div>
                        <div className="mt-0.5 flex flex-wrap items-center gap-1 text-caption text-faint">
                          <span>{timeAgo(session.updated_at)}</span>
                          <span>·</span>
                          <span>{session.message_count} 条</span>
                          {session.artifact_count ? (
                            <Badge tone="neutral">{session.artifact_count} 产物</Badge>
                          ) : null}
                        </div>
                      </button>
                    )}

                    {renaming || selecting ? null : (
                      <div className="absolute top-1 right-0.5">
                        {confirming ? (
                          <div className="flex items-center gap-0.5 rounded-chip bg-surface/95 px-1 py-0.5 shadow-card">
                            {/* 「删除？」这行红字去掉：确认态只留 ✓ / ✕ 两个图标，
                                含义由 tooltip 说明（确认删除会话 / 取消删除），不再用文字挤占会话标题。 */}
                            <IconButton
                              label="确认删除会话"
                              tone="danger"
                              className="h-6 w-6"
                              onClick={() => {
                                onDelete(session.thread_id);
                                setConfirmDeleteId(null);
                              }}
                            >
                              <IconCheck size={12} />
                            </IconButton>
                            <IconButton
                              label="取消删除"
                              className="h-6 w-6"
                              onClick={() => setConfirmDeleteId(null)}
                            >
                              <IconX size={12} />
                            </IconButton>
                          </div>
                        ) : (
                          <div className="flex items-center gap-0.5 opacity-0 transition-opacity group-hover:opacity-100 focus-within:opacity-100">
                            {/* 导出与 ⋮ 并排：导出是「拿走一份」，⋮ 是「改这个会话」，两类动作不混在一个菜单里 */}
                            <ExportMenu session={session} />
                            <SessionRowMenu
                              title={session.title}
                              pinned={Boolean(session.pinned)}
                              onTogglePin={() => onTogglePin(session.thread_id, !session.pinned)}
                              onRename={() => {
                                setRenamingId(session.thread_id);
                                setRenameDraft(session.title);
                                setConfirmDeleteId(null);
                              }}
                              onDelete={() => setConfirmDeleteId(session.thread_id)}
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

        {selecting ? (
          <div className="shrink-0 border-t border-line px-2 py-1.5">
            <Button
              variant="danger"
              size="sm"
              className={`w-full ${confirmBulk ? 'ring-2 ring-danger-line' : ''}`}
              disabled={selected.size === 0 || bulkBusy}
              loading={bulkBusy}
              leading={bulkBusy ? undefined : <IconTrash size={12} />}
              onClick={() => void runBulkDelete()}
            >
              {confirmBulk ? `确认删除 ${selected.size} 个` : `删除选中（${selected.size}）`}
            </Button>
            <div className="mt-1 flex items-center justify-between text-caption text-faint">
              <button
                type="button"
                className="rounded-chip px-1 py-0.5 transition-colors hover:bg-surface-hover hover:text-ink"
                onClick={togglePageSelection}
              >
                {allPageSelected ? '取消本页' : '全选本页'}
              </button>
              {total > sessions.length ? (
                <button
                  type="button"
                  className="rounded-chip px-1 py-0.5 transition-colors hover:bg-surface-hover hover:text-ink"
                  onClick={() => void selectEverywhere()}
                >
                  选中全部 {total} 个
                </button>
              ) : (
                <span>Esc 退出</span>
              )}
            </div>
          </div>
        ) : null}

        {pageCount > 1 ? (
          <div className="flex shrink-0 items-center justify-between border-t border-line px-2 py-1.5 text-caption text-faint">
            <IconButton
              label="上一页"
              className="h-6 w-6"
              disabled={page <= 1}
              onClick={() => onPage(Math.max(1, page - 1))}
            >
              <IconChevronLeft size={12} />
            </IconButton>
            <span>
              第 {page}/{pageCount} 页 · {total} 个
            </span>
            <IconButton
              label="下一页"
              className="h-6 w-6"
              disabled={page >= pageCount}
              onClick={() => onPage(Math.min(pageCount, page + 1))}
            >
              <IconChevronRight size={12} />
            </IconButton>
          </div>
        ) : null}
      </div>

      {/* 底部工具条：产物 / 用量 / 设置 + 「更多」。
          主题不在这一行：它是「切外观」不是「去哪」，跟这几个入口并排会被当成页面入口，
          已挪到对话区标题行右侧，和右栏开关做成一排图标。 */}
      <nav
        className="relative flex items-stretch gap-0.5 border-t border-line px-1.5 py-1.5"
        aria-label="功能导航"
      >
        {dockItems.map((item) => {
          const Icon = NAV_ICON[item.key];
          return (
            <Tooltip
              key={item.key}
              side="top"
              className="block flex-1"
              label={item.real ? item.description : `${item.description}（即将上线）`}
            >
              <NavLink
                to={item.path}
                className={({ isActive }) =>
                  `flex w-full flex-col items-center gap-0.5 rounded-control py-1 transition-colors ${
                    isActive
                      ? 'bg-brand-soft font-medium text-brand-strong'
                      : item.real
                        ? 'text-muted hover:bg-surface-hover hover:text-ink'
                        : 'text-faint hover:bg-surface-hover'
                  }`
                }
              >
                <Icon size={15} />
                <span className="w-full truncate text-center text-caption font-medium leading-tight">
                  {item.short ?? item.label}
                </span>
              </NavLink>
            </Tooltip>
          );
        })}

        <div className="relative flex-1" ref={moreRef}>
          <button
            type="button"
            aria-haspopup="menu"
            aria-expanded={moreOpen}
            onClick={() => setMoreOpen((value) => !value)}
            className={`flex w-full flex-col items-center gap-0.5 rounded-control py-1 transition-colors ${
              moreOpen
                ? 'bg-brand-soft text-brand-strong'
                : 'text-muted hover:bg-surface-hover hover:text-ink'
            }`}
          >
            <IconList size={15} />
            <span className="w-full truncate text-center text-caption font-medium leading-tight">
              更多
            </span>
          </button>
          {moreOpen ? (
            <div
              role="menu"
              className="absolute right-0 bottom-full z-30 mb-1 w-[10.5rem] overflow-hidden rounded-control border border-line bg-surface py-1 shadow-pop"
            >
              {moreItems.map((item) => {
                const Icon = NAV_ICON[item.key];
                return (
                  <NavLink
                    key={item.key}
                    to={item.path}
                    role="menuitem"
                    onClick={() => setMoreOpen(false)}
                    className="flex w-full items-center gap-2 px-2.5 py-1.5 text-caption text-ink-soft transition-colors hover:bg-surface-hover hover:text-ink"
                  >
                    <Icon size={12} className="text-muted" />
                    {item.label}
                    {item.real ? null : (
                      <span className="ml-auto text-[10px] text-faint">即将上线</span>
                    )}
                  </NavLink>
                );
              })}
            </div>
          ) : null}
        </div>
      </nav>
    </aside>
  );
}
