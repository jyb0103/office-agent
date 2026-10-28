import { useEffect, useRef, useState } from 'react';
import {
  APPROVAL_MODES,
  APPROVAL_MODE_HINTS,
  APPROVAL_MODE_LABELS,
} from '../../../shared/config/approval-modes';
import {
  OUTPUT_FORMAT_LABELS,
  extOfFilename,
  orderedFormats,
} from '../../../shared/config/output-formats';
import { formatBytes } from '../../../shared/lib/format';
import {
  IconAlertTriangle,
  IconCheckCircle,
  IconClock,
  IconFile,
  IconFolder,
  IconPaperclip,
  IconSend,
  IconShield,
  IconSpinner,
  IconStop,
  IconX,
} from '../../../shared/ui/Icons';
import { Button, IconButton, Tooltip } from '../../../shared/ui/primitives';
import { Select } from '../../../shared/ui/Select';
import { uploadTypeLabel } from '../../artifacts';
import { ComposerQuickAccess } from './ComposerQuickAccess';
import { QueuedMessages } from './QueuedMessages';
import type { ApprovalMode } from '../../../shared/config/approval-modes';
import type { OutputFormat } from '../../../shared/config/output-formats';
import type { QueuedMessage, UploadItem } from '../state/workbench';
import type { ChangeEvent, DragEvent, KeyboardEvent, ReactNode, RefObject } from 'react';

const ACCEPT = '.docx,.txt,.pdf,.xlsx';

function UploadChip({ upload, onRemove }: { upload: UploadItem; onRemove: () => void }) {
  const isError = upload.status === 'error';
  const isUploading = upload.status === 'uploading';
  /** 还没开会话：文件在本地排队，等发送任务时才上传 */
  const isStaged = upload.status === 'staged';

  const chip = (
    <div
      className={`flex max-w-full items-center gap-2 rounded-control border py-1 pr-1 pl-1.5 text-caption shadow-card transition-colors ${
        isError
          ? 'border-danger-line bg-danger-soft text-danger'
          : isStaged
            ? 'border-line-strong bg-surface-sunken text-ink-soft hover:border-brand-line hover:bg-surface-hover'
            : isUploading
              ? 'border-brand-line bg-brand-soft text-ink-soft'
              : 'border-line-strong bg-surface-sunken text-ink-soft hover:border-brand-line hover:bg-surface-hover'
      }`}
    >
      {/* 状态灯：深一档的圆底把图标托起来，比裸图标更容易一眼扫到 */}
      <span
        className={`grid h-5 w-5 shrink-0 place-items-center rounded-full bg-surface ${
          isError ? 'text-danger' : isUploading ? 'text-brand' : isStaged ? 'text-muted' : 'text-ok'
        }`}
      >
        {isError ? (
          <IconAlertTriangle size={12} />
        ) : isUploading ? (
          <IconSpinner size={12} />
        ) : isStaged ? (
          <IconFile size={12} />
        ) : (
          <IconCheckCircle size={12} />
        )}
      </span>
      <span className="shrink-0 rounded-chip bg-brand-soft px-1.5 py-px text-[10px] font-semibold tracking-wide text-brand ring-1 ring-brand-line">
        {uploadTypeLabel(upload.filename, upload.ext)}
      </span>
      <span className="max-w-[11.25rem] truncate font-medium text-ink">{upload.filename}</span>
      <span className="shrink-0 tabular-nums text-faint">
        {isUploading
          ? `上传中 ${upload.progress ?? 0}%`
          : isError
            ? '失败'
            : isStaged
              ? '待发送'
              : upload.chars != null
                ? `${upload.chars} 字`
                : formatBytes(upload.size)}
      </span>
      {isUploading ? (
        <span className="h-1 w-10 shrink-0 overflow-hidden rounded-full bg-surface-hover">
          <span
            className="block h-full rounded-full bg-brand transition-all"
            style={{ width: `${upload.progress ?? 0}%` }}
          />
        </span>
      ) : null}
      <IconButton
        label="移除"
        className="h-5 w-5 shrink-0 hover:bg-surface-hover"
        onClick={onRemove}
        disabled={isUploading}
      >
        <IconX size={11} />
      </IconButton>
    </div>
  );

  // 文件名本身就在卡上，再挂一个跟着鼠标的提示纯属噪音；只有失败原因值得用提示补充
  return upload.error ? (
    <Tooltip label={upload.error} side="top">
      {chip}
    </Tooltip>
  ) : (
    chip
  );
}

