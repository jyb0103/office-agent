import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { errorMessage } from '../../../shared/lib/api';
import { formatCost, formatNumber } from '../../../shared/lib/format';
import {
  IconCheck,
  IconChevronDown,
  IconChevronRight,
  IconGauge,
  IconSparkle,
} from '../../../shared/ui/Icons';
import { Badge } from '../../../shared/ui/primitives';
import { auditApi } from '../../audit';
import { settingsApi } from '../../settings';
import type { UsageOut } from '../../../shared/api/types';
import type { ModelOut } from '../../settings';

/**
 * 输入框工具栏的「模型」控件组（第六十轮合并）。
 *
 * 以前这里是两个并排的图标按钮：一个「用量」、一个「模型」——都是和「这次用哪个模型、
 * 花了多少」有关的信息，却分成两个浮层，用户得记住哪个图标是哪个。现在收成一个胶囊：
 * 收起时直接写着当前模型名，展开后上半是模型列表、下半是近 7 天用量，一处看完。
 *
 * 只做信息归并，不改行为：切换仍走 PATCH /settings（下一次运行生效），用量仍走审计接口。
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
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: MouseEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', onPointerDown, true);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onPointerDown, true);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [open]);

  const label = model ?? (isMock ? '本地 mock' : '选择模型');

  return (
    <div ref={rootRef} className="relative flex items-center">
      <button
        type="button"
        aria-label="模型与用量"
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
        className={`flex h-7 max-w-[10rem] items-center gap-1 rounded-full border px-2 text-caption transition-colors ${
          open
            ? 'border-brand-line bg-brand-soft text-brand-strong'
            : 'border-line bg-surface text-ink-soft hover:border-line-strong hover:bg-surface-hover hover:text-ink'
        }`}
      >
        <IconSparkle size={13} className="shrink-0 text-brand" />
        {/* 窄屏写「模型」，宽屏写具体型号：再长也不该把发送键挤到第二行 */}
        <span className="font-medium sm:hidden">模型</span>
        <span className="hidden min-w-0 truncate font-medium sm:inline">{label}</span>
        <IconChevronDown
          size={12}
          className={`shrink-0 text-muted transition-transform duration-150 ${open ? 'rotate-180' : ''}`}
        />
      </button>

      {open ? (
        <ModelPanel
          current={model ?? (isMock ? 'mock-scripted' : null)}
          isMock={isMock}
          onNavigate={() => setOpen(false)}
          onChanged={onModelChanged}
        />
      ) : null}
    </div>
  );
}

const PANEL =
  // 窄屏把面板挂到触发点的中线上，不再死贴右边缘：触发按钮在手机上离右边缘很远，
  // 右对齐会让 21rem 的面板整块往左溢出屏幕（实测 390 宽时左边被切掉 86px）。
  'absolute bottom-full right-0 z-30 mb-2 w-[21rem] max-w-[calc(100vw-2rem)] overflow-hidden rounded-card border border-line bg-surface shadow-pop max-sm:right-auto max-sm:left-1/2 max-sm:-translate-x-1/2';

type LoadState = 'loading' | 'ready' | 'error';

/** 列表行与用量块共用的内边距：左右 12px，跟面板标题对齐 */
const PAD = 'px-3';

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
    <div role="dialog" aria-label="模型与用量" className={PANEL}>
      <header className={`flex items-center gap-1.5 border-b border-line py-2.5 ${PAD}`}>
        <span className="text-mini font-semibold text-ink">模型</span>
        <span className="min-w-0 truncate text-caption text-muted">
          {state === 'ready' ? `${configuredCount} 个已配置 / 共 ${models.length} 个` : '读取中…'}
        </span>
        {isMock ? (
          <Badge tone="brand" className="ml-auto shrink-0">
            本地 mock
          </Badge>
        ) : null}
      </header>

      <div className="max-h-[15rem] overflow-y-auto overscroll-contain p-1.5">
        {state === 'loading' ? (
          <p className={`py-3 text-caption text-muted ${PAD}`}>加载模型列表…</p>
        ) : state === 'error' ? (
          <p className={`py-3 text-caption text-danger ${PAD}`}>模型列表读取失败，可到设置页查看</p>
        ) : models.length === 0 ? (
          <p className={`py-3 text-caption text-muted ${PAD}`}>后端未返回模型</p>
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
                className={`flex w-full items-center gap-2 rounded-control px-2 py-1.5 text-left transition-colors ${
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
                <span className="shrink-0 text-caption text-muted">{model.provider}</span>
                <span className="ml-auto flex shrink-0 items-center gap-1">
                  {busy === model.id ? (
                    <span className="text-caption text-muted">切换中…</span>
                  ) : selected ? (
                    <>
                      <IconCheck size={12} className="text-brand" />
                      <span className="text-caption font-medium text-brand">当前</span>
                    </>
                  ) : (
                    // 每一行右边都有交代：能切的写「可用」，缺 Key 的写「未配置」，
                    // 空白会让「这一行到底能不能点」变成猜谜
                    <span className="text-caption text-faint">
                      {model.configured ? '可用' : '未配置'}
                    </span>
                  )}
                </span>
              </button>
            );
          })
        )}
      </div>

      {message ? <p className={`pb-1 text-caption text-muted ${PAD}`}>{message}</p> : null}

      <UsageSummary onNavigate={onNavigate} />

      <footer
        className={`flex items-center justify-between gap-2 border-t border-line py-2 ${PAD}`}
      >
        <span className="min-w-0 truncate text-caption text-faint">切换后作用于下一次运行</span>
        <Link
          to="/settings"
          onClick={onNavigate}
          className="flex shrink-0 items-center gap-0.5 text-caption font-medium text-brand-strong hover:underline"
        >
          前往设置管理
          <IconChevronRight size={11} />
        </Link>
      </footer>
    </div>
  );
}

/** 近 7 天用量：并进模型面板，省掉工具栏上另一个图标入口 */
function UsageSummary({ onNavigate }: { onNavigate: () => void }) {
  const [usage, setUsage] = useState<UsageOut | null>(null);
  const [state, setState] = useState<LoadState>('loading');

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
    <section aria-label="近 7 天用量" className={`border-t border-line py-2.5 ${PAD}`}>
      <div className="flex items-center gap-1.5">
        <IconGauge size={12} className="shrink-0 text-muted" />
        <span className="text-caption font-medium text-ink-soft">近 7 天用量</span>
        {state === 'error' ? <span className="text-caption text-danger">加载失败</span> : null}
        <Link
          to="/audit"
          onClick={onNavigate}
          className="ml-auto flex shrink-0 items-center gap-0.5 text-caption text-muted transition-colors hover:text-ink"
        >
          明细
          <IconChevronRight size={11} />
        </Link>
      </div>
      {state === 'ready' && usage ? (
        <dl className="mt-1.5 grid grid-cols-3 gap-2">
          {[
            { key: 'runs', label: '运行', value: `${formatNumber(usage.runs)} 次` },
            { key: 'tokens', label: 'tokens', value: formatNumber(usage.tokens) },
            { key: 'cost', label: '成本', value: formatCost(usage.cost_cny) },
          ].map((item) => (
            <div key={item.key} className="min-w-0">
              <dt className="text-caption text-muted">{item.label}</dt>
              <dd className="truncate text-mini font-medium tabular-nums text-ink">{item.value}</dd>
            </div>
          ))}
        </dl>
      ) : (
        <p className="mt-1 text-caption text-muted">{state === 'error' ? '—' : '读取中…'}</p>
      )}
    </section>
  );
}
