/**
 * 模型列表：界面用「deepseek harness / WorkBuddy」这类可读名，
 * 但真正传给后端/选择的仍是 provider 标识。
 */
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { ModelListCard } from './ModelListCard';
import type { ModelOut } from '../api';

function model(overrides: Partial<ModelOut> & Pick<ModelOut, 'provider'>): ModelOut {
  return {
    id: `env:${overrides.provider}`,
    base_url: 'https://api.deepseek.com/v1',
    model: 'deepseek-chat',
    api_key_ref: `env:${overrides.provider.toUpperCase()}_API_KEY`,
    configured: true,
    enabled: true,
    priority: 0,
    builtin: true,
    last_probe: null,
    extra: {},
    ...overrides,
  } as ModelOut;
}

const MODELS: ModelOut[] = [
  model({ provider: 'deepseek' }),
  model({
    provider: 'workbuddy',
    base_url: '',
    model: 'workbuddy-chat',
    configured: false,
    api_key_ref: 'env:WORKBUDDY_API_KEY',
  }),
];

function renderCard(overrides: Partial<Parameters<typeof ModelListCard>[0]> = {}) {
  const props = {
    models: MODELS,
    testing: null,
    testResult: {},
    keyNotice: null,
    onSelect: vi.fn(),
    onTest: vi.fn(),
    onAddKey: vi.fn(),
    onEditEndpoint: vi.fn(),
    ...overrides,
  };
  render(<ModelListCard {...props} />);
  return props;
}

describe('ModelListCard', () => {
  it('按可读名展示供应商，deepseek 显示为 deepseek harness', () => {
    renderCard();
    expect(screen.getByText('deepseek harness')).toBeTruthy();
    expect(screen.getByText('WorkBuddy')).toBeTruthy();
    // 标识本身不再出现在标题行
    expect(screen.queryByText('deepseek')).toBeNull();
  });

  it('WorkBuddy 没填接口时提示的是「缺地址」，并给出填接口入口', () => {
    const props = renderCard();
    expect(screen.getByText('接口地址待填')).toBeTruthy();
    expect(screen.getByText(/还差接口地址/)).toBeTruthy();

    fireEvent.click(screen.getByRole('button', { name: /设置 WorkBuddy 的接口地址/ }));
    expect(props.onEditEndpoint).toHaveBeenCalledWith(
      expect.objectContaining({ provider: 'workbuddy' }),
    );
  });

  it('已填接口的供应商显示地址本身，按钮变成「改」', () => {
    renderCard();
    expect(screen.getByText('https://api.deepseek.com/v1')).toBeTruthy();
    expect(screen.getByRole('button', { name: /设置 deepseek harness 的接口地址/ })).toBeTruthy();
  });

  it('选择时回传的是原始 provider 标识（不是展示名）', () => {
    const props = renderCard();
    fireEvent.click(screen.getByRole('button', { name: '选择 WorkBuddy' }));
    expect(props.onSelect).toHaveBeenCalledWith(expect.objectContaining({ provider: 'workbuddy' }));
  });
});
