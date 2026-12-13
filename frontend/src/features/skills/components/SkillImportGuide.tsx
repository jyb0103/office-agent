import { useRef, useState } from 'react';
import {
  IconCheck,
  IconDownload,
  IconFile,
  IconSparkle,
  IconSpinner,
  IconWand,
} from '../../../shared/ui/Icons';
import { Button, Modal } from '../../../shared/ui/primitives';
import type { SkillDraft } from '../api';
import type { ReactNode } from 'react';

/**
 * 「导入技能」的新手引导。
 *
 * 设计目标：
 *   1. 默认只走「文件导入」一条路：下载模板 → 想清楚三句人话 → 选文件；
 *   2. 「让模型写」单独放在 tab 里，不和手动步骤挤在同一屏；
 *   3. 示例不直接铺 frontmatter，改成中文便签表，英文键收进默认折叠的「进阶」。
 */

const TEMPLATE = `---
name: my-skill
# 名字：只改下面这一行
title: 我的技能
# 它做什么：用一句话说清
description: 一句话说清这个技能帮我做什么
# 什么时候用：写你会说的词
triggers: [关键词1, 关键词2]
---

# 怎么做

1. 第一步做什么
2. 第二步做什么
3. 最后怎么检查对不对

# 注意

- 材料里没有的数字、人名、日期不要编
`;

/** 中文便签表的三个例子：label 是给用户看的话，note 是修改提示。 */
const NOTE_SAMPLE = [
  { label: '名字', value: '周报小助手', note: '① 换个名字' },
  { label: '它做什么', value: '600 字周报，先结论后依据', note: '② 说清要什么' },
  { label: '什么时候用', value: '说“周报”或“写周报”', note: '③ 你会怎么说' },
];

/** 从模型草稿里抽前三步，结构化展示，避免用户先读一整段 Markdown。 */
function stepsFromMarkdown(markdown: string): string[] {
  return markdown
    .split('\n')
    .map((line) => line.trim())
    .filter((line) => /^\d+[.、]\s*/.test(line))
    .slice(0, 3);
}

