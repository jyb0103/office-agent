import mammoth from 'mammoth';
import { useEffect, useState } from 'react';
import { IconDownload, IconExternal, IconFile } from '../../../shared/ui/Icons';
import { Badge, Button, Modal } from '../../../shared/ui/primitives';
import { ARTIFACT_TYPE_LABELS, artifactTypeTone, artifactsApi } from '../api';
import type { ArtifactItem } from '../../../shared/types/view';

type PreviewState = 'loading' | 'ready' | 'error';

/** 轻量清洗：去掉 script/iframe/事件属性，防止 docx 内嵌内容执行脚本。 */
function sanitizeHtml(html: string): string {
  return html
    .replace(/<script[\s\S]*?<\/script>/gi, '')
    .replace(/<iframe[\s\S]*?<\/iframe>/gi, '')
    .replace(/\son\w+\s*=\s*("[^"]*"|'[^']*'|[^\s>]+)/gi, '');
}

/**
 * 产物预览弹窗：
 * - docx：mammoth 本地转 HTML 高质量渲染（无需外部服务）
 * - md / txt / csv：直接拉取文本预览
 * - pdf / xlsx：引导下载（浏览器内嵌渲染成本高）
 */
export function ArtifactPreviewModal({
  artifact,
  onClose,
}: {
  artifact: ArtifactItem;
  onClose: () => void;
}) {
  const [state, setState] = useState<PreviewState>('loading');
  const [html, setHtml] = useState('');
  const [text, setText] = useState('');
  const [message, setMessage] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    setState('loading');

    const load = async () => {
      try {
        if (artifact.type === 'docx') {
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
        if (artifact.type === 'md' || artifact.type === 'txt' || artifact.type === 'csv') {
          const response = await fetch(artifactsApi.artifactDownloadUrl(artifact.artifact_id), {
            signal: controller.signal,
            cache: 'no-store',
          });
          if (!response.ok) throw new Error(`预览不可用（HTTP ${response.status}）`);
          setText((await response.text()).slice(0, 20_000));
          setState('ready');
          return;
        }
        if (artifact.type === 'pdf') {
          setMessage('PDF 暂不支持内嵌预览，请下载后查看。');
        } else if (artifact.type === 'xlsx') {
          setMessage('Excel 表格暂不支持内嵌预览，请下载后查看。');
        } else {
          setMessage('该类型暂不支持内嵌预览，请下载后查看。');
        }
        setState('ready');
      } catch (error) {
        if (controller.signal.aborted) return;
        setMessage(error instanceof Error ? error.message : '预览失败');
        setState('error');
      }
    };

    void load();
    return () => controller.abort();
  }, [artifact]);

  const download = () =>
    window.open(artifactsApi.artifactDownloadUrl(artifact.artifact_id), '_blank', 'noopener');

  return (
    <Modal
      title={artifact.filename}
      onClose={onClose}
      footer={
        <>
          <Badge tone={artifactTypeTone(artifact.type)}>
            {ARTIFACT_TYPE_LABELS[artifact.type] ?? artifact.type}
          </Badge>
          <span className="mr-auto text-caption text-faint">本地渲染，不上传文件内容</span>
          <Button variant="ghost" size="sm" onClick={onClose}>
            关闭
          </Button>
          <Button
            variant="primary"
            size="sm"
            onClick={download}
            leading={<IconDownload size={13} />}
          >
            下载
          </Button>
        </>
      }
    >
      <div className="max-h-[60vh] overflow-y-auto">
        {state === 'loading' ? (
          <div className="flex items-center gap-2 px-1 py-8 text-caption text-muted">
            <IconFile size={14} />
            正在渲染预览…
          </div>
        ) : state === 'error' ? (
          <div className="px-1 py-8 text-center text-caption text-danger">
            {message}
            <div className="mt-2">
              <Button
                variant="secondary"
                size="sm"
                onClick={download}
                leading={<IconExternal size={12} />}
              >
                改为下载
              </Button>
            </div>
          </div>
        ) : artifact.type === 'docx' ? (
          <article
            className="prose-docx px-1 text-mini leading-relaxed text-ink-soft"
            dangerouslySetInnerHTML={{ __html: html }}
          />
        ) : artifact.type === 'md' || artifact.type === 'txt' || artifact.type === 'csv' ? (
          <pre className="whitespace-pre-wrap break-words rounded-control border border-line bg-surface-soft px-3 py-2.5 font-mono text-caption leading-relaxed text-ink-soft">
            {text}
          </pre>
        ) : (
          <div className="px-1 py-8 text-center text-caption text-muted">{message}</div>
        )}
      </div>
    </Modal>
  );
}
