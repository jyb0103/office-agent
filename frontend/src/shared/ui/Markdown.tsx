import { useMemo, useState } from 'react';
import { errorMessage } from '../lib/api';
import { isRunnableLang, runPythonCode } from '../lib/code-run';
import type { CodeRunResult } from '../lib/code-run';
import { parseInline, parseMarkdown } from '../lib/markdown';
import type { MarkdownBlock } from '../lib/markdown';
import { IconSpinner, IconTerminal } from './Icons';

function Inline({ text, streaming = false }: { text: string; streaming?: boolean }) {
  const tokens = useMemo(() => parseInline(text, streaming), [text, streaming]);
  return (
    <>
      {tokens.map((token, index) => {
        switch (token.type) {
          case 'code':
            return (
              <code
                key={index}
                className="rounded-xs border border-line bg-surface-sunken px-1 py-[1px] font-mono text-[0.92em] text-brand-strong"
              >
                {token.text}
              </code>
            );
          case 'strong':
            return (
              <strong key={index} className="font-semibold text-ink">
                {token.text}
              </strong>
            );
          case 'link':
            return (
              <a
                key={index}
                href={token.href}
                target="_blank"
                rel="noreferrer"
                className="text-brand-strong underline decoration-brand-line underline-offset-2 hover:decoration-brand"
              >
                {token.text}
              </a>
            );
          default:
            return <span key={index}>{token.text}</span>;
        }
      })}
    </>
  );
}

function CodeBlock({
  code,
  lang,
  runnable = false,
}: {
  code: string;
  lang: string;
  /** 只有对话正文给「运行」：工具入参卡里的代码是记录，不该有个会真跑起来的按钮。 */
  runnable?: boolean;
}) {
  const [copied, setCopied] = useState(false);
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<CodeRunResult | null>(null);
  const [failure, setFailure] = useState('');

  const canRun = runnable && isRunnableLang(lang);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false);
    }
  };

  const run = async () => {
    if (running) return;
    setRunning(true);
    setFailure('');
    try {
      const response = await runPythonCode(code);
      setResult(response.data);
    } catch (error) {
      setResult(null);
      setFailure(errorMessage(error));
    } finally {
      setRunning(false);
    }
  };

  const headline = result
    ? result.ok
      ? '运行成功'
      : result.timedOut
        ? '超时中止'
        : '运行失败'
    : '';

  return (
    <div className="my-3 overflow-hidden rounded-control border border-[#1e2a44] bg-[#0d1526]">
      <div className="flex items-center justify-between border-b border-white/10 px-3 py-1.5">
        <span className="font-mono text-caption tracking-wide text-slate-400">
          {lang || 'code'}
        </span>
        <div className="flex items-center gap-1">
          {canRun ? (
            <button
              type="button"
              onClick={() => void run()}
              disabled={running}
              className="flex items-center gap-1 rounded-xs px-1.5 py-0.5 text-caption text-slate-300 transition-colors hover:bg-white/10 hover:text-slate-50 disabled:cursor-default disabled:hover:bg-transparent disabled:text-slate-500"
            >
              {running ? (
                <IconSpinner size={11} />
              ) : (
                <IconTerminal size={11} />
              )}
              {running ? '运行中' : result ? '重跑' : '运行'}
            </button>
          ) : null}
          <button
            type="button"
            onClick={() => void copy()}
            className="rounded-xs px-1.5 py-0.5 text-caption text-slate-400 transition-colors hover:bg-white/10 hover:text-slate-100"
          >
            {copied ? '已复制' : '复制'}
          </button>
        </div>
      </div>
      <pre className="overflow-x-auto px-3 py-2.5 font-mono text-mini leading-relaxed text-slate-100">
        <code>{code}</code>
      </pre>
      {result ? (
        <div className="border-t border-white/10 bg-[#070d18]">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-0.5 px-3 py-1.5 text-caption">
            <span
              className={
                result.ok
                  ? 'text-emerald-400'
                  : result.timedOut
                    ? 'text-amber-400'
                    : 'text-rose-400'
              }
            >
              {headline}
            </span>
            <span className="font-mono text-slate-500">
              退出码 {result.exitCode ?? '—'}
            </span>
            <span className="font-mono text-slate-500">
              {(result.durationMs / 1000).toFixed(2)}s
            </span>
            {result.truncated ? (
              <span className="text-amber-400">输出已截断</span>
            ) : null}
          </div>
          {result.stdout ? (
            <pre className="max-h-64 overflow-auto whitespace-pre-wrap border-t border-white/5 px-3 py-2 font-mono text-mini leading-relaxed text-slate-100">
              {result.stdout}
            </pre>
          ) : null}
          {result.stderr ? (
            <pre className="max-h-40 overflow-auto whitespace-pre-wrap border-t border-white/5 px-3 py-2 font-mono text-mini leading-relaxed text-rose-300/90">
              {result.stderr}
            </pre>
          ) : null}
          {result.ok && !result.stdout && !result.stderr ? (
            <div className="px-3 pb-2 text-caption text-slate-500">
              这段代码没有产生输出。
            </div>
          ) : null}
        </div>
      ) : null}
      {failure ? (
        <div className="border-t border-white/10 bg-[#2a1218] px-3 py-2 text-caption leading-relaxed text-rose-300">
          {failure}
        </div>
      ) : null}
    </div>
  );
}

