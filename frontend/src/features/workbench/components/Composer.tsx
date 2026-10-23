import { useEffect, useRef, useState } from 'react';
import { formatBytes } from '../../../shared/lib/format';
import {
  IconAlertTriangle,
  IconCheckCircle,
  IconFile,
  IconPaperclip,
  IconSend,
  IconShield,
  IconSpinner,
  IconStop,
  IconX,
} from '../../../shared/ui/Icons';
import { Button, IconButton } from '../../../shared/ui/primitives';
import type { UploadItem } from '../state/workbench';
import type { ChangeEvent, DragEvent, KeyboardEvent, RefObject } from 'react';

const ACCEPT = '.docx,.txt,.md,.csv,.pdf,.xlsx';

function UploadChip({ upload, onRemove }: { upload: UploadItem; onRemove: () => void }) {
  const isError = upload.status === 'error';
  const isUploading = upload.status === 'uploading';

  return (
    <div
      className={`flex max-w-full items-center gap-1.5 rounded-chip border px-2 py-1 text-caption ${
        isError
          ? 'border-danger-line bg-danger-soft text-danger'
          : 'border-line bg-surface-soft text-ink-soft'
      }`}
      title={upload.error ?? upload.filename}
    >
      {isError ? (
        <IconAlertTriangle size={12} />
      ) : isUploading ? (
        <IconSpinner size={12} className="text-brand" />
      ) : (
        <IconCheckCircle size={12} className="text-ok" />
      )}
      <span className="max-w-[180px] truncate">{upload.filename}</span>
      <span className="text-faint">
        {isUploading
          ? `上传中 ${upload.progress ?? 0}%`
          : isError
            ? '失败'
            : upload.chars != null
              ? `${upload.chars} 字`
              : formatBytes(upload.size)}
      </span>
      {isUploading ? (
        <span className="h-1 w-10 overflow-hidden rounded-full bg-surface-sunken">
          <span
            className="block h-full rounded-full bg-brand transition-all"
            style={{ width: `${upload.progress ?? 0}%` }}
          />
        </span>
      ) : null}
      <IconButton
        label="移除"
        className="h-5 w-5 hover:bg-black/5"
        onClick={onRemove}
        disabled={isUploading}
      >
        <IconX size={11} />
      </IconButton>
    </div>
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
  disabled,
  isStreaming,
  waitingApproval,
  onOpenApproval,
  textareaRef: externalTextareaRef,
}: {
  value: string;
  onChange: (value: string) => void;
  onSubmit: () => void;
  onStop: () => void;
  onUploadFiles: (files: File[]) => void;
  uploads: UploadItem[];
  onRemoveUpload: (localId: string) => void;
  disabled: boolean;
  isStreaming: boolean;
  waitingApproval: boolean;
  onOpenApproval: () => void;
  textareaRef?: RefObject<HTMLTextAreaElement | null>;
}) {
  const innerRef = useRef<HTMLTextAreaElement>(null);
  const textareaRef = externalTextareaRef ?? innerRef;
  const fileInputRef = useRef<HTMLInputElement>(null);
  const composingRef = useRef(false);
  const [dragging, setDragging] = useState(false);

  useEffect(() => {
    const element = textareaRef.current;
    if (!element) return;
    element.style.height = 'auto';
    element.style.height = `${Math.min(element.scrollHeight, 176)}px`;
  }, [value, textareaRef]);

  const canSend = value.trim().length > 0 && !disabled;

  const submit = () => {
    if (!canSend) return;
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
    <div className="mx-auto w-full max-w-[820px] px-gutter pt-2 pb-5">
      <div
        onDragOver={(event) => {
          event.preventDefault();
          if (!disabled) setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        className={`rounded-xl border bg-surface shadow-card transition-all ${
          dragging
            ? 'border-brand border-dashed ring-4 ring-brand-soft'
            : waitingApproval
              ? 'border-warn-line'
              : 'border-line-strong focus-within:border-brand-line focus-within:shadow-pop'
        }`}
      >
        {waitingApproval ? (
          <div className="flex items-center gap-2 rounded-t-xl border-b border-warn-line bg-warn-soft px-3 py-2 text-caption text-warn">
            <IconShield size={13} />
            <span>等待审批，输入已暂停：请在右侧确认或拒绝后继续</span>
            <button
              type="button"
              onClick={onOpenApproval}
              className="ml-auto font-medium underline underline-offset-2 hover:text-ink"
            >
              查看审批
            </button>
          </div>
        ) : null}

        {uploads.length > 0 ? (
          <div className="px-3 pt-2.5">
            <div className="flex flex-wrap gap-1.5">
              {uploads.map((upload) => (
                <UploadChip
                  key={upload.local_id}
                  upload={upload}
                  onRemove={() => onRemoveUpload(upload.local_id)}
                />
              ))}
            </div>
            {uploads.some((upload) => upload.preview) ? (
              <div className="mt-1.5 space-y-1 rounded-control border border-line bg-surface-soft px-2 py-1.5">
                {uploads
                  .filter((upload) => upload.preview)
                  .map((upload) => (
                    <div key={upload.local_id} className="text-caption text-muted">
                      <span className="font-medium text-ink-soft">{upload.filename}</span>
                      <span className="text-faint">
                        {' '}
                        · {upload.chars ?? 0} 字 · 预览：{upload.preview}
                      </span>
                    </div>
                  ))}
              </div>
            ) : null}
          </div>
        ) : null}

        <textarea
          ref={textareaRef}
          value={value}
          rows={1}
          onChange={(event) => onChange(event.target.value)}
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
              ? '等待审批中，暂不能发送新任务…'
              : isStreaming
                ? '正在运行，可点击右下角停止…'
                : '描述你要完成的办公任务，例如：把这份材料整理成 600 字周报，发我邮箱草稿'
          }
          className="block max-h-[176px] min-h-[44px] w-full resize-none bg-transparent px-4 pt-3 pb-1 text-regular text-ink placeholder:text-faint focus:outline-none disabled:cursor-not-allowed disabled:opacity-70"
          aria-label="任务输入框"
        />

        <div className="flex items-center gap-1.5 px-2.5 pb-2">
          <input
            ref={fileInputRef}
            type="file"
            accept={ACCEPT}
            multiple
            className="hidden"
            onChange={onPickFile}
          />
          <IconButton
            label="上传素材（docx / txt / md / csv / pdf / xlsx / csv）"
            onClick={() => fileInputRef.current?.click()}
            disabled={disabled}
            className="h-7 w-7"
          >
            <IconPaperclip size={15} />
          </IconButton>
          <span className="hidden items-center gap-1 text-caption text-faint sm:inline-flex">
            <IconFile size={11} />
            支持 docx / txt / md / csv / pdf / xlsx
          </span>
          <span className="ml-auto hidden text-caption text-faint md:inline">
            Enter 发送 · Shift + Enter 换行
          </span>
          {isStreaming ? (
            <Button
              variant="danger"
              size="sm"
              onClick={onStop}
              leading={<IconStop size={13} />}
              className="ml-2"
            >
              停止
            </Button>
          ) : (
            <Button
              variant="primary"
              size="sm"
              onClick={submit}
              disabled={!canSend}
              leading={<IconSend size={13} />}
              className="ml-2"
            >
              发送
            </Button>
          )}
        </div>
      </div>
      <div className="mt-1.5 flex items-center justify-between px-1 text-caption text-faint">
        <span>演示环境：邮件只写入 mock 发件箱，不真实外发</span>
        <span>Office Agent MVP</span>
      </div>
    </div>
  );
}
