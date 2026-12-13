import { useEffect, useRef, useState } from 'react';
import { ApiError } from '../../../shared/lib/api';
import { IconWand } from '../../../shared/ui/Icons';
import { Button, Modal } from '../../../shared/ui/primitives';
import { promptsApi } from '../api/prompts';
import {
  inferStarterDesc,
  inferStarterTitle,
  type StarterPrompt,
} from '../state/starter-prompts';

/**
 * 首页「常用提示词」编辑器。
 *
 * 标题/说明默认跟着提示词走：用户改提示词时自动重命名，手动改过标题后就不再覆盖；
 * 「按内容识别」可以随时把标题和说明拉回自动结果。保存只写本机。
 */
export function StarterPromptEditor({
  starter,
  defaultStarter,
  index,
  onSave,
  onClose,
}: {
  starter: StarterPrompt;
  defaultStarter: StarterPrompt;
  index: number;
  onSave: (next: StarterPrompt) => void;
  onClose: () => void;
}) {
  const [title, setTitle] = useState(starter.title);
  const [desc, setDesc] = useState(starter.desc);
  const [prompt, setPrompt] = useState(starter.prompt);
  const [titleTouched, setTitleTouched] = useState(
    starter.title !== inferStarterTitle(starter.prompt),
  );
  const [descTouched, setDescTouched] = useState(
    starter.desc !== inferStarterDesc(starter.prompt),
  );
  const [aiLoading, setAiLoading] = useState(false);
  const [aiNote, setAiNote] = useState('');
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => () => abortRef.current?.abort(), []);

  const applyInference = () => {
    setTitle(inferStarterTitle(prompt));
    setDesc(inferStarterDesc(prompt));
    setTitleTouched(false);
    setDescTouched(false);
  };

  const assist = async () => {
    if (aiLoading) return;
    const cardTitle = title.trim() || starter.title;
    const seed = [
      `任务：${cardTitle}`,
      `用途：${desc.trim() || '按标题完成这项工作'}`,
      '请把这项任务写成一份可直接交给办公智能体的完整提示词：说清需要哪些输入、要达成什么目标、按什么结构产出、必须遵守哪些约束、最终交付什么。',
      '直接输出提示词正文，不要解释你正在起草提示词，也不要把「卡片」「AI 辅助」这类界面词写进去。',
    ].join('\n');
    const controller = new AbortController();
    abortRef.current = controller;
    setAiLoading(true);
    setAiNote('');
    try {
      const result = await promptsApi.enhance({ text: seed }, controller.signal);
      const next = result.data.text.trim().slice(0, 800);
      if (!next) {
        setAiNote('AI 没有返回可用内容，原文已保留。');
        return;
      }
      setPrompt(next);
      if (!titleTouched) setTitle(inferStarterTitle(next));
      if (!descTouched) setDesc(inferStarterDesc(next));
      setAiNote(
        result.data.note ||
          (result.data.source === 'model'
            ? 'AI 已起草，可直接改；也可以再点一次换个写法。'
            : '已按通用结构补全，可直接改。'),
      );
    } catch (error) {
      if (error instanceof ApiError && error.code === 'ABORTED') return;
      const message = error instanceof ApiError ? error.message : 'AI 辅助撰写失败';
      setAiNote(`${message}，原文已保留。`);
    } finally {
      setAiLoading(false);
      abortRef.current = null;
    }
  };

  const applyDefault = () => {
    setTitle(defaultStarter.title);
    setDesc(defaultStarter.desc);
    setPrompt(defaultStarter.prompt);
    setTitleTouched(false);
    setDescTouched(false);
  };

  const canSave = prompt.trim().length >= 12 && title.trim().length > 0;

  const save = () => {
    const cleanPrompt = prompt.trim();
    onSave({
      ...starter,
      title: title.trim() || inferStarterTitle(cleanPrompt),
      desc: desc.trim() || inferStarterDesc(cleanPrompt),
      prompt: cleanPrompt,
    });
  };

  return (
    <Modal
      title="编辑常用提示词"
      subtitle={`第 ${index + 1} 张卡片 · 点卡片只会填入输入框，不会直接发送`}
      size="md"
      onClose={onClose}
      footer={
        <>
          <Button variant="ghost" size="sm" className="mr-auto" onClick={applyDefault}>
            恢复默认内容
          </Button>
          <Button variant="secondary" size="sm" data-modal-close onClick={onClose}>
            取消
          </Button>
          <Button variant="primary" size="sm" disabled={!canSave} onClick={save}>
            保存
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <div className="rounded-control border border-line bg-surface-soft px-3 py-2 text-caption leading-relaxed text-muted">
          换掉默认的三张卡片：写清你常做的活、想要的结构和产出限制，点卡片时会把完整提示词填进输入框。
        </div>

        <div className="block">
          <span className="flex items-center justify-between gap-3 text-caption font-medium text-ink-soft">
            <span>卡片标题</span>
            <span className="text-[calc(10px*var(--font-scale))] font-normal text-faint">
              {titleTouched ? '手动命名' : '自动识别'}
            </span>
          </span>
          <span className="mt-1.5 flex items-center gap-1.5">
            <input
              aria-label="卡片标题"
              value={title}
              maxLength={24}
              onChange={(event) => {
                setTitle(event.target.value);
                setTitleTouched(true);
              }}
              placeholder="例如：整理成周报"
              className="h-9 min-w-0 flex-1 rounded-control border border-line bg-surface px-2.5 text-mini text-ink outline-none transition-colors placeholder:text-faint focus:border-brand-line"
            />
            <Button variant="secondary" size="sm" className="shrink-0" onClick={applyInference}>
              按内容识别
            </Button>
          </span>
        </div>

        <div className="block">
          <span className="flex items-center justify-between gap-3 text-caption font-medium text-ink-soft">
            <span>完整提示词</span>
            <span className="text-[calc(10px*var(--font-scale))] font-normal tabular-nums text-faint">
              {prompt.length} / 800
            </span>
          </span>
          <textarea
            aria-label="完整提示词"
            value={prompt}
            rows={7}
            maxLength={800}
            onChange={(event) => {
              const next = event.target.value;
              setPrompt(next);
              if (!titleTouched) setTitle(inferStarterTitle(next));
              if (!descTouched) setDesc(inferStarterDesc(next));
            }}
            placeholder="写清素材、目标、输出结构、格式和不能编造的限制……"
            className="mt-1.5 w-full resize-y rounded-control border border-line bg-surface px-2.5 py-2 text-mini leading-relaxed text-ink outline-none transition-colors placeholder:text-faint focus:border-brand-line"
          />
          <span className="mt-1 block text-[calc(10px*var(--font-scale))] leading-relaxed text-faint">
            建议按「输入 → 目标 → 结构 → 约束 → 产出」写；越具体，命中率越高。
          </span>
          <span className="mt-2 flex items-center justify-between gap-3">
            <span className="text-[calc(10px*var(--font-scale))] leading-relaxed text-faint">
              {aiNote || 'AI 会按卡片标题和说明起草，生成后可继续改。'}
            </span>
            <Button
              variant="secondary"
              size="sm"
              loading={aiLoading}
              disabled={!title.trim()}
              leading={<IconWand size={13} />}
              aria-label="AI 辅助撰写"
              onClick={assist}
            >
              {aiLoading ? 'AI 正在写…' : 'AI 辅助撰写'}
            </Button>
          </span>
        </div>

        <label className="block">
          <span className="flex items-center justify-between gap-3 text-caption font-medium text-ink-soft">
            <span>卡片说明</span>
            <span className="text-[calc(10px*var(--font-scale))] font-normal text-faint">
              一句话，显示在标题下
            </span>
          </span>
          <input
            aria-label="卡片说明"
            value={desc}
            maxLength={40}
            onChange={(event) => {
              setDesc(event.target.value);
              setDescTouched(true);
            }}
            placeholder="例如：进展、风险、计划，约 600 字"
            className="mt-1.5 h-9 w-full rounded-control border border-line bg-surface px-2.5 text-mini text-ink outline-none transition-colors placeholder:text-faint focus:border-brand-line"
          />
        </label>
      </div>
    </Modal>
  );
}
