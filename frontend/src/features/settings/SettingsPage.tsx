import { useCallback, useEffect, useMemo, useState } from 'react';
import { providerConsole } from '../../shared/config/providers';
import { errorMessage } from '../../shared/lib/api';
import {
  IconCheck,
  IconExternal,
  IconKey,
  IconRefresh,
  IconShield,
} from '../../shared/ui/Icons';
import { PageShell } from '../../shared/ui/PageShell';
import {
  Badge,
  Button,
  Card,
  CardError,
  CardLoading,
  Modal,
  SectionLabel,
} from '../../shared/ui/primitives';
import { settingsApi } from './api';
import { isSettingsDirty, toSettingsForm, validateSettings } from './form';
import type { ModelOut, SettingsOut, ToolOut } from './api';
import type { FormState } from './form';
import type { HealthOut, SettingsUpdateIn } from '../../shared/api/types';

/** 设置中心（B3）：供应商/模型/Key 状态/连通性测试/审批工具/mock 开关/保存即生效。 */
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

  const load = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    const [settingsResult, modelsResult, toolsResult, healthResult] = await Promise.allSettled([
      settingsApi.getSettings(),
      settingsApi.listModels(),
      settingsApi.listTools(),
      settingsApi.health(),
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
      mail_to: form.mailTo,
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
      : ['mail.send', 'file.delete'];

  return (
    <PageShell
      title="设置"
      description="模型、审批与运行参数；保存后立即生效。Key 只在后端环境变量中配置，前端只显示状态。"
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
            disabled={!form || saving || !dirty}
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
        <div className="grid gap-4 lg:grid-cols-[1fr_360px]">
          <div className="space-y-4">
            <Card>
              <div className="flex items-center gap-2 border-b border-line px-4 py-3">
                <span className="flex h-7 w-7 items-center justify-center rounded-control bg-brand-soft text-brand">
                  <IconShield size={15} />
                </span>
                <span className="text-regular font-semibold text-ink">模型与运行</span>
                <Badge tone={form.mockMode ? 'warn' : 'ok'} className="ml-auto">
                  {form.mockMode ? 'mock 模式' : '真实模型'}
                </Badge>
              </div>
              <div className="space-y-3 px-4 py-3">
                <div className="grid gap-3 sm:grid-cols-2">
                  <label className="block text-mini">
                    <span className="mb-1 block font-medium text-ink-soft">执行引擎</span>
                    <select
                      value={form.engine}
                      onChange={(event) =>
                        update('engine', event.target.value as FormState['engine'])
                      }
                      aria-label="执行引擎"
                      className="h-8 w-full rounded-control border border-line bg-surface px-2 text-mini text-ink focus:border-brand focus:outline-none"
                    >
                      <option value="mock">mock（预置数据，不外发）</option>
                      <option value="real">real（真实模型）</option>
                      <option value="deepagents">deepagents（规划中/自动降级）</option>
                    </select>
                    <span className="mt-1 block text-caption text-faint">
                      无可用 Key 或引擎未实现时会自动降级为 mock
                    </span>
                    {fieldErrors.engine ? (
                      <span className="mt-1 block text-caption text-danger">
                        {fieldErrors.engine}
                      </span>
                    ) : null}
                  </label>
                  <label className="block text-mini">
                    <span className="mb-1 block font-medium text-ink-soft">模型供应商</span>
                    <select
                      value={form.provider}
                      onChange={(event) => update('provider', event.target.value)}
                      aria-label="模型供应商"
                      className="h-8 w-full rounded-control border border-line bg-surface px-2 text-mini text-ink focus:border-brand focus:outline-none"
                    >
                      {[...new Set([...models.map((model) => model.provider), 'mock'])].map(
                        (provider) => (
                          <option key={provider} value={provider}>
                            {provider}
                          </option>
                        ),
                      )}
                    </select>
                    {fieldErrors.provider ? (
                      <span className="mt-1 block text-caption text-danger">
                        {fieldErrors.provider}
                      </span>
                    ) : null}
                  </label>
                  <label className="block text-mini">
                    <span className="mb-1 block font-medium text-ink-soft">模型名</span>
                    <input
                      value={form.modelName}
                      onChange={(event) => update('modelName', event.target.value)}
                      aria-label="模型名"
                      className="h-8 w-full rounded-control border border-line bg-surface px-2 text-mini text-ink focus:border-brand focus:outline-none"
                    />
                    {fieldErrors.modelName ? (
                      <span className="mt-1 block text-caption text-danger">
                        {fieldErrors.modelName}
                      </span>
                    ) : null}
                  </label>
                  <label className="block text-mini">
                    <span className="mb-1 block font-medium text-ink-soft">模型超时（秒）</span>
                    <input
                      value={form.modelTimeout}
                      onChange={(event) => update('modelTimeout', event.target.value)}
                      aria-label="模型超时"
                      inputMode="decimal"
                      className="h-8 w-full rounded-control border border-line bg-surface px-2 text-mini text-ink focus:border-brand focus:outline-none"
                    />
                    {fieldErrors.modelTimeout ? (
                      <span className="mt-1 block text-caption text-danger">
                        {fieldErrors.modelTimeout}
                      </span>
                    ) : null}
                  </label>
                  <label className="block text-mini">
                    <span className="mb-1 block font-medium text-ink-soft">审批超时（秒）</span>
                    <input
                      value={form.approvalTimeout}
                      onChange={(event) => update('approvalTimeout', event.target.value)}
                      aria-label="审批超时"
                      inputMode="numeric"
                      className="h-8 w-full rounded-control border border-line bg-surface px-2 text-mini text-ink focus:border-brand focus:outline-none"
                    />
                    {fieldErrors.approvalTimeout ? (
                      <span className="mt-1 block text-caption text-danger">
                        {fieldErrors.approvalTimeout}
                      </span>
                    ) : null}
                  </label>
                  <label className="block text-mini">
                    <span className="mb-1 block font-medium text-ink-soft">邮件草稿收件人</span>
                    <input
                      value={form.mailTo}
                      onChange={(event) => update('mailTo', event.target.value)}
                      aria-label="邮件草稿收件人"
                      className="h-8 w-full rounded-control border border-line bg-surface px-2 text-mini text-ink focus:border-brand focus:outline-none"
                    />
                    {fieldErrors.mailTo ? (
                      <span className="mt-1 block text-caption text-danger">
                        {fieldErrors.mailTo}
                      </span>
                    ) : null}
                  </label>
                  <label className="block text-mini">
                    <span className="mb-1 block font-medium text-ink-soft">上传上限（MB）</span>
                    <input
                      value={form.maxUploadMb}
                      onChange={(event) => update('maxUploadMb', event.target.value)}
                      aria-label="上传上限"
                      inputMode="numeric"
                      className="h-8 w-full rounded-control border border-line bg-surface px-2 text-mini text-ink focus:border-brand focus:outline-none"
                    />
                    {fieldErrors.maxUploadMb ? (
                      <span className="mt-1 block text-caption text-danger">
                        {fieldErrors.maxUploadMb}
                      </span>
                    ) : null}
                  </label>
                  <label className="block text-mini sm:col-span-2">
                    <span className="mb-1 block font-medium text-ink-soft">
                      模型降级链（逗号分隔，按优先级）
                    </span>
                    <input
                      value={form.fallbackChain}
                      onChange={(event) => update('fallbackChain', event.target.value)}
                      aria-label="模型降级链"
                      className="h-8 w-full rounded-control border border-line bg-surface px-2 font-mono text-mini text-ink focus:border-brand focus:outline-none"
                    />
                    {fieldErrors.fallbackChain ? (
                      <span className="mt-1 block text-caption text-danger">
                        {fieldErrors.fallbackChain}
                      </span>
                    ) : null}
                  </label>
                  <label className="flex items-end gap-2 pb-1 text-mini">
                    <input
                      type="checkbox"
                      checked={form.mockMode}
                      onChange={(event) => update('mockMode', event.target.checked)}
                      aria-label="mock 模式"
                      className="h-4 w-4 rounded border-line"
                    />
                    <span className="text-ink-soft">mock 模式（不调用真实模型，不发真实邮件）</span>
                  </label>
                </div>

                <div>
                  <SectionLabel className="mb-1">需要人工审批的工具</SectionLabel>
                  <div className="flex flex-wrap gap-1.5">
                    {approvalToolOptions.map((toolName) => {
                      const checked = form.approvalRules.includes(toolName);
                      return (
                        <button
                          key={toolName}
                          type="button"
                          aria-pressed={checked}
                          onClick={() => toggleRule(toolName)}
                          className={`rounded-full border px-2.5 py-1 text-caption transition-colors ${
                            checked
                              ? 'border-brand-line bg-brand-soft text-brand-strong'
                              : 'border-line bg-surface text-muted hover:bg-surface-sunken'
                          }`}
                        >
                          {toolName}
                        </button>
                      );
                    })}
                  </div>
                  {fieldErrors.approvalRules ? (
                    <span className="mt-1 block text-caption text-danger">
                      {fieldErrors.approvalRules}
                    </span>
                  ) : null}
                </div>

                {saveError ? (
                  <div className="rounded-control border border-danger-line bg-danger-soft px-2.5 py-2 text-caption text-danger">
                    {saveError}
                  </div>
                ) : null}
                {savedAt ? (
                  <div className="rounded-control border border-ok-line bg-ok-soft px-2.5 py-2 text-caption text-ok">
                    设置已保存并生效（{savedAt}）。新运行将使用最新配置。
                  </div>
                ) : null}
                {!dirty && settings ? (
                  <div className="text-caption text-faint">当前配置与后端一致，无未保存修改。</div>
                ) : null}
              </div>
            </Card>

            <Card>
              <div className="flex items-center gap-2 border-b border-line px-4 py-3">
                <span className="text-regular font-semibold text-ink">可用模型与 Key 状态</span>
                <Badge tone="neutral" className="ml-auto">
                  {models.length} 个供应商
                </Badge>
              </div>
              <div className="divide-y divide-line">
                {models.length === 0 ? (
                  <div className="px-4 py-4 text-mini text-muted">后端未返回模型列表。</div>
                ) : (
                  models.map((model) => (
                    <div
                      key={model.provider}
                      className="flex flex-wrap items-center gap-2 px-4 py-2.5"
                    >
                      <div className="min-w-0">
                        <div className="flex items-center gap-1.5">
                          <span className="text-mini font-semibold text-ink">{model.provider}</span>
                          <Badge tone={model.configured ? 'ok' : 'neutral'}>
                            {model.configured ? '已配置' : '未配置'}
                          </Badge>
                          {model.priority === 0 ? <Badge tone="brand">首选</Badge> : null}
                        </div>
                        <div className="mt-0.5 flex flex-wrap items-center gap-x-2 text-caption text-faint">
                          <span className="font-mono">{model.model}</span>
                          <span>· Key 来源：{model.api_key_ref || '未配置'}</span>
                        </div>
                        {model.configured ? null : (
                          <div className="mt-0.5 text-caption text-danger">
                            × 环境变量中未找到 Key（仅返回引用，不显示明文）
                          </div>
                        )}
                      </div>
                      <div className="ml-auto flex items-center gap-1.5">
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => selectModel(model)}
                          aria-label={`选择 ${model.provider}`}
                        >
                          选择
                        </Button>
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() => void testConnection(model)}
                          loading={testing === model.id}
                          leading={testing === model.id ? undefined : <IconExternal size={12} />}
                        >
                          测试连接
                        </Button>
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() => setKeyModalProvider(model)}
                          leading={<IconKey size={12} />}
                        >
                          添加 Key
                        </Button>
                      </div>
                      {(() => {
                        const result = testResult[model.id];
                        if (!result) return null;
                        return (
                          <div
                            className={`basis-full text-caption ${
                              result.startsWith('✓')
                                ? 'text-ok'
                                : result.startsWith('ⓘ')
                                  ? 'text-warn'
                                  : 'text-danger'
                            }`}
                            role="status"
                          >
                            {result}
                          </div>
                        );
                      })()}
                    </div>
                  ))
                )}
              </div>
              {keyNotice ? (
                <div
                  role="status"
                  className="border-t border-ok-line bg-ok-soft px-4 py-2 text-caption text-ok"
                >
                  {keyNotice}
                </div>
              ) : null}
              <div className="border-t border-line px-4 py-2.5 text-caption text-faint">
                在供应商开放平台创建 Key 后，点「添加 Key」粘贴即可：明文只写入本机 .env 与服务端内存，
                界面仅显示掩码，不会回传明文。
              </div>
            </Card>
          </div>

          <div className="space-y-4">
            <Card>
              <div className="flex items-center gap-2 border-b border-line px-4 py-3">
                <span className="text-regular font-semibold text-ink">引擎状态</span>
                <Badge
                  tone={!health ? 'neutral' : health.engine_supported ? 'ok' : 'warn'}
                  className="ml-auto"
                >
                  {!health ? '未知' : health.engine_supported ? '已支持' : '未实现（自动降级）'}
                </Badge>
              </div>
              {health ? (
                <dl className="grid grid-cols-[96px_1fr] gap-x-2 gap-y-1 px-4 py-3 text-caption">
                  <dt className="text-faint">配置引擎</dt>
                  <dd>
                    <span className="rounded-chip border border-line bg-surface-soft px-1.5 py-[1px] font-mono text-ink-soft">
                      {health.engine}
                    </span>
                  </dd>
                  <dt className="text-faint">实际生效</dt>
                  <dd>
                    <span
                      className={`rounded-chip border px-1.5 py-[1px] font-mono ${
                        health.engine_effective === health.engine
                          ? 'border-ok-line bg-ok-soft text-ok'
                          : 'border-warn-line bg-warn-soft text-warn'
                      }`}
                    >
                      {health.engine_effective}
                    </span>
                    {health.engine_effective !== health.engine ? (
                      <span className="ml-1.5 text-warn">已自动降级</span>
                    ) : null}
                  </dd>
                  <dt className="text-faint">运行模式</dt>
                  <dd className="text-ink-soft">
                    {health.mode} · {health.provider}/{health.model}
                    {health.degraded ? <span className="ml-1 text-warn">（degraded）</span> : null}
                  </dd>
                  <dt className="text-faint">可用引擎</dt>
                  <dd className="font-mono text-ink-soft">
                    {(health.engines ?? []).join(' / ') || '—'}
                  </dd>
                </dl>
              ) : (
                <div className="px-4 py-3 text-caption text-faint">
                  健康检查不可用（后端未连通）
                </div>
              )}
            </Card>

            <Card>
              <div className="border-b border-line px-4 py-3 text-regular font-semibold text-ink">
                安全提示
              </div>
              <ul className="space-y-1.5 px-4 py-3 text-caption text-muted">
                <li>· 界面不读取、不回显任何 API Key，只显示「已配置 / 未配置」状态。</li>
                <li>· Key 需配置在服务器环境变量中；连通性测试由后端发起，浏览器不接触密钥。</li>
                <li>· 保存后立即作用于下一次运行。</li>
              </ul>
            </Card>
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

