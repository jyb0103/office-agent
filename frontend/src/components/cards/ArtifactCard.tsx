import { useEffect, useRef, useState } from 'react';
import type { ArtifactItem } from '../../state/workbench';
import { formatBytes, formatDateTime } from '../../lib/format';
import { Badge, Button, Card, CardEmpty, CardError, CardLoading } from '../ui/primitives';
import { IconChevronDown, IconDownload, IconExternal, IconFile, IconRefresh } from '../ui/Icons';

const TYPE_LABEL: Record<string, string> = {
  docx: 'DOCX',
  pdf: 'PDF',
  txt: 'TXT',
  upload: '素材',
};

function injectPreviewStyles(frame: HTMLIFrameElement) {
  try {
    const doc = frame.contentDocument;
    if (!doc || doc.getElementById('office-agent-preview-style')) return;
    const style = doc.createElement('style');
    style.id = 'office-agent-preview-style';
    style.textContent = `
      html,body{background:#fff;color:#1f2937}
      body{padding:16px 18px;margin:0;font-family:"PingFang SC","Microsoft YaHei",system-ui,sans-serif;font-size:13px;line-height:1.75}
      h1{font-size:18px;margin:0 0 8px}
      h2{font-size:14px;margin:14px 0 6px}
      p{margin:6px 0} ul,ol{padding-left:18px;margin:6px 0}
      table{border-collapse:collapse;width:100%;font-size:12px}
      th,td{border:1px solid #e5e7eb;padding:5px 8px;text-align:left}
    `;
    doc.head.appendChild(style);
  } catch {
    // 跨域预览（生产环境可能不同源）时无法注入，忽略即可
  }
}