function Block({
  block,
  reading,
  streaming,
  runnable,
}: {
  block: MarkdownBlock;
  reading: boolean;
  streaming: boolean;
  runnable: boolean;
}) {
  switch (block.type) {
    case 'code':
      return <CodeBlock code={block.code} lang={block.lang} runnable={runnable} />;
    case 'heading': {
      // reading：对话正文专用的一档排版。正文 13.5px 时，标题必须比正文大一档，
      // 否则「标题比正文还小」；行高同时收紧，标题才立得住。
      const className = reading
        ? block.level <= 2
          ? 'mt-4 mb-1.5 text-[calc(17px*0.9*var(--font-scale))] font-semibold leading-[1.5] text-ink'
          : 'mt-3 mb-1 text-[calc(15px*0.9*var(--font-scale))] font-semibold leading-[1.5] text-ink-soft'
        : block.level <= 2
          ? 'mt-3 mb-1 text-regular font-semibold text-ink'
          : 'mt-2 mb-0.5 text-mini font-semibold text-ink-soft';
      return <div className={className}>{block.text}</div>;
    }
    case 'list':
      return block.ordered ? (
        <ol
          className={`${reading ? 'my-2 space-y-1' : 'my-1.5 space-y-0.5'} list-decimal pl-5 text-ink-soft marker:text-faint`}
        >
          {block.items.map((item, index) => (
            <li key={index}>
              <Inline text={item} streaming={streaming} />
            </li>
          ))}
        </ol>
      ) : (
        <ul
          className={`${reading ? 'my-2 space-y-1' : 'my-1.5 space-y-0.5'} list-disc pl-5 text-ink-soft marker:text-faint`}
        >
          {block.items.map((item, index) => (
            <li key={index}>
              <Inline text={item} streaming={streaming} />
            </li>
          ))}
        </ul>
      );
    case 'quote':
      return (
        <blockquote
          className={`${reading ? 'my-3' : 'my-2'} border-l-2 border-brand-line pl-3 text-muted italic`}
        >
          <Inline text={block.text} streaming={streaming} />
        </blockquote>
      );
    case 'divider':
      return <hr className={`${reading ? 'my-4' : 'my-3'} border-line`} />;
    default:
      return (
        <p className="whitespace-pre-wrap">
          <Inline text={block.text} streaming={streaming} />
        </p>
      );
  }
}

export function Markdown({
  text,
  variant = 'default',
  streaming = false,
}: {
  text: string;
  /**
   * default：卡片里的小段说明（工具入参、旁白）；
   * reading：对话里的正式回答——正文 13.5px、行高 1.85、段间距 8px。
   */
  variant?: 'default' | 'reading';
  /** 流式输出：把断在中间的 Markdown 链接先收成纯标题，避免露出原始括号与 URL。 */
  streaming?: boolean;
}) {
  const blocks = useMemo(() => parseMarkdown(text), [text]);
  const reading = variant === 'reading';
  return (
    <div
      className={`${
        reading
          ? 'space-y-2 text-[calc(15px*0.9*var(--font-scale))] leading-[1.85]'
          : 'space-y-1.5 leading-[1.7]'
      } break-words`}
    >
      {blocks.map((block, index) => (
        <Block
          key={index}
          block={block}
          reading={reading}
          streaming={streaming}
          runnable={reading}
        />
      ))}
    </div>
  );
}