export function SkillImportGuide({
  onClose,
  onImport,
  importing,
  notice,
  onDraft,
  onUseDraft,
  drafting = false,
  draftError = null,
}: {
  onClose: () => void;
  onImport: (file: File) => void;
  importing: boolean;
  /** 导入结果（成功给技能名，失败给原因），由 useSkills 统一给 */
  notice: string | null;
  /** 让模型写一版；不传则不显示这块入口（没接大模型时） */
  onDraft?: (idea: string) => Promise<SkillDraft | null>;
  /** 用这张草稿导入 */
  onUseDraft?: (draft: SkillDraft) => void;
  drafting?: boolean;
  draftError?: string | null;
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [mode, setMode] = useState<'file' | 'ai'>('file');
  const [fileName, setFileName] = useState<string | null>(null);
  const [idea, setIdea] = useState('');
  const [preview, setPreview] = useState<SkillDraft | null>(null);

  const hasDraft = Boolean(onDraft);
  const activeMode: 'file' | 'ai' = hasDraft ? mode : 'file';

  const downloadTemplate = () => {
    const blob = new Blob([TEMPLATE], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    // 中文文件名在部分系统上会乱码，保持 ASCII
    link.download = 'SKILL.md';
    link.click();
    URL.revokeObjectURL(url);
  };

  const askModel = async () => {
    if (!onDraft || !idea.trim() || drafting) return;
    const result = await onDraft(idea.trim());
    if (result) setPreview(result);
  };

  const failed = notice?.startsWith('导入失败') ?? false;
  const canAsk = Boolean(onDraft) && idea.trim().length > 0 && !drafting;

  return (
    <Modal
      title="导入技能"
      subtitle="技能就是一张便签：写清这类活该怎么干。放进来，以后你一句话，它就照着做。"
      size="xl"
      onClose={onClose}
      footer={
        <>
          <span className="mr-auto text-[calc(10.5px*var(--font-scale))] text-faint">
            导入后随时能在技能列表里关掉，不会占提示词。
          </span>
          <Button variant="ghost" size="sm" data-modal-close onClick={onClose}>
            关闭
          </Button>
        </>
      }
    >
      <input
        ref={inputRef}
        type="file"
        accept=".md,.markdown"
        className="hidden"
        onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = '';
          if (!file) return;
          setFileName(file.name);
          onImport(file);
        }}
      />

      {hasDraft ? (
        <div role="tablist" aria-label="导入方式" className="flex gap-5 border-b border-line">
          <button
            type="button"
            role="tab"
            id="import-tab-file"
            aria-controls="import-pane-file"
            aria-selected={activeMode === 'file'}
            onClick={() => setMode('file')}
            className={`relative pb-2 text-mini transition-colors ${
              activeMode === 'file' ? 'font-semibold text-ink' : 'text-muted hover:text-ink'
            }`}
          >
            导入文件
            {activeMode === 'file' ? (
              <span className="absolute inset-x-0 -bottom-px h-0.5 rounded-full bg-brand" />
            ) : null}
          </button>
          <button
            type="button"
            role="tab"
            id="import-tab-ai"
            aria-controls="import-pane-ai"
            aria-selected={activeMode === 'ai'}
            onClick={() => setMode('ai')}
            className={`relative pb-2 text-mini transition-colors ${
              activeMode === 'ai' ? 'font-semibold text-ink' : 'text-muted hover:text-ink'
            }`}
          >
            让模型写
            {activeMode === 'ai' ? (
              <span className="absolute inset-x-0 -bottom-px h-0.5 rounded-full bg-brand" />
            ) : null}
          </button>
        </div>
      ) : null}

      <div className={hasDraft ? 'pt-3' : undefined}>
        {activeMode === 'file' ? (
          <div
            role={hasDraft ? 'tabpanel' : undefined}
            id={hasDraft ? 'import-pane-file' : undefined}
            aria-labelledby={hasDraft ? 'import-tab-file' : undefined}
          >
            <GuideStep index={1} title="先下载一张空白便签" hint="用记事本或 Word 打开，改完保存">
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={downloadTemplate}
                  leading={<IconDownload size={12} />}
                >
                  下载便签（SKILL.md）
                </Button>
                <span className="text-[calc(10px*var(--font-scale))] text-faint">.md</span>
              </div>
            </GuideStep>

            <GuideStep
              index={2}
              title="先想清楚这三句，再填进模板"
              hint="不用记字段名，模板已按顺序排好"
            >
              <div className="overflow-hidden rounded-control border border-line bg-surface">
                {NOTE_SAMPLE.map((row) => (
                  <div
                    key={row.label}
                    className="flex items-center gap-2 border-b border-line px-2.5 py-2 last:border-b-0"
                  >
                    <span className="w-[4.5rem] shrink-0 text-caption text-faint">{row.label}</span>
                    <span className="min-w-0 flex-1 truncate text-mini font-medium text-ink">
                      {row.value}
                    </span>
                    <span className="shrink-0 text-[calc(10px*var(--font-scale))] text-faint">
                      {row.note}
                    </span>
                  </div>
                ))}
              </div>
              <p className="mt-1.5 text-[calc(10.5px*var(--font-scale))] leading-relaxed text-faint">
                下载的模板里，按这个顺序填就行；模板里的英文名不用管。
              </p>
              <details className="mt-1.5 text-[calc(10.5px*var(--font-scale))] text-faint">
                <summary className="cursor-pointer select-none hover:text-muted">
                  看模板原文（进阶）
                </summary>
                <div className="mt-1 rounded-control border border-line bg-surface-sunken p-2">
                  <pre className="max-h-36 overflow-auto whitespace-pre-wrap break-words font-mono text-[calc(10.5px*var(--font-scale))] leading-[1.65] text-ink-soft">
                    {TEMPLATE}
                  </pre>
                  <p className="mt-1 leading-relaxed">
                    可选：加一行 <Code>category</Code> 归类：办公文档 / 表格数据 / 会议协作 /
                    内容写作 / 文件处理； 加一行 <Code>icon</Code> 换图标：doc / sheet / minutes /
                    retro / shield / book / terminal / folder / list / puzzle。
                  </p>
                </div>
              </details>
            </GuideStep>

            <GuideStep
              index={3}
              title="把这个文件选进来"
              hint="导入后会出现在技能列表，随时能关掉"
            >
              <div className="flex flex-col gap-2.5 rounded-control border border-dashed border-brand-line bg-brand-soft/40 px-3 py-3 sm:flex-row sm:items-center">
                <div className="grid h-9 w-9 shrink-0 place-items-center rounded-control bg-brand-soft text-brand-strong">
                  <IconFile size={16} />
                </div>
                <div className="min-w-0 flex-1">
                  <div className="text-mini font-medium text-ink">拖进来，或点右边选择</div>
                  <div className="mt-0.5 text-[calc(10.5px*var(--font-scale))] text-faint">
                    支持 .md / .markdown，单个文件
                  </div>
                </div>
                <Button
                  variant="primary"
                  size="sm"
                  className="shrink-0"
                  disabled={importing}
                  onClick={() => inputRef.current?.click()}
                  leading={importing ? <IconSpinner size={13} /> : <IconFile size={13} />}
                >
                  {importing ? '正在导入…' : '选文件导入'}
                </Button>
              </div>
              {fileName ? (
                <p className="mt-1.5 flex items-center gap-1.5 text-caption text-ink-soft">
                  <IconFile size={12} className="shrink-0 text-faint" />
                  <span className="truncate">{fileName}</span>
                </p>
              ) : null}
              {notice ? (
                <p
                  className={`mt-1.5 flex items-start gap-1.5 rounded-control px-2 py-1.5 text-caption ${
                    failed ? 'bg-danger-soft text-danger' : 'bg-ok-soft text-ok'
                  }`}
                >
                  {failed ? null : <IconCheck size={12} className="mt-0.5 shrink-0" />}
                  <span>{notice}</span>
                </p>
              ) : null}
            </GuideStep>

            {hasDraft ? (
              <p className="mt-1 border-t border-line pt-2.5 text-[calc(10.5px*var(--font-scale))] leading-relaxed text-faint">
                没有现成文件也没关系，点上方「让模型写」，一句话就能生成一张草稿。
              </p>
            ) : null}
          </div>
        ) : (
          <div role="tabpanel" id="import-pane-ai" aria-labelledby="import-tab-ai">
            <div className="rounded-control border-l-2 border-brand-line bg-brand-soft/50 px-3 py-2 text-caption leading-relaxed text-muted">
              <b className="font-medium text-ink">不用自己写。</b>{' '}
              一句话说清你要它干什么，模型把便签写好放这儿，你看着满意就收下。
            </div>

            <div className="mt-2 flex flex-wrap items-center gap-2">
              <input
                value={idea}
                onChange={(event) => setIdea(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter') void askModel();
                }}
                aria-label="一句话说清你要什么"
                placeholder="把录音转成会议纪要，只留结论和待办"
                className="h-8 min-w-0 flex-1 rounded-control border border-line bg-surface px-2 text-mini text-ink placeholder:text-faint focus:border-brand focus:outline-none"
              />
              <Button
                variant="primary"
                size="sm"
                disabled={!canAsk}
                loading={drafting}
                onClick={() => void askModel()}
                leading={drafting ? undefined : <IconWand size={13} />}
              >
                {drafting ? '正在写…' : preview ? '再写一张' : '让模型写一张'}
              </Button>
            </div>
            <p className="mt-1.5 text-[calc(10.5px*var(--font-scale))] leading-relaxed text-faint">
              比如：把每周材料整理成 600 字周报 / 把表格读成一页结论 / 给会议记录提取待办。
            </p>

            {draftError ? <p className="mt-1.5 text-caption text-danger">{draftError}</p> : null}

            {preview ? (
              <DraftCard preview={preview} importing={importing} onUseDraft={onUseDraft} />
            ) : (
              <div className="mt-3 flex min-h-[160px] flex-col items-center justify-center gap-2 rounded-control border border-dashed border-line bg-surface-soft px-4 py-6 text-center">
                <span className="grid h-10 w-10 place-items-center rounded-control bg-brand-soft text-brand-strong">
                  <IconSparkle size={17} />
                </span>
                <p className="text-mini font-medium text-muted">写好后，草稿会放在这里</p>
                <p className="max-w-[20rem] text-[calc(10.5px*var(--font-scale))] leading-relaxed text-faint">
                  先生成，再决定要不要用；不会直接写进技能列表。
                </p>
              </div>
            )}
          </div>
        )}
      </div>
    </Modal>
  );
}

