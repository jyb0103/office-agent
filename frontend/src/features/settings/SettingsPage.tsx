import { useCallback, useEffect, useMemo, useState } from 'react';
import { errorMessage } from '../../shared/lib/api';
import { resetUiScale, setTheme, setUiScale, useTheme, useUiScale } from '../../shared/lib/theme';
import {
  IconCheck,
  IconFolder,
  IconInfo,
  IconMoon,
  IconRefresh,
  IconShield,
  IconSparkle,
  IconSun,
  IconTerminal,
} from '../../shared/ui/Icons';
import { PageShell } from '../../shared/ui/PageShell';
import { Badge, Button, Card, CardError, CardLoading } from '../../shared/ui/primitives';
import { Select } from '../../shared/ui/Select';
import { settingsApi } from './api';
import { KeyRefModal } from './components/KeyRefModal';
import { ModelListCard } from './components/ModelListCard';
import { SettingRow, SettingSection, ThemeSwitch, Toggle } from './components/SettingRows';
import { isSettingsDirty, toSettingsForm, validateSettings } from './form';
import { maskedKey } from './keys';
import type { ModelOut, SettingsOut, StorageKind, StoragePathsOut, ToolOut } from './api';
import type { FormState } from './form';
import type { HealthOut, SettingsUpdateIn } from '../../shared/api/types';

type SectionKey = 'model' | 'runtime' | 'approval' | 'appearance' | 'data' | 'about';

const SECTIONS: {
  group: string;
  items: { key: SectionKey; label: string; icon: typeof IconShield }[];
}[] = [
  {
    group: '功能',
    items: [
      { key: 'model', label: '模型与运行', icon: IconSparkle },
      { key: 'runtime', label: '运行时', icon: IconTerminal },
      { key: 'approval', label: '审批与安全', icon: IconShield },
    ],
  },
  {
    group: '偏好',
    items: [{ key: 'appearance', label: '外观', icon: IconSun }],
  },
  {
    group: '数据与安全',
    items: [
      { key: 'data', label: '数据与路径', icon: IconFolder },
      { key: 'about', label: '关于', icon: IconInfo },
    ],
  },
];

const ENGINE_OPTIONS = [
  { value: 'real', label: 'real（真实模型）' },
  { value: 'mock', label: 'mock（预置数据，不外发）' },
  { value: 'deepagents', label: 'deepagents（规划中/自动降级）' },
];

const textInput =
  'h-8 w-full rounded-control border border-line bg-surface px-2.5 text-mini text-ink placeholder:text-faint focus:border-brand focus:outline-none';

