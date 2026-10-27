/**
 * 输入框技能弹层：勾选启用 / 删除二次确认 / 导入引导入口 / Esc 关闭。
 * 这些动作都会改后端状态，交互上要防手滑（删除必须点两下）。
 */
import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { SkillsMenu } from './SkillsMenu';
import type { SkillItem } from '../api';

function makeSkill(overrides: Partial<SkillItem> = {}): SkillItem {
  return {
    name: '周报助手',
    title: '周报助手',
    description: '按周报骨架整理材料',
    triggers: ['周报'],
    enabled: true,
    category: '办公文档',
    icon: 'doc',
    badge: '',
    content_chars: 320,
    ...overrides,
  };
}

function renderMenu(props: Partial<React.ComponentProps<typeof SkillsMenu>> = {}) {
  const handlers = {
    onToggle: vi.fn(),
    onRemove: vi.fn(),
    onImportGuide: vi.fn(),
  };
  render(
    <MemoryRouter>
      <SkillsMenu
        items={[makeSkill()]}
        status="ready"
        promptChars={1360}
        busyName={null}
        notice={null}
        {...handlers}
        {...props}
      />
    </MemoryRouter>,
  );
  return handlers;
}

function openPanel() {
  fireEvent.click(screen.getByRole('button', { name: /技能/ }));
  return screen.getByRole('dialog', { name: '技能' });
}

describe('SkillsMenu', () => {
  it('默认收起，点开才显示技能与提示词字数', () => {
    renderMenu();
    expect(screen.queryByRole('dialog', { name: '技能' })).toBeNull();

    const panel = openPanel();
    expect(panel).toBeTruthy();
    expect(screen.getByText('周报助手')).toBeTruthy();
    expect(screen.getByText(/1\/1 启用 · 提示词 1360 字/)).toBeTruthy();
    expect(screen.getByRole('link', { name: /管理/ })).toBeTruthy();
  });

  it('勾选复选框立刻回调启停', () => {
    const { onToggle } = renderMenu();
    openPanel();

    fireEvent.click(screen.getByLabelText('启用技能 周报助手'));
    expect(onToggle).toHaveBeenCalledWith('周报助手', false);
  });

  it('删除要点两下：先确认再删', () => {
    const { onRemove } = renderMenu();
    openPanel();

    fireEvent.click(screen.getByRole('button', { name: '删除技能 周报助手' }));
    expect(onRemove).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: '删除' }));
    expect(onRemove).toHaveBeenCalledWith('周报助手');
  });

  it('取消删除不会回调', () => {
    const { onRemove } = renderMenu();
    openPanel();

    fireEvent.click(screen.getByRole('button', { name: '删除技能 周报助手' }));
    fireEvent.click(screen.getByRole('button', { name: '取消' }));
    expect(onRemove).not.toHaveBeenCalled();
    expect(screen.getByRole('button', { name: '删除技能 周报助手' })).toBeTruthy();
  });

  it('点「导入技能」走引导，不在弹层里直接弹系统文件框', () => {
    const { onImportGuide } = renderMenu();
    openPanel();

    // 直接弹文件框等于把「文件该长什么样」的门槛留给了用户，导入要先给引导
    expect(document.querySelector('input[type="file"]')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: '导入技能' }));
    expect(onImportGuide).toHaveBeenCalledTimes(1);
    // 引导是独立弹窗，技能弹层自己先收起，避免两个浮层叠着
    expect(screen.queryByRole('dialog', { name: '技能' })).toBeNull();
  });

  it('没有技能时给导入提示', () => {
    renderMenu({ items: [] });
    openPanel();
    expect(screen.getByText(/还没有技能，点下面「导入技能」建一个试试/)).toBeTruthy();
  });

  it('按 Esc 收起面板', () => {
    renderMenu();
    openPanel();
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(screen.queryByRole('dialog', { name: '技能' })).toBeNull();
  });
});