const DEFAULT_ENV_NAME: Record<string, string> = {
  deepseek: 'DEEPSEEK_API_KEY',
  qwen: 'DASHSCOPE_API_KEY',
  glm: 'GLM_API_KEY',
  openai: 'OPENAI_API_KEY',
};

/** 掩码展示：sk-****abcd（与后端 masked_secret 口径一致）。 */
function maskedKey(value: string): string {
  const trimmed = value.trim();
  if (!trimmed) return '****';
  if (trimmed.length <= 8) return '****';
  return `${trimmed.slice(0, 3)}****${trimmed.slice(-4)}`;
}

/**
 * 添加 Key：直接粘贴供应商开放平台获取的 Key。
 *
 * 明文只经本机回环发到后端，写入本地 .env 与进程内存；响应只回掩码，
 * 界面上不做任何持久化（受控输入 + 关闭即清空）。
 */
function KeyRefModal({
  model,
  saving,
  error,
  onClose,
  onSave,
}: {
  model: ModelOut;
  saving: boolean;
  error: string | null;
  onClose: () => void;
  onSave: (apiKey: string, envName: string) => void;
}) {
  const existingRef = model.api_key_ref?.startsWith('env:') ? model.api_key_ref.slice(4) : '';
  const [apiKey, setApiKey] = useState('');
  const [envName, setEnvName] = useState(existingRef || DEFAULT_ENV_NAME[model.provider] || '');
  const [reveal, setReveal] = useState(false);
  const [touched, setTouched] = useState(false);

  const keyValid = apiKey.trim().length >= 8 && !/\s/.test(apiKey.trim());
  const envValid = /^[A-Z][A-Z0-9_]*$/.test(envName);
  const canSave = keyValid && envValid && !saving;
  const console_ = providerConsole(model.provider);

  return (
    <Modal
      title={`添加 ${model.provider} Key`}
      onClose={onClose}
      footer={
        <>
          <Button variant="ghost" size="sm" onClick={onClose}>
            取消
          </Button>
          <Button
            variant="primary"
            size="sm"
            disabled={!canSave}
            loading={saving}
            onClick={() => {
              setTouched(true);
              if (canSave) onSave(apiKey.trim(), envName);
            }}
          >
            保存
          </Button>
        </>
      }
    >
      <div className="flex items-start gap-2 rounded-control border border-brand-line bg-brand-soft px-2.5 py-2 text-caption text-brand-strong">
        <span className="min-w-0">
          在开放平台创建 Key 后粘贴到下方，点保存即可直接生效，无需手动改环境变量或重启后端。
        </span>
      </div>
      <button
        type="button"
        onClick={() => window.open(console_.keys, '_blank', 'noopener')}
        className="mt-2 inline-flex items-center gap-1 text-caption text-brand-strong hover:underline"
      >
        前往 {model.provider} 开放平台获取 Key
        <IconExternal size={12} />
      </button>

      <label className="mt-3 block text-mini">
        <span className="mb-1 block font-medium text-ink-soft">API Key</span>
        <span className="relative block">
          <input
            value={apiKey}
            onChange={(event) => setApiKey(event.target.value)}
            onBlur={() => setTouched(true)}
            type={reveal ? 'text' : 'password'}
            autoComplete="off"
            spellCheck={false}
            aria-label="API Key"
            placeholder={model.provider === 'deepseek' ? 'sk-...' : '粘贴供应商提供的 Key'}
            className="h-8 w-full rounded-control border border-line bg-surface px-2 pr-14 font-mono text-mini text-ink placeholder:text-faint focus:border-brand focus:outline-none"
          />
          <button
            type="button"
            onClick={() => setReveal((value) => !value)}
            className="absolute right-1 top-1 h-6 rounded-chip px-2 text-caption text-muted hover:bg-surface-sunken hover:text-ink"
          >
            {reveal ? '隐藏' : '显示'}
          </button>
        </span>
      </label>
      {touched && !keyValid ? (
        <p className="mt-1 text-caption text-danger">
          {apiKey.trim() ? 'Key 至少 8 位且不能包含空格' : '请粘贴从开放平台获取的 Key'}
        </p>
      ) : null}

      <details className="mt-3">
        <summary className="cursor-pointer text-caption text-muted">高级：指定环境变量名</summary>
        <label className="mt-2 block text-mini">
          <span className="mb-1 block font-medium text-ink-soft">环境变量名（env:NAME）</span>
          <input
            value={envName}
            onChange={(event) => setEnvName(event.target.value.trim().toUpperCase())}
            aria-label="环境变量名"
            placeholder="DEEPSEEK_API_KEY"
            className="h-8 w-full rounded-control border border-line bg-surface px-2 font-mono text-mini text-ink placeholder:text-faint focus:border-brand focus:outline-none"
          />
        </label>
        {!envValid ? (
          <p className="mt-1 text-caption text-danger">
            仅支持大写字母、数字与下划线，且以字母开头
          </p>
        ) : null}
        <p className="mt-1 text-caption text-faint">
          默认使用 {DEFAULT_ENV_NAME[model.provider] ?? `${model.provider.toUpperCase()}_API_KEY`}
          ；改动后请保持与后端读取的名字一致。
        </p>
      </details>

      {error ? <p className="mt-1.5 text-caption text-danger">{error}</p> : null}
      <p className="mt-2 text-caption text-faint">
        明文只写入本机 .env 与服务端内存，界面仅显示掩码；不会上传到任何第三方。
      </p>
    </Modal>
  );
}
