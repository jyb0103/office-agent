import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { errorMessage } from '../../../shared/lib/api';
import { IconCheck, IconChevronDown, IconChevronRight, IconSparkle } from '../../../shared/ui/Icons';
import { Badge } from '../../../shared/ui/primitives';
import { settingsApi } from '../../settings';
import type { ModelOut } from '../../settings';

/**
 * 输入框工具栏的「模型」控件组（第六十轮合并）。
 *
 * 收起时直接写着当前模型名；展开后是模型列表 + 推理强度，
 * 切模型仍走 PATCH /settings（下一次运行生效）。原来的「近 7 天用量」
 * 已按用户要求撤掉，用量统一到审计页看，面板只留「这次怎么跑」。
 */
export function ComposerQuickAccess({
  model,
  isMock,
  blocked = false,
  onModelChanged,
}: {
  model: string | null;
  isMock: boolean;
  /**
   * 一个能用的模型都没有（真实引擎下没 Key）：胶囊直接写「未配置模型」，
   * 不能再显示后端兜底的 mock-scripted——看着像选好了模型，实际发不出去。
   */
  blocked?: boolean;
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

  const label = blocked ? '未配置模型' : (model ?? (isMock ? '本地 mock' : '选择模型'));

  return (
    <div ref={rootRef} className="relative flex items-center">
      <button
        type="button"
        aria-label="模型与用量"
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
        className={`wb-model-chip flex h-7 max-w-[10rem] items-center gap-1 rounded-full border px-2 text-caption transition-colors ${
          blocked
            ? 'border-warn-line bg-warn-soft text-warn'
            : open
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
          // blocked 时不能拿 mock-scripted 充当选中项：那一行不在列表里，
          // 却会让某个「同名」模型被错误高亮成「当前」
          current={blocked ? null : (model ?? (isMock ? 'mock-scripted' : null))}
          isMock={isMock}
          onNavigate={() => setOpen(false)}
          onChanged={onModelChanged}
        />
      ) : null}
    </div>
  );
}

/** 推理强度：四个档位，默认低。存本机偏好，不改后端设置。 */
type ReasoningEffort = 'low' | 'medium' | 'high' | 'max';

const REASONING_EFFORT_KEY = 'oa:reasoning-effort';

const REASONING_EFFORTS: { key: ReasoningEffort; label: string; note: string }[] = [
  { key: 'low', label: '低', note: '默认' },
  { key: 'medium', label: '中', note: '更稳' },
  { key: 'high', label: '高', note: '更细' },
  { key: 'max', label: '极高', note: '最细' },
];

function readReasoningEffort(): ReasoningEffort {
  try {
    const saved = window.localStorage.getItem(REASONING_EFFORT_KEY);
    if (saved === 'medium' || saved === 'high' || saved === 'max') return saved;
  } catch {
    // 隐私模式 / 禁用 localStorage：退回默认，不影响面板使用
  }
  return 'low';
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
  /** 刚切过去的模型：先本地记下，绿色「当前」立刻挪过去，不等外层健康检查回来 */
  const [picked, setPicked] = useState<string | null>(null);
  const active = picked ?? current;
  const [effort, setEffort] = useState<ReasoningEffort>(readReasoningEffort);
  const activeEffort = REASONING_EFFORTS.find((item) => item.key === effort)!;

  const chooseEffort = (next: ReasoningEffort) => {
    setEffort(next);
    try {
      window.localStorage.setItem(REASONING_EFFORT_KEY, next);
    } catch {
      // 存不下也不影响本次选择
    }
  };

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
      setPicked(model.model);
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
        {state === 'ready' ? (
          <span className="min-w-0 truncate text-caption">
            {/* 配好的数量标绿：跟列表里的绿点、「可用」是同一套信号色 */}
            <span className={configuredCount > 0 ? 'font-medium text-ok' : 'text-muted'}>
              {configuredCount} 个已配置
            </span>
            <span className="text-muted"> / 共 {models.length} 个</span>
          </span>
        ) : (
          <span className="min-w-0 truncate text-caption text-muted">读取中…</span>
        )}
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
          <>
            {/* 一家都没配好：先说清「为什么点不了」，别让用户对着满屏灰行猜 */}
            {configuredCount === 0 ? (
              <p
                className={`mb-1.5 rounded-control border border-warn-line bg-warn-soft px-2 py-1.5 text-caption text-warn ${PAD}`}
              >
                还没有配好的模型：到设置页给任意一家添加 Key 后即可选择并发送
              </p>
            ) : null}
            {models.map((model) => {
              const selected = active === model.model;
              const disabled = !model.configured || busy !== null;
              return (
                <button
                  key={model.id}
                  type="button"
                  disabled={disabled}
                  onClick={() => void choose(model)}
                  aria-pressed={selected}
                  className={`relative flex w-full items-center gap-2 rounded-control py-1.5 pr-2 pl-2.5 text-left transition-colors ${
                    selected
                      ? // 当前用的这个：底色比其它行深一档，再加一圈描边和左侧竖条，
                        // 扫一眼就知道「现在跑的是它」，不用去读右边的小字
                        'bg-brand-soft-strong ring-1 ring-brand-line ring-inset'
                      : model.configured
                        ? 'hover:bg-surface-hover'
                        : ''
                  } ${disabled ? 'cursor-not-allowed' : ''}`}
                >
                  {selected ? (
                    <span
                      aria-hidden
                      className="absolute inset-y-1.5 left-0 w-[2px] rounded-full bg-brand"
                    />
                  ) : null}
                  {/* 绿点 = 已经配好 Key、能直接切；灰点 = 还差 Key */}
                  <span
                    aria-hidden
                    className={`h-1.5 w-1.5 shrink-0 rounded-full ${
                      model.configured ? 'bg-ok' : 'bg-line-strong'
                    }`}
                  />
                  <span
                    className={`min-w-0 shrink truncate text-mini ${
                      selected
                        ? 'font-semibold text-brand-strong'
                        : model.configured
                          ? 'font-medium text-ink'
                          : 'text-muted'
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
                        <IconCheck size={12} className="text-brand-strong" />
                        <span className="text-caption font-semibold text-brand-strong">当前</span>
                      </>
                    ) : model.configured ? (
                      // 配好的写成绿色：一眼分辨「能切的」和「还差 Key 的」，
                      // 空白会让「这一行到底能不能点」变成猜谜
                      <span className="text-caption font-medium text-ok">可用</span>
                    ) : (
                      <span className="text-caption text-faint">未配置</span>
                    )}
                  </span>
                </button>
              );
            })}
          </>
        )}
      </div>

      {message ? <p className={`pb-1 text-caption text-muted ${PAD}`}>{message}</p> : null}

      {/* 推理强度：占掉原「近 7 天用量」的位置。四个档位一行排开，
          默认低；选择写本机 localStorage，下一次打开面板仍然是这一档。 */}
      <section aria-label="推理强度" className={`border-t border-line py-2.5 ${PAD}`}>
        <div className="flex items-center gap-1.5">
          <IconSparkle size={12} className="shrink-0 text-muted" />
          <span className="text-caption font-medium text-ink-soft">推理强度</span>
          <span className="ml-auto shrink-0 text-caption text-faint">
            {effort === 'low' ? '默认低' : `当前 ${activeEffort.label}`}
          </span>
        </div>
        <div
          role="radiogroup"
          aria-label="推理强度"
          className="mt-1.5 grid grid-cols-4 gap-1 rounded-control bg-surface-soft p-0.5"
        >
          {REASONING_EFFORTS.map((item) => {
            const on = effort === item.key;
            return (
              <button
                key={item.key}
                type="button"
                role="radio"
                aria-checked={on}
                onClick={() => chooseEffort(item.key)}
                className={`flex h-6 items-center justify-center rounded-[6px] text-caption font-medium transition-colors ${
                  on
                    ? 'bg-surface text-brand-strong shadow-card'
                    : 'text-muted hover:bg-surface/60 hover:text-ink'
                }`}
              >
                {item.label}
              </button>
            );
          })}
        </div>
        <p className="mt-1.5 text-[calc(10px*var(--font-scale))] text-faint">
          偏好保存在本机，暂未接入模型调用
        </p>
      </section>

      <footer
        className={`flex items-center justify-between gap-2 border-t border-line py-2 ${PAD}`}
      >
        <span className="min-w-0 truncate text-caption text-faint">模型切换作用于下一次运行</span>
        <Link
          to="/settings"
          viewTransition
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

