import mammoth from 'mammoth';
import { useEffect, useState } from 'react';
import { errorMessage } from '../../../shared/lib/api';
import { saveRemoteFile } from '../../../shared/lib/download';
import { IconDownload, IconExternal, IconFile, IconFolder } from '../../../shared/ui/Icons';
import { Badge, Button, Modal } from '../../../shared/ui/primitives';
import { ARTIFACT_TYPE_LABELS, artifactTypeTone, artifactsApi } from '../api';

type PreviewState = 'loading' | 'ready' | 'error';

/** 预览只需要这几个字段：产物中心（ArtifactOut）与工作台（ArtifactItem）都能直接传。 */
export interface PreviewTarget {
  artifact_id: string;
  filename: string;
  type: string;
  size: number;
}

/** 轻量清洗：去掉 script/iframe/事件属性，防止 docx 内嵌内容执行脚本。 */
function sanitizeHtml(html: string): string {
  return html
    .replace(/<script[\s\S]*?<\/script>/gi, '')
    .replace(/<iframe[\s\S]*?<\/iframe>/gi, '')
    .replace(/\son\w+\s*=\s*("[^"]*"|'[^']*'|[^\s>]+)/gi, '');
}

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

/** 行内 Markdown：粗体 / 行内代码 / 链接。 */
function inlineMarkdown(text: string): string {
  return escapeHtml(text)
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(
      /\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g,
      '<a href="$2" target="_blank" rel="noreferrer">$1</a>',
    );
}

/** 轻量 Markdown → HTML：标题 / 列表 / 代码块，够读文档就行（不引入额外依赖）。 */
function renderMarkdown(text: string): string {
  const lines = text.split('\n');
  const out: string[] = [];
  let inCode = false;
  let inList = false;
  const closeList = () => {
    if (inList) {
      out.push('</ul>');
      inList = false;
    }
  };
  for (const raw of lines) {
    const line = raw.replace(/\s+$/, '');
    if (line.startsWith('```')) {
      closeList();
      out.push(inCode ? '</code></pre>' : '<pre><code>');
      inCode = !inCode;
      continue;
    }
    if (inCode) {
      out.push(`${escapeHtml(line)}\n`);
      continue;
    }
    const trimmed = line.trim();
    if (!trimmed) {
      closeList();
      continue;
    }
    const heading = /^(#{1,4})\s+(.*)$/.exec(trimmed);
    if (heading) {
      closeList();
      const level = Math.min((heading[1] ?? '#').length + 1, 5);
      out.push(`<h${level}>${inlineMarkdown(heading[2] ?? '')}</h${level}>`);
      continue;
    }
    if (/^[-*+]\s+/.test(trimmed)) {
      if (!inList) {
        out.push('<ul>');
        inList = true;
      }
      out.push(`<li>${inlineMarkdown(trimmed.slice(2))}</li>`);
      continue;
    }
    closeList();
    out.push(`<p>${inlineMarkdown(trimmed)}</p>`);
  }
  closeList();
  if (inCode) out.push('</code></pre>');
  return out.join('');
}

/** 预览器认识这些类型 */
const PREVIEWABLE = new Set(['docx', 'xlsx', 'pdf', 'txt', 'md', 'csv', 'html']);

/**
 * 上传进来的素材后端只记成 upload，看不出是 Word 还是 PDF。
 * 卡片上虽然统一显示「上传文件」，预览时按扩展名还原真实类型，别让用户白点一次。
 */
function previewKind(type: string, filename: string): string {
  if (PREVIEWABLE.has(type)) return type;
  const ext = filename.split('.').pop()?.toLowerCase() ?? '';
  return PREVIEWABLE.has(ext) ? ext : 'other';
}

/**
 * 纯文本（txt / csv 单元格）→ 结构化 HTML。
 * 生成出来的文档常用「【小标题】」分节、用「- 」列举：
 * 直接塞进 <pre> 会是一大坨等宽字，看不出层次，这里按结构还原。
 */
function renderTextDoc(text: string): string {
  // 开头这几类行是生成时写入的机器信息，正文从第一个小标题开始才算「内容」
  const META_KEY = /^(生成时间|创建时间|更新时间|模式|来源|会话|运行|任务|作者|模板)[:：]/;
  const lines = text.split(/\r?\n/);
  const out: string[] = [];
  const meta: string[] = [];
  let inList = false;
  let seenHeading = false;

  const closeList = () => {
    if (inList) {
      out.push('</ul>');
      inList = false;
    }
  };
  const flushMeta = () => {
    if (meta.length === 0) return;
    out.push(`<p class="doc-meta">${meta.map((line) => inlineMarkdown(line)).join('<br/>')}</p>`);
    meta.length = 0;
  };

  for (const raw of lines) {
    const line = raw.trim();
    if (!line) {
      closeList();
      continue;
    }
    const heading = /^【(.+)】$/.exec(line) ?? /^#{1,4}\s+(.*)$/.exec(line);
    if (heading) {
      closeList();
      flushMeta();
      seenHeading = true;
      out.push(`<h3>${inlineMarkdown(heading[1] ?? '')}</h3>`);
      continue;
    }
    if (!seenHeading && meta.length < 4 && META_KEY.test(line)) {
      meta.push(line.replace(/\s*\|\s*/g, ' · '));
      continue;
    }
    flushMeta();
    if (/^[-*·•]\s+/.test(line)) {
      if (!inList) {
        out.push('<ul>');
        inList = true;
      }
      out.push(`<li>${inlineMarkdown(line.replace(/^[-*·•]\s+/, ''))}</li>`);
      continue;
    }
    closeList();
    out.push(`<p>${inlineMarkdown(line)}</p>`);
  }
  closeList();
  flushMeta();
  return out.join('');
}

/** CSV → 表格：逗号分隔栏，首行当表头（引号包裹的字段里可以有逗号）。 */
function renderCsv(text: string): string {
  const rows: string[][] = [];
  const lineRe = /(?:^|\n)((?:[^",\n]|"(?:[^"]|"")*")*)/g;
  let match: RegExpExecArray | null;
  while ((match = lineRe.exec(text)) !== null) {
    const line = match[1];
    if (line === undefined || line.trim() === '') continue;
    const cells: string[] = [];
    let cell = '';
    let quoted = false;
    for (let i = 0; i < line.length; i += 1) {
      const char = line[i];
      if (quoted) {
        if (char === '"' && line[i + 1] === '"') {
          cell += '"';
          i += 1;
        } else if (char === '"') {
          quoted = false;
        } else {
          cell += char;
        }
      } else if (char === '"') {
        quoted = true;
      } else if (char === ',') {
        cells.push(cell.trim());
        cell = '';
      } else {
        cell += char;
      }
    }
    cells.push(cell.trim());
    rows.push(cells);
    if (rows.length > 200) break;
  }
  if (rows.length === 0) return '';
  const [head, ...body] = rows;
  const thead = `<thead><tr>${(head ?? []).map((cell) => `<th>${escapeHtml(cell)}</th>`).join('')}</tr></thead>`;
  const tbody = `<tbody>${body
    .map((row) => `<tr>${row.map((cell) => `<td>${escapeHtml(cell)}</td>`).join('')}</tr>`)
    .join('')}</tbody>`;
  return `<table>${thead}${tbody}</table>`;
}

/**
 * 产物预览弹窗：
 * - docx：mammoth 本地转 HTML（保真渲染标题/段落）
 * - md：轻量 Markdown 渲染；txt：识别【小标题】/列表/生成信息后按文档排版
 * - csv：解析成表格（首行当表头），比一串逗号好读
 * - xlsx：后端 openpyxl 读表渲染 HTML 表格（只读前若干行）
 * - pdf：浏览器内置阅读器（iframe 指向下载流，带 `inline=1` 否则会被当附件下载）
 * 另外提供「用系统程序打开」：装了 WPS 就会用 WPS 打开原文件，改完直接存盘。
 */
export function ArtifactPreviewModal({
  artifact,
  onClose,
}: {
  artifact: PreviewTarget;
  onClose: () => void;
}) {
  const [state, setState] = useState<PreviewState>('loading');
  const [html, setHtml] = useState('');
  const [text, setText] = useState('');
  const [message, setMessage] = useState('');
  const [opening, setOpening] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const kind = previewKind(artifact.type, artifact.filename);

  useEffect(() => {
    const controller = new AbortController();
    setState('loading');
    setNotice(null);

    const load = async () => {
      const type = kind;
      try {
        if (type === 'docx') {
          const response = await fetch(artifactsApi.artifactDownloadUrl(artifact.artifact_id), {
            signal: controller.signal,
            cache: 'no-store',
          });
          if (!response.ok) throw new Error(`下载不可用（HTTP ${response.status}）`);
          const arrayBuffer = await response.arrayBuffer();
          const result = await mammoth.convertToHtml({ arrayBuffer });
          setHtml(sanitizeHtml(result.value));
          setState('ready');
          return;
        }
        if (type === 'xlsx') {
          // 表格排版交给后端（openpyxl → HTML 表格），前端只负责注入
          const response = await fetch(artifactsApi.artifactPreviewUrl(artifact.artifact_id), {
            signal: controller.signal,
            cache: 'no-store',
          });
          if (!response.ok) throw new Error(`预览不可用（HTTP ${response.status}）`);
          setHtml(sanitizeHtml(await response.text()));
          setState('ready');
          return;
        }
        if (type === 'md' || type === 'txt' || type === 'csv') {
          const response = await fetch(artifactsApi.artifactDownloadUrl(artifact.artifact_id), {
            signal: controller.signal,
            cache: 'no-store',
          });
          if (!response.ok) throw new Error(`预览不可用（HTTP ${response.status}）`);
          setText((await response.text()).slice(0, 200_000));
          setState('ready');
          return;
        }
        if (type === 'pdf' || type === 'html') {
          // PDF 交给浏览器内置阅读器，比「请下载后查看」有用得多
          setState('ready');
          return;
        }
        setMessage('该类型暂不支持内嵌预览，可以用系统程序打开或下载。');
        setState('ready');
      } catch (error) {
        if (controller.signal.aborted) return;
        setMessage(error instanceof Error ? error.message : '预览失败');
        setState('error');
      }
    };

    void load();
    return () => controller.abort();
    // 只认产物 id 与预览类型：父组件每次渲染都传新对象（内联 { artifact_id, ... }）时，
    // 依赖对象本身会让 effect 反复重跑 → setState('loading') → 再渲染，预览窗就一直频闪。
  }, [artifact.artifact_id, kind]);

  const download = async () => {
    setNotice(null);
    try {
      await saveRemoteFile(
        artifactsApi.artifactDownloadUrl(artifact.artifact_id),
        artifact.filename,
      );
      setNotice('已开始下载，文件在浏览器的下载目录里');
    } catch (error) {
      setNotice(`下载失败：${errorMessage(error)}`);
    }
  };

  const openWithSystem = async () => {
    setOpening(true);
    setNotice(null);
    try {
      const response = await artifactsApi.openArtifact(artifact.artifact_id);
      if (response.data.opened) {
        setNotice('已交给系统默认程序打开（装了 WPS 就会用 WPS）');
      } else {
        setNotice(`打开失败：${response.data.error ?? '未知原因'}`);
      }
    } catch (error) {
      setNotice(`打开失败：${errorMessage(error)}`);
    } finally {
      setOpening(false);
    }
  };

  return (
    <Modal
      title={artifact.filename}
      onClose={onClose}
      size="lg"
      footer={
        <>
          <Badge tone={artifactTypeTone(artifact.type)}>
            {ARTIFACT_TYPE_LABELS[artifact.type] ?? artifact.type}
          </Badge>
          <span className="mr-auto min-w-0 truncate text-caption text-faint">
            {notice ?? '预览在本机完成，不会上传文件内容'}
          </span>
          <Button variant="ghost" size="sm" onClick={onClose}>
            关闭
          </Button>
          <Button
            variant="secondary"
            size="sm"
            loading={opening}
            onClick={() => void openWithSystem()}
            leading={<IconFolder size={13} />}
          >
            用 WPS 打开
          </Button>
          <Button
            variant="primary"
            size="sm"
            onClick={() => void download()}
            leading={<IconDownload size={13} />}
          >
            下载
          </Button>
        </>
      }
    >
      <div className="max-h-[68vh] overflow-y-auto">
        {state === 'loading' ? (
          <div className="flex items-center gap-2 px-1 py-8 text-caption text-muted">
            <IconFile size={14} />
            正在渲染预览…
          </div>
        ) : state === 'error' ? (
          <div className="px-1 py-8 text-center text-caption text-danger">
            {message}
            <div className="mt-2 flex items-center justify-center gap-2">
              <Button
                variant="secondary"
                size="sm"
                onClick={() => void openWithSystem()}
                loading={opening}
                leading={<IconFolder size={12} />}
              >
                用系统程序打开
              </Button>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => void download()}
                leading={<IconExternal size={12} />}
              >
                改为下载
              </Button>
            </div>
          </div>
        ) : kind === 'docx' || kind === 'xlsx' ? (
          <article
            className="prose-docx px-2 text-body leading-relaxed text-ink-soft"
            // 两种来源都是服务端/本地解析器产出且已清洗过脚本与事件属性
            dangerouslySetInnerHTML={{ __html: html }}
          />
        ) : kind === 'md' ? (
          <article
            className="prose-docx px-2 text-body leading-relaxed text-ink-soft"
            dangerouslySetInnerHTML={{ __html: renderMarkdown(text) }}
          />
        ) : kind === 'txt' ? (
          <article
            className="prose-docx px-2 text-body leading-relaxed text-ink-soft"
            dangerouslySetInnerHTML={{ __html: renderTextDoc(text) }}
          />
        ) : kind === 'csv' ? (
          <article
            className="prose-docx overflow-x-auto px-2 text-body leading-relaxed text-ink-soft"
            dangerouslySetInnerHTML={{ __html: renderCsv(text) || renderTextDoc(text) }}
          />
        ) : kind === 'pdf' || kind === 'html' ? (
          <iframe
            // inline=1：下载接口默认是 attachment，iframe 拉它会让浏览器直接下载
            src={artifactsApi.artifactInlineUrl(artifact.artifact_id)}
            title={artifact.filename}
            // html 只是本地文件，别给它同源脚本权限
            sandbox={kind === 'html' ? '' : undefined}
            className="h-[62vh] w-full rounded-control border border-line"
          />
        ) : (
          <div className="px-1 py-8 text-center text-caption text-muted">
            {message}
            <div className="mt-2 flex items-center justify-center gap-2">
              <Button
                variant="secondary"
                size="sm"
                onClick={() => void openWithSystem()}
                loading={opening}
                leading={<IconFolder size={12} />}
              >
                用系统程序打开
              </Button>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => void download()}
                leading={<IconExternal size={12} />}
              >
                下载
              </Button>
            </div>
          </div>
        )}
      </div>
    </Modal>
  );
}