/** 产物卡（计划书 6.2）：HTML 预览 iframe + 下载 + 元数据。 */
export function ArtifactCard({
  artifact,
  onLoadMeta,
  loading = false,
  loadError = null,
}: {
  artifact: ArtifactItem | null;
  onLoadMeta: (artifactId: string) => void;
  loading?: boolean;
  loadError?: string | null;
}) {
  const [previewOpen, setPreviewOpen] = useState(true);
  const [metaOpen, setMetaOpen] = useState(false);
  const [frameState, setFrameState] = useState<'loading' | 'ready' | 'error'>('loading');
  const frameRef = useRef<HTMLIFrameElement>(null);

  const artifactId = artifact?.artifact_id;
  useEffect(() => {
    if (metaOpen && artifactId && artifact?.meta_status === 'idle') {
      onLoadMeta(artifactId);
    }
  }, [metaOpen, artifactId, artifact?.meta_status, onLoadMeta]);

  if (loading) {
    return (
      <Card>
        <CardLoading label="正在准备产物…" rows={3} />
      </Card>
    );
  }

  if (loadError) {
    return (
      <Card>
        <CardError message={loadError} />
      </Card>
    );
  }

  if (!artifact) {
    return (
      <Card>
        <CardEmpty label="暂无产物" hint="文档生成完成后会出现在这里，可预览与下载" />
      </Card>
    );
  }

  const typeLabel = TYPE_LABEL[artifact.type] ?? artifact.type.toUpperCase();
  const downloadable = Boolean(artifact.download_url);

  return (
    <Card>
      <div className="flex items-start gap-2.5 px-4 py-3">
        <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-control bg-brand-soft text-brand">
          <IconFile size={16} />
        </span>
        <div className="min-w-0 flex-1">
          <div className="truncate text-mini font-semibold text-ink" title={artifact.filename}>
            {artifact.filename}
          </div>
          <div className="mt-0.5 flex items-center gap-1.5 text-caption text-faint">
            <Badge tone="brand">{typeLabel}</Badge>
            <span>{formatBytes(artifact.size)}</span>
            <span>·</span>
            <span>{formatDateTime(artifact.created_at)}</span>
          </div>
        </div>
        <button
          type="button"
          aria-label={previewOpen ? '收起预览' : '展开预览'}
          onClick={() => setPreviewOpen((value) => !value)}
          className="mt-0.5 inline-flex h-7 w-7 items-center justify-center rounded-control text-muted hover:bg-surface-sunken hover:text-ink"
        >
          <IconChevronDown size={15} className={previewOpen ? '' : '-rotate-90'} />
        </button>
      </div>

      {previewOpen ? (
        <div className="px-4">
          <div className="relative h-[190px] overflow-hidden rounded-control border border-line bg-white">
            {artifact.preview_url ? (
              <>
                {frameState === 'loading' ? (
                  <div className="absolute inset-0 flex items-center justify-center bg-white">
                    <span className="text-caption text-faint">正在渲染预览…</span>
                  </div>
                ) : null}
                <iframe
                  ref={frameRef}
                  title={`${artifact.filename} 预览`}
                  src={artifact.preview_url}
                  sandbox="allow-same-origin allow-popups"
                  onLoad={() => {
                    setFrameState('ready');
                    if (frameRef.current) injectPreviewStyles(frameRef.current);
                  }}
                  onError={() => setFrameState('error')}
                  className="preview-frame h-full w-full border-0 bg-white"
                />
                {frameState === 'error' ? (
                  <div className="absolute inset-0 flex flex-col items-center justify-center gap-1 bg-white px-4 text-center">
                    <span className="text-caption text-danger">预览渲染失败</span>
                    <span className="text-caption text-faint">可直接下载后查看</span>
                  </div>
                ) : null}
              </>
            ) : (
              <div className="flex h-full flex-col items-center justify-center gap-1 px-4 text-center">
                <span className="text-caption text-muted">该产物不支持在线预览</span>
                <span className="text-caption text-faint">请下载后查看</span>
              </div>
            )}
          </div>
        </div>
      ) : null}

      <div className="flex items-center gap-2 px-4 py-3">
        <a
          href={downloadable ? artifact.download_url : undefined}
          download={artifact.filename}
          className={`inline-flex h-8 items-center justify-center gap-1.5 rounded-control border border-transparent bg-brand px-3 text-mini font-medium text-white shadow-card transition-colors hover:bg-brand-strong ${
            downloadable ? '' : 'pointer-events-none opacity-50'
          }`}
          aria-disabled={!downloadable}
        >
          <IconDownload size={14} />
          下载
        </a>
        {artifact.preview_url ? (
          <a
            href={artifact.preview_url}
            target="_blank"
            rel="noreferrer"
            className="inline-flex h-8 items-center justify-center gap-1.5 rounded-control border border-line bg-surface px-2.5 text-mini font-medium text-ink-soft transition-colors hover:bg-surface-sunken"
          >
            <IconExternal size={13} />
            新窗口
          </a>
        ) : null}
        <Button
          variant="ghost"
          size="sm"
          className="ml-auto"
          onClick={() => setMetaOpen((value) => !value)}
          trailing={<IconChevronDown size={13} className={metaOpen ? 'rotate-180' : ''} />}
        >
          元数据
        </Button>
      </div>

      {metaOpen ? (
        <div className="border-t border-line px-4 py-2.5">
          {artifact.meta_status === 'loading' ? (
            <div className="flex items-center gap-1.5 text-caption text-muted">
              <IconRefresh size={12} className="animate-spin" />
              正在读取元数据…
            </div>
          ) : artifact.meta_status === 'error' ? (
            <div className="flex items-center gap-2 text-caption text-danger">
              <span>{artifact.meta_error ?? '元数据读取失败'}</span>
              <button
                type="button"
                className="font-medium underline"
                onClick={() => onLoadMeta(artifact.artifact_id)}
              >
                重试
              </button>
            </div>
          ) : (
            <dl className="grid grid-cols-[64px_1fr] gap-x-2 gap-y-1 text-caption">
              <dt className="text-faint">产物 ID</dt>
              <dd className="truncate font-mono text-ink-soft">{artifact.artifact_id}</dd>
              <dt className="text-faint">类型</dt>
              <dd className="text-ink-soft">{typeLabel}</dd>
              <dt className="text-faint">大小</dt>
              <dd className="text-ink-soft">{formatBytes(artifact.size)}</dd>
              {artifact.meta?.created_at ? (
                <>
                  <dt className="text-faint">创建时间</dt>
                  <dd className="text-ink-soft">{formatDateTime(artifact.meta.created_at)}</dd>
                </>
              ) : null}
              {artifact.meta?.sha256 ? (
                <>
                  <dt className="text-faint">sha256</dt>
                  <dd className="truncate font-mono text-ink-soft" title={artifact.meta.sha256}>
                    {artifact.meta.sha256}
                  </dd>
                </>
              ) : null}
            </dl>
          )}
        </div>
      ) : null}
    </Card>
  );
}