export function Composer({
  value,
  onChange,
  onSubmit,
  onStop,
  onUploadFiles,
  uploads,
  onRemoveUpload,
  disabled = false,
  isStreaming,
  waitingApproval,
  onOpenApproval,
  outputFormat,
  onOutputFormatChange,
  textareaRef: externalTextareaRef,
  model,
  isMock,
  onModelChanged,
  project,
  onClearProject,
  approvalMode,
  onApprovalModeChange,
  skillsSlot,
  queue = [],
  queuePaused = false,
  onEditQueued,
  onRemoveQueued,
  onPromoteQueued,
  onResumeQueue,
}: {
  value: string;
  onChange: (value: string) => void;
  onSubmit: () => void;
  onStop: () => void;
  onUploadFiles: (files: File[]) => void;
  uploads: UploadItem[];
  onRemoveUpload: (localId: string) => void;
  disabled?: boolean;
  isStreaming: boolean;
  waitingApproval: boolean;
  onOpenApproval: () => void;
  /** 产物格式：默认与首个上传素材同格式，用户可改选其他格式。 */
  outputFormat: OutputFormat;
  onOutputFormatChange: (format: OutputFormat) => void;
  textareaRef?: RefObject<HTMLTextAreaElement | null>;
  /** 当前模型名（快捷入口展示用）。 */
  model?: string | null;
  /** 是否本地 mock 模式（快捷入口徽标用）。 */
  isMock?: boolean;
  /** 切换模型后回调（外层刷新健康检查）。 */
  onModelChanged?: () => void;
  /** 本次任务关联的项目（左栏选中的文档文件夹）。 */
  project?: { id: string; name: string; fileCount?: number } | null;
  onClearProject?: () => void;
  /** 本轮审批策略：由外层持有并持久化，随任务一起发出去。 */
  approvalMode?: ApprovalMode;
  onApprovalModeChange?: (mode: ApprovalMode) => void;
  /** 技能弹层（技能已从左栏搬到输入框）。 */
  skillsSlot?: ReactNode;
  /** 排队中的任务：当前任务结束后自动按顺序执行。 */
  queue?: QueuedMessage[];
  queuePaused?: boolean;
  onEditQueued?: (id: string) => void;
  onRemoveQueued?: (id: string) => void;
  /** 优先执行某条排队任务（提到队首） */
  onPromoteQueued?: (id: string) => void;
  onResumeQueue?: () => void;
}) {
  const innerRef = useRef<HTMLTextAreaElement>(null);
  const textareaRef = externalTextareaRef ?? innerRef;
  const fileInputRef = useRef<HTMLInputElement>(null);
  const composingRef = useRef(false);
  const [dragging, setDragging] = useState(false);
  const [hint, setHint] = useState<string | null>(null);

  useEffect(() => {
    const element = textareaRef.current;
    if (!element) return;
    element.style.height = 'auto';
    element.style.height = `${Math.min(element.scrollHeight, 176)}px`;
  }, [value, textareaRef]);

  useEffect(() => {
    if (!hint) return;
    const timer = window.setTimeout(() => setHint(null), 5000);
    return () => window.clearTimeout(timer);
  }, [hint]);

  const canSend = value.trim().length > 0 && !disabled;
  const readyUploads = uploads.filter(
    (upload) => upload.status === 'parsed' || upload.status === 'staged',
  ).length;

  /**
   * 发送按钮不再用 native disabled 表达「还没写内容」：
   * 实色主按钮却点不动、hover 也没反馈，观感像坏掉了。
   * 点不动时把焦点送回输入框，并明确说清楚缺什么——
   * 只丢了附件没写需求是最容易卡住的一步，得告诉用户「还差一句话」。
   */
  const submit = () => {
    if (disabled) return;
    if (!canSend) {
      setHint(
        readyUploads > 0
          ? `已添加 ${readyUploads} 个素材，请再写一句需求，例如「把这份材料整理成 600 字周报」`
          : '请先输入需求，再点发送',
      );
      textareaRef.current?.focus();
      return;
    }
    setHint(null);
    onSubmit();
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key !== 'Enter' || event.shiftKey) return;
    if (event.nativeEvent.isComposing || composingRef.current) return;
    event.preventDefault();
    submit();
  };

  const handleFiles = (files: FileList | null) => {
    if (!files || files.length === 0) return;
    onUploadFiles(Array.from(files));
  };

  const onPickFile = (event: ChangeEvent<HTMLInputElement>) => {
    handleFiles(event.target.files);
    event.target.value = '';
  };

  const onDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setDragging(false);
    if (disabled) return;
    handleFiles(event.dataTransfer.files);
  };

  return (
    <div className="mx-auto w-full max-w-[51.25rem] px-gutter pt-1 pb-[clamp(0.75rem,2.2vh,1.25rem)]">
      {/* 排队中的任务：上一个任务跑完后自动接着执行，先在这儿让用户看得见、改得动 */}
      <QueuedMessages
        items={queue}
        paused={queuePaused}
        onEdit={(id) => onEditQueued?.(id)}
        onRemove={(id) => onRemoveQueued?.(id)}
        onPromote={(id) => onPromoteQueued?.(id)}
        onResume={() => onResumeQueue?.()}
      />
      <div
        onDragOver={(event) => {
          event.preventDefault();
          if (!disabled) setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        className={`rounded-xl border bg-surface shadow-card transition-all ${
          dragging
            ? 'composer-lit border-brand border-dashed'
            : hint
              ? 'composer-lit-warn border-warn-line'
              : waitingApproval
                ? 'border-warn-line'
                : 'composer-glow border-line-strong'
        }`}
      >
        {waitingApproval ? (
          <div className="flex items-center gap-2 rounded-t-xl border-b border-warn-line bg-warn-soft px-3 py-2 text-caption text-warn">
            <IconShield size={13} className="shrink-0" />
            <span>运行暂停中：请在上方对话里确认或拒绝，确认后自动继续</span>
            <button
              type="button"
              onClick={onOpenApproval}
              className="ml-auto shrink-0 font-medium underline underline-offset-2 hover:text-ink"
            >
              定位审批
            </button>
          </div>
        ) : null}

        {project ? (
          <div className="flex flex-wrap gap-2 px-3 pt-2.5">
            <div className="flex items-center gap-1.5 rounded-control border border-brand-line bg-brand-soft py-1 pr-1 pl-1.5 text-caption">
              <IconFolder size={12} className="shrink-0 text-brand" />
              <span className="shrink-0 rounded-chip bg-surface px-1 py-px text-[10px] font-semibold text-brand">
                项目
              </span>
              <span className="max-w-[13rem] truncate font-medium text-ink">{project.name}</span>
              {typeof project.fileCount === 'number' ? (
                <span className="shrink-0 text-faint">{project.fileCount} 个文档</span>
              ) : null}
              {onClearProject ? (
                <IconButton label="不带项目" className="h-5 w-5" onClick={onClearProject}>
                  <IconX size={11} />
                </IconButton>
              ) : null}
            </div>
          </div>
        ) : null}

        {uploads.length > 0 ? (
          <div className="px-3 pt-2.5">
            <div className="flex flex-wrap gap-2">
              {uploads.map((upload) => (
                <UploadChip
                  key={upload.local_id}
                  upload={upload}
                  onRemove={() => onRemoveUpload(upload.local_id)}
                />
              ))}
            </div>
          </div>
        ) : null}

        <textarea
          ref={textareaRef}
          value={value}
          rows={1}
          onChange={(event) => {
            if (hint) setHint(null);
            onChange(event.target.value);
          }}
          onKeyDown={handleKeyDown}
          onCompositionStart={() => {
            composingRef.current = true;
          }}
          onCompositionEnd={() => {
            composingRef.current = false;
          }}
          disabled={disabled}
          placeholder={
            waitingApproval
              ? '等待审批中：也可以先写下一条，确认后自动接着执行…'
              : isStreaming
                ? '任务运行中：发送后会排进队列，跑完自动接着执行…'
                : project
                  ? `项目「${project.name}」已就位，说说要做什么？例如：把最近修改的合同汇总成台账`
                  : uploads.length > 0
                    ? '已添加素材，说说想让我做什么？例如：按周报格式整理成 600 字'
                    : '今天帮你做些什么？例如：把这份材料整理成 600 字周报'
          }
          /*
           * 输入框「半锁」时（任务在跑 / 等审批），placeholder 其实是一条状态说明，
           * 用最淡的 faint 灰几乎看不见——按状态给品牌色 / 警示色，亮度抬一档；
           * 空闲态也从 faint 提到 muted，提示语的对比度不低于正文的辅助信息。
           */
          className={`block max-h-[11rem] min-h-[2.75rem] w-full resize-none bg-transparent px-4 pt-3 pb-1 text-regular text-ink focus:outline-none disabled:cursor-not-allowed ${
            waitingApproval
              ? 'placeholder:text-warn'
              : isStreaming
                ? 'placeholder:text-brand-strong'
                : 'placeholder:text-muted'
          }`}
          aria-label="任务输入框"
        />

        {hint ? (
          <div
            role="status"
            className="mx-2.5 mb-1 flex items-start gap-1.5 rounded-control border border-warn-line bg-warn-soft px-2.5 py-1.5 text-caption text-warn"
          >
            <IconAlertTriangle size={12} className="mt-[1px] shrink-0" />
            <span>{hint}</span>
          </div>
        ) : null}

        <div className="flex flex-wrap items-center gap-1.5 px-2.5 pb-2">
          <input
            ref={fileInputRef}
            type="file"
            accept={ACCEPT}
            multiple
            className="hidden"
            onChange={onPickFile}
          />
          <IconButton
            label="上传素材（docx / pdf / xlsx / txt）"
            onClick={() => fileInputRef.current?.click()}
            disabled={disabled}
            className="h-7 w-7"
          >
            <IconPaperclip size={15} />
          </IconButton>
          <Select
            value={outputFormat}
            options={orderedFormats(outputFormat).map((format) => ({
              value: format,
              label: OUTPUT_FORMAT_LABELS[format],
              note:
                uploads.length > 0 && extOfFilename(uploads[0]?.filename ?? '') === format
                  ? '（默认·同素材）'
                  : undefined,
            }))}
            disabled={disabled}
            onChange={onOutputFormatChange}
            ariaLabel="产物格式"
            variant="pill"
            leading={<IconFile size={11} />}
            hint="默认与素材同格式，可改选"
          />
          <Select
            value={approvalMode ?? 'risky'}
            options={APPROVAL_MODES.map((mode) => ({
              value: mode,
              label: APPROVAL_MODE_LABELS[mode],
              note: APPROVAL_MODE_HINTS[mode],
            }))}
            disabled={disabled}
            onChange={(next) => onApprovalModeChange?.(next as ApprovalMode)}
            ariaLabel="审批策略"
            variant="pill"
            leading={<IconShield size={11} />}
            hint="Agent 能自己干到什么程度"
          />
          {skillsSlot}
          <ComposerQuickAccess
            model={model ?? null}
            isMock={Boolean(isMock)}
            onModelChanged={onModelChanged}
          />
          {/* 提示语和两个按钮捆成一组靠右：父级是 flex-wrap，散着放会把「排队」挤到第二行 */}
          <div className="ml-auto flex shrink-0 items-center gap-1.5">
            <span className="hidden text-caption text-faint md:inline">
              {isStreaming ? 'Enter 排队' : 'Enter 发送'} · Shift + Enter 换行
            </span>
            {/* 运行中两个动作都要在：停止当前任务，或者把这条排到下一位 */}
            {isStreaming ? (
              <Button variant="danger" size="sm" onClick={onStop} leading={<IconStop size={13} />}>
                停止
              </Button>
            ) : null}
            <Button
              variant="primary"
              size="sm"
              onClick={submit}
              disabled={disabled}
              aria-disabled={!canSend}
              leading={isStreaming ? <IconClock size={13} /> : <IconSend size={13} />}
            >
              {isStreaming ? '排队' : '发送'}
            </Button>
          </div>
        </div>
      </div>
      <div className="mt-1.5 flex items-center justify-between px-1 text-caption text-muted">
        {/* 这句涉及「素材会不会发出去」，必须跟着引擎状态变：
            真实模型下还写「演示环境 / 不外发」是在误导用户 */}
        <span>
          {isMock
            ? '演示环境：产物只写入本地目录，不外发'
            : '真实模型：素材会发给模型解析，产物只写入本地目录'}
        </span>
        <span className="text-faint">Office Agent MVP</span>
      </div>
    </div>
  );
}
