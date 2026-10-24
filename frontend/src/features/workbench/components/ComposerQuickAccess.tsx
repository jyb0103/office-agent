import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { errorMessage } from '../../../shared/lib/api';
import { formatCost, formatNumber } from '../../../shared/lib/format';
import { IconCheck, IconChevronRight, IconGauge, IconSparkle } from '../../../shared/ui/Icons';
import { Badge, IconButton } from '../../../shared/ui/primitives';
import { auditApi } from '../../audit';
import { settingsApi } from '../../settings';
import type { UsageOut } from '../../../shared/api/types';
import type { ModelOut } from '../../settings';

/**
 * 输入框工具栏右侧的快捷入口（参照主流 AI 输入框）：
 * - 用量：近 7 天运行/tokens/成本速览，跳转审计用量页
 * - 模型：列出全部供应商模型（含未配置 Key 的），当前模型打勾、已配置的标注，
 *   点已配置的模型即切换（写回设置，下一次运行生效）
 */
export function ComposerQuickAccess({
  model,
  isMock,
  onModelChanged,
}: {
  model: string | null;
  isMock: boolean;
  /** 切换模型后通知外层刷新健康检查（顶栏 model 展示） */
  onModelChanged?: () => void;
}) {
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
        <ModelPanel
          current={model ?? (isMock ? 'mock-scripted' : null)}
          isMock={isMock}
          onNavigate={() => setOpenPanel(null)}
          onChanged={onModelChanged}
        />
      ) : null}
    </div>
  );
}

const PANEL =
  'absolute bottom-full right-0 z-30 mb-1.5 rounded-xl border border-line bg-surface shadow-pop';

type LoadState = 'loading' | 'ready' | 'error';

function ModelPanel({
  current,
  isMock,
  onNavigate,
  onChanged,
}: {
  current: string | null;
  isMock: boolean;
  onNavigate: () => void;
  onChanged?: () => void;
}) {
  const [models, setModels] = useState<ModelOut[]>([]);
  const [state, setState] = useState<LoadState>('loading');
  const [busy, setBusy] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    settingsApi
      .listModels(controller.signal)
      .then((response) => {
        setModels(response.data.models);
        setState('ready');
      })
      .catch(() => {
        if (controller.signal.aborted) return;
        setState('error');
      });
    return () => controller.abort();
  }, []);

  const choose = async (model: ModelOut) => {
    if (!model.configured) {
      setMessage(`${model.provider} 还没配置 Key：到设置页粘贴后即可切换`);
      return;
    }
    setBusy(model.id);
    setMessage(null);
    try {
      await settingsApi.updateSettings({
        model_provider: model.provider,
        model_name: model.model,
      });
      setMessage(`已切换到 ${model.model}，下一次运行生效`);
      onChanged?.();
    } catch (error) {
      setMessage(errorMessage(error));
    } finally {
      setBusy(null);
    }
  };

  const configuredCount = models.filter((model) => model.configured).length;

  return (
    <div className={`${PANEL} w-[21rem] p-2`}>
      <div className="flex items-center gap-1.5 px-1 pb-1.5">
        <span className="text-mini font-semibold text-ink">模型</span>
        <span className="text-caption text-faint">
          {state === 'ready' ? `${configuredCount} 个已配置 / 共 ${models.length} 个` : '读取中…'}
        </span>
        {isMock ? (
          <Badge tone="brand" className="ml-auto">
            本地 mock
          </Badge>
        ) : null}
      </div>

      <div className="max-h-[16rem] overflow-y-auto overscroll-contain">
        {state === 'loading' ? (
          <div className="px-1.5 py-2 text-caption text-faint">加载模型列表…</div>
        ) : state === 'error' ? (
          <div className="px-1.5 py-2 text-caption text-danger">
            模型列表读取失败，可到设置页查看
          </div>
        ) : models.length === 0 ? (
          <div className="px-1.5 py-2 text-caption text-faint">后端未返回模型</div>
        ) : (
          models.map((model) => {
            const selected = current === model.model;
            const disabled = !model.configured || busy !== null;
            return (
              <button
                key={model.id}
                type="button"
                disabled={disabled}
                onClick={() => void choose(model)}
                aria-pressed={selected}
                className={`flex w-full items-center gap-2 rounded-lg px-2 py-1 text-left transition-colors ${
                  selected ? 'bg-brand-soft' : 'hover:bg-surface-hover'
                } ${disabled ? 'cursor-not-allowed' : ''}`}
              >
                <span
                  className={`min-w-0 shrink truncate text-mini font-medium ${
                    model.configured ? 'text-ink' : 'text-muted'
                  }`}
                >
                  {model.model}
                </span>
                <span className="shrink-0 text-caption text-faint">{model.provider}</span>
                <span className="ml-auto inline-flex shrink-0 items-center gap-1">
                  {busy === model.id ? (
                    <span className="text-caption text-faint">切换中…</span>
                  ) : selected ? (
                    <IconCheck size={12} className="text-brand" />
                  ) : null}
                  {model.configured ? (
                    <Badge tone="ok">已配置</Badge>
                  ) : (
                    <Badge tone="neutral">未配置</Badge>
                  )}
                </span>
              </button>
            );
          })
        )}
      </div>

      {message ? (
        <p className="mt-1 rounded-lg bg-surface-soft px-2 py-1 text-caption text-muted">
          {message}
        </p>
      ) : null}

      <div className="mt-1 flex items-center justify-between gap-2 border-t border-line pt-1.5">
        <span className="min-w-0 truncate px-1 text-caption text-faint">
          切换后作用于下一次运行
        </span>
        <Link
          to="/settings"
          onClick={onNavigate}
          className="flex items-center gap-0.5 text-caption font-medium text-brand-strong hover:underline"
        >
          前往设置管理
          <IconChevronRight size={11} />
        </Link>
      </div>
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

  return (
    <div className={`${PANEL} w-[14.5rem] p-2.5`}>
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
