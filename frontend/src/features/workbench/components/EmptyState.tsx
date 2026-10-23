import { TASK_TEMPLATES } from '../../../shared/config/templates';
import { IconArrowRight, IconPaperclip, IconSend, IconWand } from '../../../shared/ui/Icons';
import type { TaskTemplate } from '../../../shared/config/templates';

export function EmptyState({
  onUploadRequest,
  onTemplate,
  onFocusInput,
}: {
  onUploadRequest: () => void;
  onTemplate: (template: TaskTemplate) => void;
  onFocusInput: () => void;
}) {
  return (
    <div className="flex flex-col items-center px-4 pt-10 pb-6">
      <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-gradient-to-br from-[#3b82f6] to-[#1d4ed8] text-white shadow-card">
        <IconWand size={22} />
      </div>
      <h1 className="mt-4 text-display font-semibold tracking-tight text-ink">
        把一份材料，变成可交付的文档
      </h1>
      <p className="mt-2 max-w-[440px] text-center text-mini text-muted">
        上传素材或选择模板。Agent 会先给出计划，逐步执行工具调用，
        并在发送邮件等高风险动作前请你确认。
      </p>

      <div className="mt-6 grid w-full max-w-[460px] grid-cols-2 gap-2.5">
        <button
          type="button"
          onClick={onUploadRequest}
          className="group flex flex-col items-start gap-1 rounded-card border border-line bg-surface px-3.5 py-3 text-left shadow-card transition-colors hover:border-brand-line hover:bg-brand-soft/40"
        >
          <span className="flex h-7 w-7 items-center justify-center rounded-control bg-surface-sunken text-muted group-hover:bg-brand-soft group-hover:text-brand">
            <IconPaperclip size={15} />
          </span>
          <span className="mt-1 text-mini font-semibold text-ink">上传素材</span>
          <span className="text-caption text-faint">docx / txt / md / csv / pdf / xlsx</span>
        </button>

        <button
          type="button"
          onClick={onFocusInput}
          className="group flex flex-col items-start gap-1 rounded-card border border-line bg-surface px-3.5 py-3 text-left shadow-card transition-colors hover:border-brand-line hover:bg-brand-soft/40"
        >
          <span className="flex h-7 w-7 items-center justify-center rounded-control bg-surface-sunken text-muted group-hover:bg-brand-soft group-hover:text-brand">
            <IconSend size={15} />
          </span>
          <span className="mt-1 text-mini font-semibold text-ink">输入任务</span>
          <span className="text-caption text-faint">用一句话描述你要的结果</span>
        </button>
      </div>

      <div className="mt-5 w-full max-w-[460px]">
        <div className="mb-1.5 flex items-center gap-1.5 px-0.5 text-caption text-faint">
          <IconWand size={11} />
          或从模板开始
        </div>
        <div className="flex flex-wrap gap-1.5">
          {TASK_TEMPLATES.map((template) => (
            <button
              key={template.id}
              type="button"
              onClick={() => onTemplate(template)}
              className="group inline-flex items-center gap-1.5 rounded-full border border-line bg-surface px-2.5 py-1 text-caption text-ink-soft shadow-card transition-colors hover:border-brand-line hover:bg-brand-soft/50 hover:text-brand-strong"
            >
              {template.label}
              <span className="text-faint group-hover:text-brand">{template.hint}</span>
              <IconArrowRight size={11} className="text-faint" />
            </button>
          ))}
        </div>
      </div>

      <div className="mt-8 flex items-center gap-1.5 text-caption text-faint">
        <span className="h-1 w-1 rounded-full bg-faint" />
        演示使用 mock 连接器：邮件只写入 mock 发件箱，不会真实外发
      </div>
    </div>
  );
}
