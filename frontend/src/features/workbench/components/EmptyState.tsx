import { useState } from 'react';
import {
  IconChevronRight,
  IconDoc,
  IconList,
  IconLogo,
  IconPencil,
  IconShield,
  IconUpload,
} from '../../../shared/ui/Icons';
import {
  DEFAULT_STARTERS,
  loadStarterPrompts,
  persistStarterPrompts,
  type StarterId,
  type StarterPrompt,
} from '../state/starter-prompts';
import { StarterPromptEditor } from './StarterPromptEditor';
import type { DragEvent } from 'react';

/** 三张卡各自的图标：整理→文档、提取待办→清单、审阅合同→盾牌。
    三张都用文档图标时，扫读只剩标题一条信息；图标本来就该分担一半辨识。 */
function StarterIcon({ id }: { id: StarterId }) {
  const className = 'shrink-0 text-brand';
  if (id === 'meeting') return <IconList size={13} className={className} />;
  if (id === 'contract') return <IconShield size={13} className={className} />;
  return <IconDoc size={13} className={className} />;
}

export function EmptyState({
  onUploadRequest,
  onUploadFiles,
  onPickStarter,
}: {
  onUploadRequest: () => void;
  /** 拖拽进来的文件走和「+」一样的上传链路 */
  onUploadFiles?: (files: File[]) => void;
  /** 点起步示例：把提示词填进输入框，光标落在末尾 */
  onPickStarter?: (text: string) => void;
}) {
  const [dragging, setDragging] = useState(false);
  const [starters, setStarters] = useState<StarterPrompt[]>(() => loadStarterPrompts());
  const [editingIndex, setEditingIndex] = useState<number | null>(null);
  const editing = editingIndex === null ? null : starters[editingIndex];
  const editingDefault = editingIndex === null ? null : DEFAULT_STARTERS[editingIndex];

  const saveStarter = (index: number, next: StarterPrompt) => {
    const updated = starters.map((starter, current) => (current === index ? next : starter));
    setStarters(updated);
    persistStarterPrompts(updated);
    setEditingIndex(null);
  };

  const onDrop = (event: DragEvent<HTMLButtonElement>) => {
    event.preventDefault();
    setDragging(false);
    const files = Array.from(event.dataTransfer.files ?? []);
    if (files.length > 0) onUploadFiles?.(files);
  };

  // my-auto：空间富余时垂直居中，空间不足时自动退化为顶部对齐（不会被裁掉上半截）
  return (
    <div className="empty-hero my-auto flex w-full flex-col items-center px-4">
      <div className="flex w-full max-w-[38.75rem] flex-col items-center">
        <div className="empty-hero__head flex flex-col items-center">
          {/* 产品入口用应用图标本身：蓝底白星，和侧边栏、桌面端保持同一枚标识 */}
          <div className="empty-hero__icon flex items-center justify-center">
            <IconLogo className="h-full w-full" />
          </div>
          <h1 className="empty-hero__title text-pretty text-display font-semibold tracking-tight text-ink">
            把一份材料，变成可交付的文档
          </h1>
        </div>
        <p className="empty-hero__lead max-w-[36rem] text-center text-mini text-muted">
          把素材放进来，说一句想要的结果。
        </p>

        {/* 拖拽区：整块可点。虚线边框本身就是「可以放东西」的提示，
            不再用一张带图标和两行说明的白色卡片去模拟表单字段。 */}
        <button
          type="button"
          onClick={onUploadRequest}
          onDragEnter={(event) => {
            event.preventDefault();
            setDragging(true);
          }}
          onDragOver={(event) => {
            event.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
          aria-label="上传素材"
          className={`wb-drop empty-hero__block flex min-h-[6.5rem] w-full flex-col items-center justify-center gap-2 rounded-[14px] border-[1.5px] border-dashed px-4 py-4 text-center transition-colors duration-150 ${
            dragging
              ? 'border-brand bg-brand-soft'
              : 'border-brand-line bg-brand-soft/35 hover:border-brand hover:bg-brand-soft/70'
          }`}
        >
          <span className="wb-drop-row flex items-center gap-2.5">
            <span className="wb-upload-ic flex h-8 w-8 items-center justify-center rounded-full bg-brand-soft text-brand">
              <IconUpload size={16} />
            </span>
            <span className="wb-drop-text text-mini font-semibold text-ink">
              拖入文件，或 <span className="text-brand">点击选择</span>
            </span>
          </span>
          <span className="wb-drop-sub text-caption text-faint">
            Word · PDF · Excel · PPT · 图片 · 录音 | 文档 20 MB，图片与音视频 200 MB
          </span>
        </button>

        {/* 三张常用提示词卡：点卡片只填入输入框；右上角铅笔可替换成自己的常用任务。 */}
        <div className="wb-sug-grid mt-3 grid w-full gap-2.5 lg:grid-cols-3">
          {starters.map((starter, index) => (
            <div key={starter.id} className="group relative min-w-0">
              <button
                type="button"
                onClick={() => onPickStarter?.(starter.prompt)}
                title="点击填入输入框"
                className="wb-sug-card group/card h-full w-full cursor-pointer rounded-[12px] border border-line bg-surface py-2.5 pl-3 pr-8 text-left shadow-card transition-[border-color,background-color,box-shadow,transform] duration-150 hover:-translate-y-0.5 hover:border-brand hover:bg-brand-soft hover:shadow-[0_10px_24px_-14px_var(--color-brand)] active:translate-y-0"
              >
                <span className="wb-sug-st flex min-w-0 items-center gap-1.5 text-mini font-semibold text-ink transition-colors group-hover/card:text-brand-strong">
                  <StarterIcon id={starter.id} />
                  <span className="min-w-0">{starter.title}</span>
                </span>
                <span className="wb-sug-sd mt-1 block text-caption leading-snug text-faint transition-colors group-hover/card:text-ink-soft">
                  {starter.desc}
                </span>
                <IconChevronRight
                  size={13}
                  aria-hidden="true"
                  className="wb-sug-go absolute right-2 bottom-2.5 translate-x-0.5 text-brand opacity-0 transition-[opacity,transform] duration-150 group-hover/card:translate-x-0 group-hover/card:opacity-100"
                />
              </button>
              <button
                type="button"
                aria-label={`编辑“${starter.title}”`}
                title="编辑这张提示词卡"
                onClick={() => setEditingIndex(index)}
                className="wb-sug-edit absolute right-1.5 top-1.5 flex h-6 w-6 items-center justify-center rounded-[6px] text-faint opacity-60 transition-colors hover:bg-surface-hover hover:text-brand focus-visible:opacity-100 group-hover:opacity-100"
              >
                <IconPencil size={12} />
              </button>
            </div>
          ))}
        </div>

        {editing && editingDefault ? (
          <StarterPromptEditor
            key={editing.id}
            starter={editing}
            defaultStarter={editingDefault}
            index={editingIndex ?? 0}
            onSave={(next) => {
              if (editingIndex !== null) saveStarter(editingIndex, next);
            }}
            onClose={() => setEditingIndex(null)}
          />
        ) : null}
      </div>
    </div>
  );
}
