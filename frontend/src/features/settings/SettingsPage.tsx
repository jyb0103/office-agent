import { useCallback, useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { providerLabel } from '../../shared/config/providers';
import { errorMessage } from '../../shared/lib/api';
import {
  FONT_FAMILIES,
  FONT_SCALE_DEFAULT,
  FONT_SCALE_MAX,
  FONT_SCALE_MIN,
  UI_SCALE_DEFAULT,
  UI_SCALE_MAX,
  UI_SCALE_MIN,
  WEIGHT_DEFAULT,
  WEIGHT_MAX,
  WEIGHT_MIN,
  resetAppearance,
  setFontFamily,
  setFontScale,
  setFontWeight,
  setTheme,
  setUiScale,
  useFontFamily,
  useFontScale,
  useFontWeight,
  useTheme,
  useUiScale,
} from '../../shared/lib/theme';
import {
  THINKING_VIEW_OPTIONS,
  setThinkingView,
  useThinkingView,
} from '../../shared/lib/thinking-pref';
import {
  IconBook,
  IconCheck,
  IconChevronRight,
  IconFolder,
  IconInfo,
  IconMoon,
  IconRefresh,
  IconSparkle,
  IconSun,
} from '../../shared/ui/Icons';
import { PageShell } from '../../shared/ui/PageShell';
import { Badge, Button, Card, CardError, CardLoading } from '../../shared/ui/primitives';
import { Select } from '../../shared/ui/Select';
import {
  KNOWLEDGE_PACKS,
  KNOWLEDGE_TOTAL_PACKS,
  KNOWLEDGE_TOTAL_RESOURCES,
} from '../knowledge';
import { settingsApi } from './api';
import { DirPickerModal } from './components/DirPickerModal';
import { EndpointModal } from './components/EndpointModal';
import { KeyRefModal } from './components/KeyRefModal';
import { ModelListCard } from './components/ModelListCard';
import {
  ScaleSlider,
  SettingRow,
  SettingSection,
  ThemeSwitch,
  Toggle,
} from './components/SettingRows';
import {
  applyEngineSwitch,
  applyMockModeSwitch,
  engineSwitchNote,
  isSettingsDirty,
  toSettingsForm,
  validateSettings,
} from './form';
import { maskedKey } from './keys';
import type { ModelOut, SettingsOut, StorageKind, StoragePathsOut } from './api';
import type { FormState } from './form';
import type { HealthOut, SettingsUpdateIn } from '../../shared/api/types';

type SectionKey = 'model' | 'appearance' | 'data' | 'knowledge' | 'about';

const SECTIONS: {
  group: string;
  items: { key: SectionKey; label: string; icon: typeof IconSparkle }[];
}[] = [
  {
    group: '功能',
    items: [{ key: 'model', label: '模型与运行', icon: IconSparkle }],
  },
  {
    group: '偏好',
    items: [{ key: 'appearance', label: '外观', icon: IconSun }],
  },
  {
    group: '数据与安全',
    items: [
      { key: 'data', label: '数据与路径', icon: IconFolder },
      { key: 'knowledge', label: '知识库来源', icon: IconBook },
      { key: 'about', label: '关于', icon: IconInfo },
    ],
  },
];

const ENGINE_OPTIONS = [
  { value: 'real', label: '真实模型' },
  { value: 'mock', label: '演示模式（不联网）' },
  { value: 'deepagents', label: '规划模式（实验中）' },
];

/**
 * 设置页控件统一外观：边框收到 45% 透明、底色一层浅灰，圆角 10px。
 *
 * 描边一柔，整页就不再像「一张张带框的卡片拼起来」；悬停时只把边框提到 70%，
 * 变化很轻，不会跳。数字框的底色只由外层容器画一次——数字和单位共用同一块底，
 * 不再是「左边灰、右边白」两个色块（2026-12-07 用户点名的问题）。
 */
const textInput =
  'h-8 w-full rounded-control border border-line/45 bg-surface-soft px-2.5 text-mini text-ink placeholder:text-faint transition-colors hover:border-line/70 focus:border-brand focus:outline-none';

/**
 * 带单位的数字框：边框画在外层，数字和单位共用一条完整的控件宽度。
 *
 * 之前是「80px 输入框 + 外面再摆单位」，右边缘只对齐了自己，和上下
 * 那些 15rem 的输入框参差不齐；单位单独漂在右边，也说不清属于哪个框。
 */
function UnitInput({
  label,
  value,
  unit,
  inputMode,
  onChange,
}: {
  label: string;
  value: string;
  unit: string;
  inputMode: 'decimal' | 'numeric';
  onChange: (next: string) => void;
}) {
  return (
    <div className="flex h-8 w-full items-center overflow-hidden rounded-control border border-line/45 bg-surface-soft transition-colors hover:border-line/70 focus-within:border-brand">
      <input
        value={value}
        onChange={(event) => onChange(event.target.value)}
        aria-label={label}
        inputMode={inputMode}
        className="h-full min-w-0 flex-1 bg-transparent px-2.5 text-right text-mini text-ink focus:outline-none"
      />
      {/* 单位不另铺底色：整格是一块底，数字和「秒 / MB」只是同一块底上的两段文字 */}
      <span className="shrink-0 pr-2.5 pl-1 text-caption text-faint">{unit}</span>
    </div>
  );
}

/** 设置中心：模型与运行、外观、数据路径、关于。 */
export function SettingsPage() {
  const [settings, setSettings] = useState<SettingsOut | null>(null);
  const [models, setModels] = useState<ModelOut[]>([]);
  const [health, setHealth] = useState<HealthOut | null>(null);
  const [form, setForm] = useState<FormState | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [savedAt, setSavedAt] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [testing, setTesting] = useState<string | null>(null);
  const [testResult, setTestResult] = useState<Record<string, string>>({});
  const [keyModalProvider, setKeyModalProvider] = useState<ModelOut | null>(null);
  const [keySaving, setKeySaving] = useState(false);
  const [keyError, setKeyError] = useState<string | null>(null);
  const [keyNotice, setKeyNotice] = useState<string | null>(null);
  const [disconnecting, setDisconnecting] = useState<string | null>(null);
  // 接口地址是模型能否使用的另一半（有的供应商没有公共默认地址，得自己填）
  const [endpointModel, setEndpointModel] = useState<ModelOut | null>(null);
  const [endpointSaving, setEndpointSaving] = useState(false);
  const [endpointError, setEndpointError] = useState<string | null>(null);
  const [section, setSection] = useState<SectionKey>('model');
  const [storage, setStorage] = useState<StoragePathsOut | null>(null);
  const [revealing, setRevealing] = useState<StorageKind | null>(null);
  const [storageNotice, setStorageNotice] = useState<string | null>(null);
  // 目录可改：pickingDir 指向正在用选择器换位置的目录
  const [pickingDir, setPickingDir] = useState<StorageKind | null>(null);
  const [savingDir, setSavingDir] = useState(false);
  const theme = useTheme();
  const uiScale = useUiScale();
  const fontScale = useFontScale();
  const fontWeight = useFontWeight();
  const fontFamily = useFontFamily();
  const thinkingView = useThinkingView();
  const navigate = useNavigate();

  const load = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    const [settingsResult, modelsResult, healthResult, storageResult] = await Promise.allSettled([
      settingsApi.getSettings(),
      settingsApi.listModels(),
      settingsApi.health(),
      // 设置页只需要目录路径，不展示文件数：跳过对产物大目录的递归统计，避免拖慢首屏。
      settingsApi.getStoragePaths(undefined, false),
    ]);
    if (settingsResult.status === 'rejected') {
      setLoadError(errorMessage(settingsResult.reason));
      setLoading(false);
      return;
    }
    setSettings(settingsResult.value.data);
    setForm(toSettingsForm(settingsResult.value.data));
    setModels(modelsResult.status === 'fulfilled' ? modelsResult.value.data.models : []);
    setHealth(healthResult.status === 'fulfilled' ? healthResult.value.data : null);
    setStorage(storageResult.status === 'fulfilled' ? storageResult.value.data : null);
    setLoading(false);
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  // 保存 / 断开 Key / 改目录的结果提示统一挂 2 秒自动消失（2026-12-18 用户要求）：
  // 以前 savedAt 只设不清，绿色横幅会一直挂在设置页顶部。
  useEffect(() => {
    if (!savedAt) return;
    const timer = window.setTimeout(() => setSavedAt(null), 2000);
    return () => window.clearTimeout(timer);
  }, [savedAt]);

  useEffect(() => {
    if (!saveError) return;
    const timer = window.setTimeout(() => setSaveError(null), 2000);
    return () => window.clearTimeout(timer);
  }, [saveError]);

  useEffect(() => {
    if (!keyNotice) return;
    const timer = window.setTimeout(() => setKeyNotice(null), 2000);
    return () => window.clearTimeout(timer);
  }, [keyNotice]);

  useEffect(() => {
    if (!storageNotice) return;
    const timer = window.setTimeout(() => setStorageNotice(null), 2000);
    return () => window.clearTimeout(timer);
  }, [storageNotice]);

  const dirty = useMemo(
    () => (settings && form ? isSettingsDirty(settings, form) : false),
    [form, settings],
  );

  // 保存的值 ≠ 实际生效的值：没配 Key、探测失败时后端会兜底到演示模式。
  // 这行说明就是为了让两处（这里和顶栏徽标）不再各说各话。
  const savedEngine = settings?.engine ?? null;
  const effectiveEngine = health?.engine_effective ?? null;
  const engineMismatch = Boolean(effectiveEngine && savedEngine && effectiveEngine !== savedEngine);
  const engineNote = engineSwitchNote({
    ready: Boolean(health),
    saved: savedEngine,
    effective: effectiveEngine,
    reason: health?.engine_reason ?? '',
    formEngine: form?.engine ?? null,
  });

  const update = <K extends keyof FormState>(key: K, value: FormState[K]) => {
    setForm((current) => {
      if (!current) return current;
      // 「执行引擎」和「演示模式」是同一个开关：改一个必须带上另一个，
      // 否则保存后 DB 里会留下 engine=real + mock_mode=true 这种矛盾组合。
      if (key === 'engine') return applyEngineSwitch(current, value as FormState['engine']);
      if (key === 'mockMode') return applyMockModeSwitch(current, Boolean(value));
      return { ...current, [key]: value };
    });
    setSaveError(null);
    setSavedAt(null);
  };

  /** 打开存储目录：后端会真的唤起系统文件管理器，失败时把原因显式告诉用户。 */
  const revealDir = async (kind: StorageKind) => {
    setRevealing(kind);
    setStorageNotice(null);
    try {
      const response = await settingsApi.revealStorage(kind);
      if (response.data.opened) {
        setStorageNotice(`已在文件管理器中打开：${response.data.path}`);
        setStorage((current) =>
          current
            ? { ...current, [kind]: { ...current[kind], path: response.data.path } }
            : current,
        );
      } else {
        setStorageNotice(
          `打开失败：${response.data.error ?? '未知原因'}（路径：${response.data.path}）`,
        );
      }
    } catch (error) {
      setStorageNotice(`打开目录失败：${errorMessage(error)}`);
    } finally {
      setRevealing(null);
    }
  };

  /** 保存新的存储目录：改完只影响之后写入的文件，已有文件不动。 */
  const saveDir = async (kind: StorageKind, next: string | null) => {
    setSavingDir(true);
    setStorageNotice(null);
    try {
      const response = await settingsApi.setStoragePath(kind, next || null);
      if (!response.data.ok) {
        setStorageNotice(`目录修改失败：${response.data.error ?? '未知原因'}`);
        return;
      }
      setStorage((current) =>
        current
          ? {
              ...current,
              [kind]: {
                path: response.data.path,
                exists: response.data.exists ?? true,
                files: response.data.files ?? 0,
              },
            }
          : current,
      );
      setPickingDir(null);
      setStorageNotice(
        `已保存目录：${response.data.path}（之后生成的文件会存到这里，已有文件不移动）`,
      );
    } catch (error) {
      setStorageNotice(`目录修改失败：${errorMessage(error)}`);
    } finally {
      setSavingDir(false);
    }
  };

  const save = async () => {
    if (!form) return;
    const errors = validateSettings(form);
    setFieldErrors(errors);
    if (Object.keys(errors).length > 0) return;
    setSaving(true);
    setSaveError(null);
    setSavedAt(null);
    const patch: SettingsUpdateIn = {
      engine: form.engine,
      model_provider: form.provider,
      model_name: form.modelName,
      mock_mode: form.mockMode,
      model_timeout_seconds: Number(form.modelTimeout),
      approval_timeout_seconds: Number(form.approvalTimeout),
      approval_rules: form.approvalRules,
      max_upload_mb: Number(form.maxUploadMb),
      fallback_chain: form.fallbackChain
        .split(',')
        .map((item) => item.trim())
        .filter(Boolean),
    };
    try {
      const response = await settingsApi.updateSettings(patch);
      setSettings(response.data);
      setForm(toSettingsForm(response.data));
      setSavedAt(new Date().toLocaleTimeString('zh-CN', { hour12: false }));
    } catch (error) {
      setSaveError(errorMessage(error));
    } finally {
      setSaving(false);
    }
  };

  const testConnection = async (model: ModelOut) => {
    setTesting(model.id);
    const result = await settingsApi.testModel(model.id);
    setTestResult((current) => ({
      ...current,
      [model.id]: `${result.ok ? '✓ ' : result.unavailable ? 'ⓘ ' : '✗ '}${result.message}${
        result.latency_ms != null ? `（${result.latency_ms}ms）` : ''
      }`,
    }));
    setTesting(null);
    // 探测通过说明这套配置此刻真能用：顺手把 /health 的降级结论刷新掉。
    // 否则「测试连接」显示正常、上面那行却还写着「API Key 无效或已失效」，
    // 用户只会以为新 Key 又白换了（换 Key 后最常撞到的就是这个）。
    if (result.ok) {
      const [healthResult, modelsResult] = await Promise.allSettled([
        settingsApi.health(),
        settingsApi.listModels(),
      ]);
      if (healthResult.status === 'fulfilled') setHealth(healthResult.value.data);
      if (modelsResult.status === 'fulfilled') setModels(modelsResult.value.data.models);
    }
  };

  /** 保存从供应商开放平台获取的 Key：落本地 .env，接口只回掩码。 */
  const saveKey = async (model: ModelOut, apiKey: string, envName: string) => {
    setKeySaving(true);
    setKeyError(null);
    try {
      await settingsApi.saveModelKey(model.id, { api_key: apiKey, env_name: envName });
      const [modelsResult, healthResult] = await Promise.allSettled([
        settingsApi.listModels(),
        settingsApi.health(),
      ]);
      if (modelsResult.status === 'fulfilled') setModels(modelsResult.value.data.models);
      // 后端保存 Key 时会把「上次探测失败」的降级结论作废，这里同步刷一次，
      // 免得上面那行还写着旧 Key 的「API Key 无效或已失效」。
      if (healthResult.status === 'fulfilled') setHealth(healthResult.value.data);
      setKeyModalProvider(null);
      setKeyNotice(
        `已保存 ${providerLabel(model.provider)} Key（${maskedKey(apiKey)}），点「测试连接」确认一次就能用了`,
      );
    } catch (error) {
      setKeyError(errorMessage(error));
    } finally {
      setKeySaving(false);
    }
  };

  /**
   * 断开这家的 Key：进程 env、Settings、本地 .env 三处同清。
   * 项目要分享 / 部署给别人前用它止损——Key 留在 .env 里会跟着数据目录一起被拷走。
   */
  const disconnectKey = async (model: ModelOut) => {
    const label = providerLabel(model.provider);
    const active = (settings?.model_provider ?? '') === model.provider;
    if (
      !window.confirm(
        `断开 ${label} 的 Key？\n\n断开后本机（含 .env 文件）不再保存这把 Key，${label} 的模型立即不可用${
          active ? '，当前会话也将无法发送新任务' : ''
        }。接口地址与模型名会保留，重新粘贴 Key 即可再接上。`,
      )
    ) {
      return;
    }
    setDisconnecting(model.id);
    setKeyNotice(null);
    try {
      const response = await settingsApi.removeModelKey(model.id);
      const [modelsResult, healthResult, settingsResult] = await Promise.allSettled([
        settingsApi.listModels(),
        settingsApi.health(),
        settingsApi.getSettings(),
      ]);
      if (modelsResult.status === 'fulfilled') setModels(modelsResult.value.data.models);
      if (healthResult.status === 'fulfilled') setHealth(healthResult.value.data);
      if (settingsResult.status === 'fulfilled') {
        setSettings(settingsResult.value.data);
        setForm(toSettingsForm(settingsResult.value.data));
      }
      setKeyNotice(
        response.data.persisted
          ? `已断开 ${label} 的 Key（本机 .env 已清除）`
          : `已断开 ${label} 的 Key，但 .env 删行失败：请手动打开 .env 删掉对应那一行，否则 Key 仍会随文件分发`,
      );
    } catch (error) {
      setKeyNotice(`断开失败：${errorMessage(error)}`);
    } finally {
      setDisconnecting(null);
    }
  };

  /**
   * 保存接口地址与模型名（只登记地址，不碰 Key）。
   * 存完立刻重拉列表：同一行的「已配置 / 未配置」与接口地址要马上跟着变。
   */
  const saveEndpoint = async (model: ModelOut, baseUrl: string, modelName: string) => {
    setEndpointSaving(true);
    setEndpointError(null);
    try {
      // 带上已登记的 id：改模型名时也更新同一条记录，而不是又建一条新的
      const registeredId =
        typeof model.extra?.registered_id === 'string' ? model.extra.registered_id : model.id;
      await settingsApi.upsertModel({
        id: registeredId,
        provider: model.provider,
        model: modelName || model.model,
        api_key_ref: model.api_key_ref,
        base_url: baseUrl,
      });
      const response = await settingsApi.listModels();
      setModels(response.data.models);
      setEndpointModel(null);
      setKeyNotice(`已保存 ${providerLabel(model.provider)} 的接口地址，先点「测试连接」验证一下`);
    } catch (error) {
      setEndpointError(errorMessage(error));
    } finally {
      setEndpointSaving(false);
    }
  };

  /** 左栏每项右侧的一句话状态：不点进去也知道当前是什么。 */
  const navStatus = (key: SectionKey): string => {
    switch (key) {
      case 'model': {
        // 左栏宽度有限，只露模型后缀（deepseek-flash → flash），避免把标题挤成省略号
        const name = form?.modelName ?? '';
        return name.includes('-') ? name.split('-').slice(1).join('-') : name;
      }
      case 'appearance':
        return theme === 'dark' ? '深色' : '浅色';
      case 'data': {
        const path = storage?.artifacts.path ?? settings?.artifact_dir ?? '';
        const drive = path.match(/^[A-Za-z]:/)?.[0];
        return drive ? `${drive.toUpperCase()}\\` : '本机';
      }
      case 'knowledge':
        return `${KNOWLEDGE_TOTAL_PACKS} 包`;
      case 'about':
        return health?.version ?? '';
      default:
        return '';
    }
  };

  const providerOptions = [
    ...new Set([...models.map((model) => model.provider), form?.provider ?? 'mock']),
  ].map((provider) => ({ value: provider, label: providerLabel(provider) }));

  /** 知识库总来源条数：只用来在「知识库来源」里报个数，不参与任何写入。 */
  const knowledgeSourceCount = KNOWLEDGE_PACKS.reduce(
    (total, pack) => total + pack.sources.length,
    0,
  );

  const noticeClass =
    'inline-flex w-fit max-w-full items-start gap-1.5 rounded-chip border px-2.5 py-1 text-caption leading-snug';
  const statusBanner = (() => {
    if (saveError) {
      return (
        <div role="alert" className={`${noticeClass} border-danger-line bg-danger-soft text-danger`}>
          {saveError}
        </div>
      );
    }
    if (savedAt) {
      return (
        <div role="status" className={`${noticeClass} border-ok-line bg-ok-soft text-ok`}>
          <IconCheck size={12} className="mt-[2px] shrink-0" />
          <span>设置已保存并生效（{savedAt}）</span>
        </div>
      );
    }
    if (dirty) {
      return (
        <div className={`${noticeClass} border-brand-line bg-brand-soft text-brand-strong`}>
          有未保存的修改：点右上角「保存设置」后生效
        </div>
      );
    }
    return null;
  })();

  /** 一行存储目录：点路径直接在资源管理器里打开，右侧按钮开目录选择器，不用手打路径。 */
  const renderDirRow = (kind: StorageKind, title: string, description: string, current: string) => (
    <SettingRow title={title} description={description} stacked>
      <div className="flex flex-wrap items-center gap-1.5">
        <button
          type="button"
          onClick={() => void revealDir(kind)}
          title="在资源管理器中打开这个文件夹"
          className="group flex min-w-0 flex-1 items-center gap-1.5 rounded-chip bg-surface-soft px-2 py-1 text-left transition-colors hover:bg-surface-hover"
        >
          <IconFolder size={12} className="shrink-0 text-muted group-hover:text-brand" />
          <span className="min-w-0 truncate font-mono text-mini text-ink-soft">{current}</span>
          <span className="ml-auto shrink-0 text-caption text-faint group-hover:text-brand">
            {revealing === kind ? '打开中…' : '打开文件夹'}
          </span>
        </button>
        <Button
          variant="secondary"
          size="sm"
          loading={savingDir && pickingDir === kind}
          onClick={() => setPickingDir(kind)}
          leading={<IconFolder size={13} />}
        >
          更改位置
        </Button>
        <Button variant="ghost" size="sm" onClick={() => void saveDir(kind, null)}>
          恢复默认
        </Button>
      </div>
    </SettingRow>
  );

  return (
    <PageShell
      title="设置"
      description="模型与外观；保存后立即生效。"
      className="st-canvas"
      actions={
        <>
          <Button
            variant="secondary"
            size="sm"
            aria-label="刷新"
            title="刷新"
            onClick={() => void load()}
            leading={<IconRefresh size={13} />}
          >
            {/* R132：<640 顶栏动作只留图标，375 下不再撑出横向滚动 */}
            <span className="max-sm:hidden">刷新</span>
          </Button>
          <Button
            variant="primary"
            size="sm"
            aria-label="保存设置"
            title="保存设置"
            onClick={() => void save()}
            disabled={!form || saving}
            loading={saving}
            leading={!saving ? <IconCheck size={13} /> : undefined}
          >
            <span className="max-sm:hidden">保存设置</span>
          </Button>
        </>
      }
    >
      {loading ? (
        <Card>
          <CardLoading label="正在读取设置…" rows={4} />
        </Card>
      ) : loadError ? (
        <Card>
          <CardError message={loadError} onRetry={() => void load()} />
        </Card>
      ) : !form ? null : (
        <div className="grid gap-4 lg:grid-cols-[11.5rem_minmax(0,1fr)]">
          {/* 左侧分区导航（桌面）；窄屏退化为一行可横滑的 pill */}
          <nav
            aria-label="设置分区"
            className="flex snap-x gap-1 overflow-x-auto pb-1 lg:sticky lg:top-0 lg:block lg:h-fit lg:space-y-3 lg:overflow-visible lg:pb-0"
          >
            {SECTIONS.map((group) => (
              <div key={group.group} className="contents lg:block lg:space-y-0.5">
                <div className="hidden px-3 pt-1 pb-1 text-caption font-semibold tracking-wide text-faint lg:block">
                  {group.group}
                </div>
                {group.items.map((item) => {
                  const Icon = item.icon;
                  const active = section === item.key;
                  return (
                    <button
                      key={item.key}
                      type="button"
                      aria-current={active ? 'page' : undefined}
                      onClick={() => setSection(item.key)}
                      className={`flex shrink-0 snap-start items-center gap-2 rounded-full px-3 py-2 text-regular transition-colors ${
                        active
                          ? 'bg-brand-soft font-medium text-brand-strong'
                          : 'text-muted hover:bg-surface-hover hover:text-ink'
                      }`}
                    >
                      <Icon size={15} className="shrink-0" />
                      <span className="min-w-0 flex-1 truncate">{item.label}</span>
                      {/* 状态只在桌面端露出来：一眼知道当前是什么，不用点进去才发现 */}
                      {navStatus(item.key) ? (
                        <span
                          className={`hidden shrink-0 font-mono text-[calc(10px*var(--font-scale))] lg:inline ${
                            active ? 'text-brand/75' : 'text-faint'
                          }`}
                        >
                          {navStatus(item.key)}
                        </span>
                      ) : null}
                    </button>
                  );
                })}
              </div>
            ))}
            {/* 桌面端左栏底部的小状态卡：删掉「审批与授权」后补一块轻量概览，
                不点进各分区也能看到当前引擎 / 模型与审计入口。 */}
            <div className="hidden rounded-panel border border-line/70 bg-surface-soft p-3 lg:block">
              <div className="flex items-center justify-between gap-2">
                <span className="text-caption font-semibold text-ink-soft">运行状态</span>
                <span
                  className={`inline-flex items-center gap-1 text-caption ${
                    form.mockMode ? 'text-warn' : 'text-ok'
                  }`}
                >
                  <span
                    className={`h-1.5 w-1.5 rounded-full ${
                      form.mockMode ? 'bg-warn' : 'bg-ok'
                    }`}
                  />
                  {form.mockMode ? '演示模式' : '真实模型'}
                </span>
              </div>
              <div className="mt-2 space-y-1 text-caption">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-faint">引擎</span>
                  <span className="truncate font-mono text-ink-soft">
                    {health?.engine_effective ?? '—'}
                  </span>
                </div>
                <div className="flex items-center justify-between gap-2">
                  <span className="text-faint">模型</span>
                  <span className="max-w-[7.5rem] truncate font-mono text-ink-soft" title={form.modelName}>
                    {form.modelName || '—'}
                  </span>
                </div>
              </div>
              <button
                type="button"
                onClick={() => navigate('/audit')}
                className="mt-2 inline-flex items-center gap-1 text-caption text-brand transition-colors hover:text-brand-strong"
              >
                查看审计用量
                <IconChevronRight size={11} />
              </button>
            </div>
          </nav>

          <div className="min-w-0 space-y-3">
            {statusBanner}

            {section === 'model' ? (
              <div className="oa-glass overflow-hidden rounded-panel border border-line/60 bg-surface shadow-card">
                <SettingSection
                  flush
                  title="模型与运行"
                  description="决定下一次运行用哪个引擎与模型。"
                  action={
                    <Badge tone={form.mockMode ? 'warn' : 'ok'}>
                      {form.mockMode ? '演示模式' : '真实模型'}
                    </Badge>
                  }
                >
                  <SettingRow
                    title="执行引擎"
                    description="真实：调用已配置模型；演示：本地预置流程"
                    error={fieldErrors.engine}
                  >
                    <div className="w-full">
                      <Select
                        value={form.engine}
                        options={ENGINE_OPTIONS}
                        onChange={(next) => update('engine', next as FormState['engine'])}
                        ariaLabel="执行引擎"
                        variant="soft"
                        className="w-full"
                      />
                      {/* 保存 ≠ 生效：没 Key、探测失败时后端会兜底到 mock。
                          不把这件事写在这儿，用户只能从顶栏徽标反推，还以为设置没生效。 */}
                      {engineNote ? (
                        <p
                          className={`mt-1 text-caption ${engineMismatch ? 'text-warn' : 'text-faint'}`}
                        >
                          {engineNote}
                        </p>
                      ) : null}
                    </div>
                  </SettingRow>

                  <SettingRow
                    title="模型供应商"
                    description="自带与已登记供应商，未配置 Key 会标出"
                    error={fieldErrors.provider}
                  >
                    <Select
                      value={form.provider}
                      options={providerOptions}
                      onChange={(next) => update('provider', next)}
                      ariaLabel="模型供应商"
                      variant="soft"
                      className="w-full"
                    />
                  </SettingRow>

                  <SettingRow
                    title="模型名"
                    description="供应商侧的模型标识，例如 deepseek-chat"
                    error={fieldErrors.modelName}
                  >
                    <input
                      value={form.modelName}
                      onChange={(event) => update('modelName', event.target.value)}
                      aria-label="模型名"
                      className={textInput}
                    />
                  </SettingRow>

                  <SettingRow
                    title="模型超时"
                    description="单次模型请求的等待上限（秒）"
                    error={fieldErrors.modelTimeout}
                  >
                    <UnitInput
                      label="模型超时"
                      value={form.modelTimeout}
                      unit="秒"
                      inputMode="decimal"
                      onChange={(next) => update('modelTimeout', next)}
                    />
                  </SettingRow>

                  <SettingRow
                    title="上传上限"
                    description="单个素材文件的大小上限"
                    error={fieldErrors.maxUploadMb}
                  >
                    <UnitInput
                      label="上传上限"
                      value={form.maxUploadMb}
                      unit="MB"
                      inputMode="numeric"
                      onChange={(next) => update('maxUploadMb', next)}
                    />
                  </SettingRow>

                  <SettingRow
                    title="模型降级链"
                    description="按优先级排列，用逗号分隔；前一个不可用时顺延"
                    error={fieldErrors.fallbackChain}
                    stacked
                  >
                    {/* 只占它需要的那段宽度：通栏 1160px 里放一串模型名，
                        右边空出一条长边框，纯属浪费横向空间 */}
                    <div className="w-full max-w-[26rem]">
                      <input
                        value={form.fallbackChain}
                        onChange={(event) => update('fallbackChain', event.target.value)}
                        aria-label="模型降级链"
                        className={`${textInput} font-mono`}
                      />
                    </div>
                  </SettingRow>

                  <SettingRow
                    title="演示模式"
                    description="本地演示，不调用真实模型、不产生费用"
                  >
                    <Toggle
                      checked={form.mockMode}
                      onChange={(next) => update('mockMode', next)}
                      label="演示模式"
                    />
                  </SettingRow>
                </SettingSection>

                <ModelListCard
                  flush
                  models={models}
                  activeProvider={settings?.model_provider ?? null}
                  testing={testing}
                  testResult={testResult}
                  keyNotice={keyNotice}
                  onTest={(model) => void testConnection(model)}
                  onAddKey={setKeyModalProvider}
                  onDisconnect={(model) => void disconnectKey(model)}
                  disconnecting={disconnecting}
                  onEditEndpoint={(model) => {
                    setEndpointError(null);
                    setEndpointModel(model);
                  }}
                />

                <SettingSection flush title="安全提示">
                  <p className="px-5 py-2.5 text-caption leading-relaxed text-muted">
                    完整 API Key 不显示、不经过浏览器；仅存本机，保存后立即生效。
                  </p>
                </SettingSection>
              </div>
            ) : null}

            {section === 'knowledge' ? (
              <SettingSection
                title="知识库来源"
                description="随版本内置，只读。"
                action={<Badge tone="neutral">只读</Badge>}
              >
                <SettingRow
                  title="知识包"
                  description="按领域整理的办公知识单元，附可下载资料与来源"
                >
                  <span className="tabular-nums text-caption text-ink-soft">
                    {KNOWLEDGE_TOTAL_PACKS} 个包 · {KNOWLEDGE_TOTAL_RESOURCES} 份资料
                  </span>
                </SettingRow>
                <SettingRow
                  title="参考来源"
                  description="只收打开即正文的页面；需登录或只到栏目首页的不收"
                >
                  <span className="tabular-nums text-caption text-ink-soft">
                    {knowledgeSourceCount} 条
                  </span>
                </SettingRow>
                <SettingRow title="浏览与检索" description="按领域翻，或直接搜关键词">
                  <Button variant="secondary" size="sm" onClick={() => navigate('/knowledge')}>
                    打开知识库
                  </Button>
                </SettingRow>
              </SettingSection>
            ) : null}

            {section === 'appearance' ? (
              <SettingSection title="外观" description="只影响当前浏览器。">
                <SettingRow
                  title="思考过程"
                  description="调整思考过程、计划与工具调用的显示程度"
                  controlWidth="w-[13rem]"
                >
                  <Select
                    value={thinkingView}
                    options={THINKING_VIEW_OPTIONS.map((item) => ({
                      value: item.value,
                      label: item.label,
                      note: item.value === thinkingView ? '当前' : undefined,
                    }))}
                    onChange={(next) => setThinkingView(next)}
                    ariaLabel="思考过程显示"
                    variant="soft"
                    className="w-full"
                    hint={THINKING_VIEW_OPTIONS.find((item) => item.value === thinkingView)?.note}
                  />
                </SettingRow>
                <SettingRow
                  title="主题"
                  description="默认深色，浅色适合投屏"
                >
                  <ThemeSwitch
                    value={theme}
                    onChange={(next) => setTheme(next)}
                    lightIcon={<IconSun size={13} />}
                    darkIcon={<IconMoon size={13} />}
                  />
                </SettingRow>

                <SettingRow
                  title="界面缩放"
                  description={`工作台整体视觉密度，当前 ${uiScale}%${uiScale === UI_SCALE_DEFAULT ? '（适中）' : ''}`}
                  controlWidth="w-[16rem]"
                >
                  <ScaleSlider
                    value={uiScale}
                    min={UI_SCALE_MIN}
                    max={UI_SCALE_MAX}
                    step={1}
                    onChange={setUiScale}
                    label="界面缩放"
                    valueText={`${uiScale}%`}
                    ticks={[
                      { label: '紧凑', value: UI_SCALE_MIN },
                      { label: '适中', value: UI_SCALE_DEFAULT },
                      { label: '宽松', value: UI_SCALE_MAX },
                    ]}
                  />
                </SettingRow>

                <SettingRow
                  title="字体大小"
                  description={`只缩放文字，当前 ${fontScale}%`}
                  controlWidth="w-[16rem]"
                >
                  <ScaleSlider
                    value={fontScale}
                    min={FONT_SCALE_MIN}
                    max={FONT_SCALE_MAX}
                    step={5}
                    onChange={setFontScale}
                    label="字体大小"
                    valueText={`${fontScale}%`}
                    ticks={[
                      { label: '小', value: FONT_SCALE_MIN },
                      { label: '默认', value: FONT_SCALE_DEFAULT },
                      { label: '大', value: FONT_SCALE_MAX },
                    ]}
                  />
                </SettingRow>

                <SettingRow
                  title="字体粗细"
                  description={`正文字重，当前 ${fontWeight}`}
                  controlWidth="w-[16rem]"
                >
                  <ScaleSlider
                    value={fontWeight}
                    min={WEIGHT_MIN}
                    max={WEIGHT_MAX}
                    step={50}
                    onChange={setFontWeight}
                    label="字体粗细"
                    valueText={
                      fontWeight <= 350
                        ? '细'
                        : fontWeight >= 550
                          ? '粗'
                          : fontWeight >= 450
                            ? '偏粗'
                            : '常规'
                    }
                    ticks={[
                      { label: '细', value: WEIGHT_MIN },
                      { label: '常规', value: WEIGHT_DEFAULT },
                      { label: '粗', value: WEIGHT_MAX },
                    ]}
                  />
                </SettingRow>

                <SettingRow
                  title="字体样式"
                  description="缺字体会自动回退，不影响导出"
                  controlWidth="w-[15rem]"
                >
                  <Select
                    value={fontFamily}
                    options={FONT_FAMILIES.map((item) => ({
                      value: item.key,
                      // 选项按各自的字族渲染：不用选完才知道「行楷」长什么样
                      label: (
                        <span style={{ fontFamily: item.stack ?? undefined }}>{item.label}</span>
                      ),
                      note: item.key === fontFamily ? '当前' : undefined,
                    }))}
                    onChange={setFontFamily}
                    ariaLabel="字体样式"
                    variant="soft"
                    className="w-full"
                    hint="只改这台电脑上的显示效果，不会影响导出文件里的字体"
                  />
                </SettingRow>

                <SettingRow
                  title="恢复默认外观"
                  description="主题、缩放、字体与思考过程一并恢复初始值"
                >
                  <Button variant="secondary" size="sm" onClick={resetAppearance}>
                    恢复默认
                  </Button>
                </SettingRow>
              </SettingSection>
            ) : null}

            {section === 'data' ? (
              <SettingSection
                title="数据与路径"
                description="全部落在本机文件系统，界面不会自动删文件；修改后立即生效，重启或重新登录仍会保留。"
              >
                {storageNotice ? (
                  <div className="px-4 pt-2.5">
                    <div
                      role="status"
                      className={`${noticeClass} border-ok-line bg-ok-soft text-ok`}
                    >
                      <IconCheck size={12} className="mt-[2px] shrink-0" />
                      <span>{storageNotice}</span>
                    </div>
                  </div>
                ) : null}
                {renderDirRow(
                  'uploads',
                  '上传目录',
                  '上传原件存放位置；可改到其他磁盘。',
                  storage?.uploads.path ?? settings?.upload_dir ?? '—',
                )}
                {renderDirRow(
                  'artifacts',
                  '产物目录',
                  '生成文件的保存位置；「产物 → 打开文件夹」打开的就是它。',
                  storage?.artifacts.path ?? settings?.artifact_dir ?? '—',
                )}
                <SettingRow title="运行环境" description="启动时的环境标识与日志级别">
                  <span className="font-mono text-caption text-ink-soft">
                    {settings?.environment ?? '—'} · {settings?.log_level ?? '—'}
                  </span>
                </SettingRow>
              </SettingSection>
            ) : null}

            {section === 'about' ? (
              <>
                <SettingSection title="关于" description="本机部署与引擎状态。">
                  <SettingRow title="版本" description="当前版本与提交">
                    <span className="font-mono text-caption text-ink-soft">
                      {/* 打包版读不到 sha 时只显示版本号，别留一个孤零零的分隔点 */}
                      {health
                        ? [health.version, health.git_sha.slice(0, 7)].filter(Boolean).join(' · ')
                        : '—'}
                    </span>
                  </SettingRow>
                  <SettingRow title="引擎" description="配置值 → 实际生效值">
                    <span className="flex items-center gap-1.5 text-caption">
                      <span className="rounded-chip border border-line bg-surface-soft px-1.5 py-[1px] font-mono text-ink-soft">
                        {health?.engine ?? '—'}
                      </span>
                      <span className="text-faint">→</span>
                      <span
                        className={`rounded-chip border px-1.5 py-[1px] font-mono ${
                          health && health.engine_effective === health.engine
                            ? 'border-ok-line bg-ok-soft text-ok'
                            : 'border-warn-line bg-warn-soft text-warn'
                        }`}
                      >
                        {health?.engine_effective ?? '—'}
                      </span>
                    </span>
                  </SettingRow>
                  <SettingRow
                    title="运行模式"
                    description="当前供应商与模型"
                    controlWidth="w-[21rem]"
                  >
                    <span className="truncate text-caption text-ink-soft">
                      {health
                        ? `${
                            ENGINE_OPTIONS.find((option) => option.value === health.mode)?.label ??
                            health.mode
                          } · ${providerLabel(health.provider)} / ${health.model}`
                        : '—'}
                    </span>
                  </SettingRow>
                  <SettingRow title="能力" description="工具与子智能体数量">
                    <span className="text-caption text-ink-soft">
                      {health ? `${health.tools} 个工具 · ${health.subagents} 个子智能体` : '—'}
                    </span>
                  </SettingRow>
                </SettingSection>

                {/* 意见反馈卡片暂时下线（第六十一轮）：入口在这里，卡片见
                    components/FeedbackCard.tsx，功能与测试都还在，需要时把上面这行
                    的 import 与 <FeedbackCard /> 加回来即可。 */}
              </>
            ) : null}
          </div>
        </div>
      )}

      {keyModalProvider ? (
        <KeyRefModal
          model={keyModalProvider}
          saving={keySaving}
          error={keyError}
          onClose={() => {
            setKeyModalProvider(null);
            setKeyError(null);
          }}
          onSave={(apiKey, envName) => void saveKey(keyModalProvider, apiKey, envName)}
        />
      ) : null}

      {endpointModel ? (
        <EndpointModal
          model={endpointModel}
          saving={endpointSaving}
          error={endpointError}
          onClose={() => {
            setEndpointModel(null);
            setEndpointError(null);
          }}
          onSave={(baseUrl, modelName) => void saveEndpoint(endpointModel, baseUrl, modelName)}
        />
      ) : null}

      {pickingDir ? (
        <DirPickerModal
          title={pickingDir === 'uploads' ? '选择上传目录' : '选择产物目录'}
          initialPath={storage?.[pickingDir].path ?? ''}
          onClose={() => setPickingDir(null)}
          onPick={(path) => void saveDir(pickingDir, path)}
        />
      ) : null}
    </PageShell>
  );
}