function GuideStep({
  index,
  title,
  hint,
  children,
}: {
  index: number;
  title: string;
  hint?: string;
  children: ReactNode;
}) {
  return (
    <div className="flex gap-2.5 pb-3 last:pb-0">
      <span className="mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-full bg-brand-soft text-[calc(11px*var(--font-scale))] font-semibold text-brand-strong">
        {index}
      </span>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-baseline gap-x-1 gap-y-0.5">
          <span className="text-mini font-medium text-ink">{title}</span>
          {hint ? (
            <span className="text-[calc(10.5px*var(--font-scale))] text-faint">· {hint}</span>
          ) : null}
        </div>
        <div className="mt-1">{children}</div>
      </div>
    </div>
  );
}

function DraftCard({
  preview,
  importing,
  onUseDraft,
}: {
  preview: SkillDraft;
  importing: boolean;
  onUseDraft?: (draft: SkillDraft) => void;
}) {
  const steps = stepsFromMarkdown(preview.markdown);
  const writer = preview.source === 'model' ? `由 ${preview.model || '模型'} 写` : '本地模板';

  return (
    <div className="mt-2 overflow-hidden rounded-control border border-line bg-surface">
      <div className="flex items-center gap-1.5 border-b border-line px-3 py-2">
        <IconSparkle size={12} className="shrink-0 text-brand" />
        <span className="min-w-0 truncate text-mini font-medium text-ink">
          {preview.title || preview.name}
        </span>
        <span className="shrink-0 rounded-chip bg-brand-soft px-1.5 py-px text-[calc(9.5px*var(--font-scale))] font-medium text-brand-strong">
          草稿
        </span>
        <span className="ml-auto shrink-0 text-[calc(10px*var(--font-scale))] text-faint">
          {writer}
        </span>
      </div>

      <div className="px-3 py-1">
        <DraftRow label="它做什么">{preview.description || '—'}</DraftRow>
        <DraftRow label="什么时候用">{preview.triggers.join('、') || '—'}</DraftRow>
        {steps.length > 0 ? (
          <DraftRow label="怎么做">
            <ol className="space-y-0.5">
              {steps.map((step) => (
                <li key={step}>{step}</li>
              ))}
            </ol>
          </DraftRow>
        ) : null}
      </div>

      <div className="flex items-center gap-2 border-t border-line px-3 py-2">
        <span className="min-w-0 flex-1 text-[calc(10px*var(--font-scale))] leading-relaxed text-faint">
          {preview.note || '导入后还能改名字和内容；不满意可以让它再写一张。'}
        </span>
        <Button
          variant="primary"
          size="sm"
          disabled={importing}
          onClick={() => onUseDraft?.(preview)}
          leading={importing ? <IconSpinner size={12} /> : <IconCheck size={12} />}
        >
          就用这张
        </Button>
      </div>
    </div>
  );
}

function DraftRow({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex gap-2 border-b border-line/70 py-1.5 text-caption leading-relaxed last:border-b-0">
      <span className="w-[4.5rem] shrink-0 text-faint">{label}</span>
      <div className="min-w-0 flex-1 text-ink-soft">{children}</div>
    </div>
  );
}

function Code({ children }: { children: ReactNode }) {
  return <code className="rounded bg-surface-sunken px-1 py-[1px] font-mono">{children}</code>;
}