/** 设置中心：模型与运行、审批与安全、外观、数据路径、关于。 */
export function SettingsPage() {
  const [settings, setSettings] = useState<SettingsOut | null>(null);
  const [models, setModels] = useState<ModelOut[]>([]);
  const [tools, setTools] = useState<ToolOut[]>([]);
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
  const [section, setSection] = useState<SectionKey>('model');
  const [storage, setStorage] = useState<StoragePathsOut | null>(null);
  const [revealing, setRevealing] = useState<StorageKind | null>(null);
  const [storageNotice, setStorageNotice] = useState<string | null>(null);
  const theme = useTheme();
  const uiScale = useUiScale();

  const load = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    const [settingsResult, modelsResult, toolsResult, healthResult, storageResult] =
      await Promise.allSettled([
        settingsApi.getSettings(),
        settingsApi.listModels(),
        settingsApi.listTools(),
        settingsApi.health(),
        settingsApi.getStoragePaths(),
      ]);
    if (settingsResult.status === 'rejected') {
      setLoadError(errorMessage(settingsResult.reason));
      setLoading(false);
      return;
    }
    setSettings(settingsResult.value.data);
    setForm(toSettingsForm(settingsResult.value.data));
    setModels(modelsResult.status === 'fulfilled' ? modelsResult.value.data.models : []);
    setTools(toolsResult.status === 'fulfilled' ? toolsResult.value.data.tools : []);
    setHealth(healthResult.status === 'fulfilled' ? healthResult.value.data : null);
    setStorage(storageResult.status === 'fulfilled' ? storageResult.value.data : null);
    setLoading(false);
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const dirty = useMemo(
    () => (settings && form ? isSettingsDirty(settings, form) : false),
    [form, settings],
  );

  const update = <K extends keyof FormState>(key: K, value: FormState[K]) => {
    setForm((current) => (current ? { ...current, [key]: value } : current));
    setSaveError(null);
    setSavedAt(null);
  };

  const selectModel = (model: ModelOut) => {
    if (!form) return;
    setForm({ ...form, provider: model.provider, modelName: model.model });
    setSaveError(null);
    setSavedAt(null);
    setSection('model');
  };

  const toggleRule = (toolName: string) => {
    if (!form) return;
    setForm({
      ...form,
      approvalRules: form.approvalRules.includes(toolName)
        ? form.approvalRules.filter((rule) => rule !== toolName)
        : [...form.approvalRules, toolName],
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
  };

  /** 保存从供应商开放平台获取的 Key：落本地 .env，接口只回掩码。 */
  const saveKey = async (model: ModelOut, apiKey: string, envName: string) => {
    setKeySaving(true);
    setKeyError(null);
    try {
      await settingsApi.saveModelKey(model.id, { api_key: apiKey, env_name: envName });
      const response = await settingsApi.listModels();
      setModels(response.data.models);
      setKeyModalProvider(null);
      setKeyNotice(`已保存 ${model.provider} Key（${maskedKey(apiKey)}），下一次运行即生效`);
    } catch (error) {
      setKeyError(errorMessage(error));
    } finally {
      setKeySaving(false);
    }
  };

  const approvalToolOptions =
    tools.length > 0
      ? tools.filter((tool) => tool.risk !== 'low').map((tool) => tool.name)
      : ['doc.generate_report', 'file.delete', 'code.run_python'];

  const providerOptions = [
    ...new Set([...models.map((model) => model.provider), form?.provider ?? 'mock']),
  ].map((provider) => ({ value: provider, label: provider }));

  const statusBanner = (() => {
    if (saveError) {
      return (
        <div className="rounded-control border border-danger-line bg-danger-soft px-3 py-2 text-caption text-danger">
          {saveError}
        </div>
      );
    }
    if (savedAt) {
      return (
        <div className="rounded-control border border-ok-line bg-ok-soft px-3 py-2 text-caption text-ok">
          设置已保存并生效（{savedAt}）。新运行将使用最新配置。
        </div>
      );
    }
    if (dirty) {
      return (
        <div className="rounded-control border border-brand-line bg-brand-soft px-3 py-2 text-caption text-brand-strong">
          有未保存的修改：点右上角「保存设置」后生效。
        </div>
      );
    }
    return null;
  })();

  return (
    <PageShell
      title="设置"
      description="模型、审批与外观；保存后立即生效。Key 只在后端环境变量中配置，前端只显示状态。"
      actions={
        <>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => void load()}
            leading={<IconRefresh size={13} />}
          >
            刷新
          </Button>
          <Button
            variant="primary"
            size="sm"
            onClick={() => void save()}
            disabled={!form || saving}
            loading={saving}
            leading={!saving ? <IconCheck size={13} /> : undefined}
          >
            保存设置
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
        <div className="grid gap-6 lg:grid-cols-[12.5rem_minmax(0,1fr)]">
          {/* 左侧分区导航（桌面）；窄屏退化为一行可横滑的 pill */}
          <nav
            aria-label="设置分区"
            className="flex snap-x gap-1 overflow-x-auto pb-1 lg:sticky lg:top-0 lg:block lg:h-fit lg:space-y-4 lg:overflow-visible lg:pb-0"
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
                      <Icon size={15} />
                      {item.label}
                    </button>
                  );
                })}
              </div>
            ))}
          </nav>

          <div className="min-w-0 space-y-4">
            {statusBanner}

            {section === 'model' ? (
              <>
                <SettingSection
                  title="模型与运行"
                  description="决定下一次运行走哪个引擎与模型；无可用 Key 时自动降级为 mock。"
                  action={
                    <Badge tone={form.mockMode ? 'warn' : 'ok'}>
                      {form.mockMode ? 'mock 模式' : '真实模型'}
                    </Badge>
                  }
                >
                  <SettingRow
                    title="执行引擎"
                    description="real 走真实模型；mock 用预置数据；deepagents 规划中会自动降级"
                    error={fieldErrors.engine}
                  >
                    <Select
                      value={form.engine}
                      options={ENGINE_OPTIONS}
                      onChange={(next) => update('engine', next as FormState['engine'])}
                      ariaLabel="执行引擎"
                      className="w-full"
                    />
                  </SettingRow>

                  <SettingRow
                    title="模型供应商"
                    description="列出自带与已登记的供应商，未配置 Key 的会标出来"
                    error={fieldErrors.provider}
                  >
                    <Select
                      value={form.provider}
                      options={providerOptions}
                      onChange={(next) => update('provider', next)}
                      ariaLabel="模型供应商"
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
                    <div className="flex items-center gap-1.5">
                      <input
                        value={form.modelTimeout}
                        onChange={(event) => update('modelTimeout', event.target.value)}
                        aria-label="模型超时"
                        inputMode="decimal"
                        className={`${textInput} w-20 text-right`}
                      />
                      <span className="text-caption text-faint">秒</span>
                    </div>
                  </SettingRow>

                  <SettingRow
                    title="上传上限"
                    description="单个素材文件的大小上限"
                    error={fieldErrors.maxUploadMb}
                  >
                    <div className="flex items-center gap-1.5">
                      <input
                        value={form.maxUploadMb}
                        onChange={(event) => update('maxUploadMb', event.target.value)}
                        aria-label="上传上限"
                        inputMode="numeric"
                        className={`${textInput} w-20 text-right`}
                      />
                      <span className="text-caption text-faint">MB</span>
                    </div>
                  </SettingRow>

                  <SettingRow
                    title="模型降级链"
                    description="按优先级排列，用逗号分隔；前一个不可用时顺延"
                    error={fieldErrors.fallbackChain}
                    stacked
                  >
                    <input
                      value={form.fallbackChain}
                      onChange={(event) => update('fallbackChain', event.target.value)}
                      aria-label="模型降级链"
                      className={`${textInput} font-mono`}
                    />
                  </SettingRow>

                  <SettingRow
                    title="mock 模式"
                    description="不调用真实模型，全程本地演示；对外零副作用"
                  >
                    <Toggle
                      checked={form.mockMode}
                      onChange={(next) => update('mockMode', next)}
                      label="mock 模式"
                    />
                  </SettingRow>
                </SettingSection>

                <ModelListCard
                  models={models}
                  testing={testing}
                  testResult={testResult}
                  keyNotice={keyNotice}
                  onSelect={selectModel}
                  onTest={(model) => void testConnection(model)}
                  onAddKey={setKeyModalProvider}
                />
              </>
            ) : null}

            {section === 'runtime' ? (
              <SettingSection
                title="运行时"
                description="内置 Python 运行时：让 Agent 用脚本改文档、汇总表格，而不是只能套模板。"
                action={<Badge tone="ok">已启用</Badge>}
              >
                <SettingRow
                  title="Python 脚本"
                  description="工具 code.run_python：脚本可读素材、写产物，执行完自动登记到产物中心"
                >
                  <Badge tone="brand">code.run_python</Badge>
                </SettingRow>
                <SettingRow
                  title="工作目录"
                  description="每次运行独立目录，脚本在此读写，不污染仓库"
                >
                  <span className="truncate rounded-chip bg-surface-soft px-2 py-1 font-mono text-caption text-ink-soft">
                    data/workspace/&lt;run_id&gt;
                  </span>
                </SettingRow>
                <SettingRow title="限制" description="超时与输出上限，防止脚本跑飞或刷屏">
                  <span className="text-caption text-ink-soft">30 秒 · 输出截断 8k 字符</span>
                </SettingRow>
                <SettingRow
                  title="环境隔离"
                  description="子进程只继承 PATH 等基础变量，不继承任何 API Key / token"
                >
                  <Badge tone="ok">已脱敏</Badge>
                </SettingRow>
                <SettingRow
                  title="审批"
                  description="脚本执行属高风险动作，需在「审批与安全」里勾选后才放行"
                >
                  <Badge tone={form.approvalRules.includes('code.run_python') ? 'warn' : 'neutral'}>
                    {form.approvalRules.includes('code.run_python') ? '需确认' : '未勾选'}
                  </Badge>
                </SettingRow>
              </SettingSection>
            ) : null}

            {section === 'approval' ? (
              <>
                <SettingSection
                  title="审批"
                  description="高风险工具在真正落盘前会暂停，等你确认后才执行。"
                >
                  <SettingRow
                    title="审批超时"
                    description="超过该时长没有决定，本次动作按超时处理"
                    error={fieldErrors.approvalTimeout}
                  >
                    <div className="flex items-center gap-1.5">
                      <input
                        value={form.approvalTimeout}
                        onChange={(event) => update('approvalTimeout', event.target.value)}
                        aria-label="审批超时"
                        inputMode="numeric"
                        className={`${textInput} w-20 text-right`}
                      />
                      <span className="text-caption text-faint">秒</span>
                    </div>
                  </SettingRow>

                  <SettingRow
                    title="需要人工审批的工具"
                    description="点选后该工具在调用前必须由你确认；未选中的高风险工具会直接执行"
                    error={fieldErrors.approvalRules}
                    stacked
                  >
                    <div className="flex flex-wrap gap-1.5">
                      {approvalToolOptions.map((toolName) => {
                        const checked = form.approvalRules.includes(toolName);
                        return (
                          <button
                            key={toolName}
                            type="button"
                            aria-pressed={checked}
                            onClick={() => toggleRule(toolName)}
                            className={`rounded-full border px-2.5 py-1 font-mono text-caption transition-colors ${
                              checked
                                ? 'border-brand-line bg-brand-soft text-brand-strong'
                                : 'border-line bg-surface text-muted hover:bg-surface-hover'
                            }`}
                          >
                            {toolName}
                          </button>
                        );
                      })}
                    </div>
                  </SettingRow>
                </SettingSection>

                <SettingSection title="安全提示">
                  <ul className="space-y-1.5 px-5 py-3.5 text-caption leading-relaxed text-muted">
                    <li>· 界面不读取、不回显任何 API Key，只显示「已配置 / 未配置」状态。</li>
                    <li>
                      · Key 需配置在服务器环境变量中；连通性测试由后端发起，浏览器不接触密钥。
                    </li>
                    <li>· 保存后立即作用于下一次运行。</li>
                  </ul>
                </SettingSection>
              </>
            ) : null}

            {section === 'appearance' ? (
              <SettingSection
                title="外观"
                description="只影响当前浏览器；设置保存在本地，不写入后端。"
              >
                <SettingRow title="主题" description="深色适合长时间盯屏，浅色适合投屏演示">
                  <ThemeSwitch
                    value={theme}
                    onChange={(next) => setTheme(next)}
                    lightIcon={<IconSun size={13} />}
                    darkIcon={<IconMoon size={13} />}
                  />
                </SettingRow>

                <SettingRow
                  title="界面缩放"
                  description="整体缩放字号与间距，100% 最紧凑，85% 最宽松"
                  stacked
                >
                  <div className="flex items-center gap-3">
                    <input
                      type="range"
                      min={85}
                      max={100}
                      step={1}
                      value={uiScale}
                      onChange={(event) => setUiScale(Number(event.target.value))}
                      aria-label="界面缩放"
                      className="h-1.5 w-full max-w-[22rem] cursor-pointer appearance-none rounded-full bg-surface-sunken accent-brand"
                    />
                    <span className="w-10 shrink-0 text-right text-mini font-medium text-ink-soft">
                      {uiScale}%
                    </span>
                    <Button variant="ghost" size="sm" onClick={resetUiScale}>
                      重置
                    </Button>
                  </div>
                </SettingRow>
              </SettingSection>
            ) : null}

            {section === 'data' ? (
              <SettingSection
                title="数据与路径"
                description="全部落在本机文件系统；清理由你自行处理，界面不会自动删文件。"
              >
                {storageNotice ? (
                  <div className="border-b border-line px-4 py-2 text-caption text-muted">
                    {storageNotice}
                  </div>
                ) : null}
                <SettingRow title="上传目录" description="素材原文件；可一键在文件管理器中打开">
                  <div className="flex w-full min-w-0 items-center justify-end gap-1.5">
                    <span className="min-w-0 truncate rounded-chip bg-surface-soft px-2 py-1 font-mono text-caption text-ink-soft">
                      {storage?.uploads.path ?? settings?.upload_dir ?? '—'}
                    </span>
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() => void revealDir('uploads')}
                      loading={revealing === 'uploads'}
                      leading={<IconFolder size={13} />}
                    >
                      打开
                    </Button>
                  </div>
                </SettingRow>
                <SettingRow title="产物目录" description="生成的 docx / pdf / xlsx 等；可一键打开">
                  <div className="flex w-full min-w-0 items-center justify-end gap-1.5">
                    <span className="min-w-0 truncate rounded-chip bg-surface-soft px-2 py-1 font-mono text-caption text-ink-soft">
                      {storage?.artifacts.path ?? settings?.artifact_dir ?? '—'}
                    </span>
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() => void revealDir('artifacts')}
                      loading={revealing === 'artifacts'}
                      leading={<IconFolder size={13} />}
                    >
                      打开
                    </Button>
                  </div>
                </SettingRow>
                <SettingRow title="运行环境" description="后端启动时的环境标识与日志级别">
                  <span className="font-mono text-caption text-ink-soft">
                    {settings?.environment ?? '—'} · {settings?.log_level ?? '—'}
                  </span>
                </SettingRow>
              </SettingSection>
            ) : null}

            {section === 'about' ? (
              <SettingSection title="关于" description="本机部署信息与引擎实际生效状态。">
                <SettingRow title="版本" description="后端健康检查返回的版本与提交">
                  <span className="font-mono text-caption text-ink-soft">
                    {health ? `${health.version} · ${health.git_sha.slice(0, 7)}` : '—'}
                  </span>
                </SettingRow>
                <SettingRow title="引擎" description="配置值 / 实际生效值">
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
                <SettingRow title="运行模式" description="当前供应商与模型">
                  <span className="truncate text-caption text-ink-soft">
                    {health ? `${health.mode} · ${health.provider}/${health.model}` : '—'}
                  </span>
                </SettingRow>
                <SettingRow title="能力" description="已注册的工具与子智能体数量">
                  <span className="text-caption text-ink-soft">
                    {health ? `${health.tools} 个工具 · ${health.subagents} 个子智能体` : '—'}
                  </span>
                </SettingRow>
              </SettingSection>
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
    </PageShell>
  );
}
