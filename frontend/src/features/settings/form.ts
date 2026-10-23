/** 设置表单纯逻辑（无 React 依赖，便于单测）。 */
import type { SettingsOut } from '../../shared/api/types';

export interface FormState {
  engine: 'mock' | 'real' | 'deepagents';
  provider: string;
  modelName: string;
  mailTo: string;
  mockMode: boolean;
  modelTimeout: string;
  approvalTimeout: string;
  approvalRules: string[];
  maxUploadMb: string;
  fallbackChain: string;
}

export function toSettingsForm(settings: SettingsOut): FormState {
  return {
    engine:
      settings.engine === 'mock' || settings.engine === 'real' || settings.engine === 'deepagents'
        ? settings.engine
        : 'real',
    provider: settings.model_provider,
    modelName: settings.model_name,
    mailTo: settings.mail_to,
    mockMode: settings.mock_mode,
    modelTimeout: String(settings.model_timeout_seconds),
    approvalTimeout: String(settings.approval_timeout_seconds),
    approvalRules: [...settings.approval_rules],
    maxUploadMb: String(settings.max_upload_mb ?? 20),
    fallbackChain: [...(settings.fallback_chain ?? [])].join(','),
  };
}

export function validateSettings(form: FormState): Record<string, string> {
  const errors: Record<string, string> = {};
  if (!['mock', 'real', 'deepagents'].includes(form.engine)) errors.engine = '请选择有效引擎';
  if (!form.provider.trim()) errors.provider = '请选择模型供应商';
  if (!form.modelName.trim()) errors.modelName = '模型名不能为空';
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(form.mailTo.trim())) errors.mailTo = '邮箱格式不正确';
  const modelTimeout = Number(form.modelTimeout);
  if (!Number.isFinite(modelTimeout) || modelTimeout <= 0 || modelTimeout > 300) {
    errors.modelTimeout = '超时需在 1–300 秒之间';
  }
  const approvalTimeout = Number(form.approvalTimeout);
  if (!Number.isFinite(approvalTimeout) || approvalTimeout < 10 || approvalTimeout > 3600) {
    errors.approvalTimeout = '审批超时需在 10–3600 秒之间';
  }
  if (form.approvalRules.length === 0) errors.approvalRules = '至少选择一个需要审批的工具';
  const maxUploadMb = Number(form.maxUploadMb);
  if (!Number.isFinite(maxUploadMb) || maxUploadMb < 1 || maxUploadMb > 200) {
    errors.maxUploadMb = '上传上限需在 1–200 MB 之间';
  }
  const chain = form.fallbackChain
    .split(',')
    .map((item) => item.trim())
    .filter(Boolean);
  if (chain.length > 8) errors.fallbackChain = '降级链最多 8 项';
  return errors;
}

/** 表单是否与后端配置一致（保存按钮可用性）。 */
export function isSettingsDirty(settings: SettingsOut, form: FormState): boolean {
  const base = toSettingsForm(settings);
  return (
    base.engine !== form.engine ||
    base.provider !== form.provider ||
    base.modelName !== form.modelName ||
    base.mailTo !== form.mailTo ||
    base.mockMode !== form.mockMode ||
    base.modelTimeout !== form.modelTimeout ||
    base.approvalTimeout !== form.approvalTimeout ||
    base.maxUploadMb !== form.maxUploadMb ||
    base.fallbackChain !== form.fallbackChain ||
    base.approvalRules.slice().sort().join(',') !== form.approvalRules.slice().sort().join(',')
  );
}
