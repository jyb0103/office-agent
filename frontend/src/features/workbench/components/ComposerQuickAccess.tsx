import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { formatCost, formatNumber } from '../../../shared/lib/format';
import { IconChevronRight, IconGauge, IconSparkle } from '../../../shared/ui/Icons';
import { Badge, IconButton } from '../../../shared/ui/primitives';
import { auditApi } from '../../audit';
import type { UsageOut } from '../../../shared/api/types';

/**
 * 输入框工具栏右侧的快捷入口（参照主流 AI 输入框）：
 * - 用量：近 7 天运行/tokens/成本速览，跳转审计用量页
 * - 模型：展示当前模型与引擎，跳转设置页管理
 */
export function ComposerQuickAccess({ model, isMock }: { model: string | null; isMock: boolean }) {
  const [openPanel, setOpenPanel] = useState<'usage' | 'model' | null>(null);
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!openPanel) return;
    const onPointerDown = (event: MouseEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpenPanel(null);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpenPanel(null);
    };
    document.addEventListener('mousedown', onPointerDown, true);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onPointerDown, true);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [openPanel]);

  const panelClass =
    'absolute bottom-full right-0 z-20 mb-1 w-[14.5rem] rounded-control border border-line bg-surface p-2.5 shadow-pop';

  return (
    <div ref={rootRef} className="relative flex items-center">
      <IconButton
        label="当前用量"
        className={`h-7 w-7 ${openPanel === 'usage' ? 'bg-surface-sunken text-ink' : ''}`}
        onClick={() => setOpenPanel((value) => (value === 'usage' ? null : 'usage'))}
      >
        <IconGauge size={15} />
      </IconButton>
      <IconButton
        label="模型选择"
        className={`h-7 w-7 ${openPanel === 'model' ? 'bg-surface-sunken text-ink' : ''}`}
        onClick={() => setOpenPanel((value) => (value === 'model' ? null : 'model'))}
      >
        <IconSparkle size={15} />
      </IconButton>

      {openPanel === 'usage' ? <UsagePanel onNavigate={() => setOpenPanel(null)} /> : null}
      {openPanel === 'model' ? (
        <div className={panelClass}>
          <div className="text-caption font-semibold text-ink">当前模型</div>
          <div className="mt-1 flex items-center gap-1.5">
            <span
              className="min-w-0 flex-1 truncate text-caption text-ink-soft"
              title={model ?? ''}
            >
              {model ?? 'mock-scripted'}
            </span>
            <Badge tone={isMock ? 'brand' : 'ok'}>{isMock ? '本地 mock' : 'real'}</Badge>
          </div>
          <p className="mt-1.5 text-caption text-faint">
            运行使用的模型由「设置」中的模型路由决定。
          </p>
          <Link
            to="/settings"
            onClick={() => setOpenPanel(null)}
            className="mt-1 flex items-center gap-1 text-caption font-medium text-brand-strong hover:underline"
          >
            前往设置管理
            <IconChevronRight size={11} />
          </Link>
        </div>
      ) : null}
    </div>
  );
}

function UsagePanel({ onNavigate }: { onNavigate: () => void }) {
  const [usage, setUsage] = useState<UsageOut | null>(null);
  const [state, setState] = useState<'loading' | 'ready' | 'error'>('loading');

  useEffect(() => {
    const controller = new AbortController();
    auditApi
      .getUsageSummary({ range: '7d', limit: 500 }, controller.signal)
      .then((response) => {
        setUsage(response.data);
        setState('ready');
      })
      .catch(() => {
        if (controller.signal.aborted) return;
        setState('error');
      });
    return () => controller.abort();
  }, []);

  const panelClass =
    'absolute bottom-full right-0 z-20 mb-1 w-[14.5rem] rounded-control border border-line bg-surface p-2.5 shadow-pop';

  return (
    <div className={panelClass}>
      <div className="flex items-center justify-between">
        <span className="text-caption font-semibold text-ink">当前用量</span>
        <span className="text-caption text-faint">近 7 天</span>
      </div>
      {state === 'loading' ? (
        <div className="mt-1.5 text-caption text-faint">加载中…</div>
      ) : state === 'error' ? (
        <div className="mt-1.5 text-caption text-danger">用量加载失败</div>
      ) : usage ? (
        <div className="mt-1.5 space-y-0.5 text-caption text-muted">
          <div className="flex justify-between">
            <span>运行</span>
            <span className="font-medium text-ink-soft">{formatNumber(usage.runs)} 次</span>
          </div>
          <div className="flex justify-between">
            <span>tokens</span>
            <span className="font-medium text-ink-soft">{formatNumber(usage.tokens)}</span>
          </div>
          <div className="flex justify-between">
            <span>成本</span>
            <span className="font-medium text-ink-soft">{formatCost(usage.cost_cny)}</span>
          </div>
        </div>
      ) : null}
      <Link
        to="/audit"
        onClick={onNavigate}
        className="mt-1.5 flex items-center gap-1 border-t border-line pt-1.5 text-caption font-medium text-brand-strong hover:underline"
      >
        查看审计用量
        <IconChevronRight size={11} />
      </Link>
    </div>
  );
}
