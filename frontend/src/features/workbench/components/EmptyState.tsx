import { TASK_TEMPLATES } from '../../../shared/config/templates';
import { IconArrowRight, IconPaperclip, IconWand } from '../../../shared/ui/Icons';
import type { TaskTemplate } from '../../../shared/config/templates';

export function EmptyState({
  onUploadRequest,
  onTemplate,
}: {
  onUploadRequest: () => void;
  onTemplate: (template: TaskTemplate) => void;
}) {
  // my-auto：空间富余时垂直居中，空间不足时自动退化为顶部对齐（不会被裁掉上半截）
  return (
    <div className="empty-hero my-auto flex flex-col items-center px-4">
      <div className="empty-hero__head flex flex-col items-center">
        <div className="empty-hero__icon flex items-center justify-center rounded-2xl bg-gradient-to-br from-[#3b82f6] to-[#1d4ed8] text-white shadow-card">
          <IconWand size={22} />
        </div>
        <h1 className="empty-hero__title text-display font-semibold tracking-tight text-ink">
          把一份材料，变成可交付的文档
        </h1>
      </div>
      <p className="empty-hero__lead max-w-[27.5rem] text-center text-mini text-muted">
        上传素材或选择模板。Agent 会先给出计划，逐步执行工具调用，
        并在生成文件、删除产物等高风险动作前请你确认。
      </p>

      <div className="empty-hero__block w-full max-w-[28.75rem]">
        <button
          type="button"
          onClick={onUploadRequest}
          className="group flex w-full flex-col items-start gap-1 rounded-card border border-line bg-surface px-3.5 py-3 text-left shadow-card transition-all duration-150 hover:border-brand-border hover:bg-brand-soft/70 hover:shadow-pop active:bg-brand-soft"
        >
          <span className="flex h-7 w-7 items-center justify-center rounded-control bg-surface-sunken text-muted transition-colors group-hover:bg-brand-solid group-hover:text-white">
            <IconPaperclip size={15} />
          </span>
          <span className="mt-1 text-mini font-semibold text-ink transition-colors group-hover:text-brand-strong">
            上传素材
          </span>
          <span className="text-caption text-faint transition-colors group-hover:text-ink-soft">
            docx / txt / md / pdf / xlsx / csv（素材会解析成文本，产物格式可在输入区改选）
          </span>
        </button>
      </div>

      <div className="empty-hero__block w-full max-w-[28.75rem]">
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
              className="group inline-flex items-center gap-1.5 rounded-full border border-line bg-surface px-2.5 py-1 text-caption text-ink-soft shadow-card transition-all duration-150 hover:border-brand-border hover:bg-brand-soft hover:text-brand-strong hover:shadow-pop active:bg-brand-soft/80"
            >
              {template.label}
              <span className="text-faint transition-colors group-hover:text-brand-strong">
                {template.hint}
              </span>
              <IconArrowRight
                size={11}
                className="text-faint transition-colors group-hover:text-brand"
              />
            </button>
          ))}
        </div>
      </div>

      <div className="empty-hero__foot flex items-center gap-1.5 text-caption text-faint">
        <span className="h-1 w-1 rounded-full bg-faint" />
        演示使用 mock 引擎：产物只写入本地产物目录，不外发
      </div>
    </div>
  );
}
