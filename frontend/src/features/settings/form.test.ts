import { describe, expect, it } from 'vitest';
import { validateSettings, toSettingsForm } from './form';
import type { FormState } from './form';

const base: FormState = {
  engine: 'real',
  provider: 'deepseek',
  modelName: 'deepseek-chat',
  mailTo: 'me@example.com',
  mockMode: true,
  modelTimeout: '20',
  approvalTimeout: '180',
  approvalRules: ['mail.send'],
  maxUploadMb: '20',
  fallbackChain: 'deepseek,qwen,glm,mock',
};

describe('settings form', () => {
  it('合法表单无错误', () => {
    expect(validateSettings(base)).toEqual({});
  });

  it('非法 engine 给出字段错误', () => {
    const errors = validateSettings({ ...base, engine: 'unknown' as FormState['engine'] });
    expect(errors.engine).toBeTruthy();
  });

  it('邮箱/超时/审批工具非法时给出字段错误', () => {
    const errors = validateSettings({
      ...base,
      mailTo: 'not-an-email',
      modelTimeout: '0',
      approvalTimeout: '5',
      approvalRules: [],
      maxUploadMb: '0',
    });
    expect(errors.mailTo).toBeTruthy();
    expect(errors.modelTimeout).toBeTruthy();
    expect(errors.approvalTimeout).toBeTruthy();
    expect(errors.approvalRules).toBeTruthy();
    expect(errors.maxUploadMb).toBeTruthy();
  });

  it('toForm 把后端配置转成表单值', () => {
    const form = toSettingsForm({
      trace_id: 't',
      engine: 'real',
      approval_rules: ['mail.send', 'file.delete'],
      mock_mode: false,
      model_provider: 'glm',
      model_name: 'glm-4',
      mail_to: 'a@b.com',
      model_timeout_seconds: 30,
      approval_timeout_seconds: 120,
      fallback_chain: [],
      database_url: '',
      upload_dir: '',
      artifact_dir: '',
      max_upload_mb: 20,
      feature_flags: {},
      sources: {},
      env_hints: {},
      secrets: {},
      log_level: 'INFO',
      environment: 'test',
    });
    expect(form).toMatchObject({
      engine: 'real',
      provider: 'glm',
      modelName: 'glm-4',
      mailTo: 'a@b.com',
      mockMode: false,
      modelTimeout: '30',
      approvalTimeout: '120',
    });
    expect(form.approvalRules).toEqual(['mail.send', 'file.delete']);
  });
});
