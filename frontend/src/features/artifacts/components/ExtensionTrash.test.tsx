import { fireEvent, render, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { ExtensionTrash } from './ExtensionTrash';
import type { PluginInfo } from '../../skills/usePlugins';
import type { TrashSkill } from '../../skills';

const AT = '2026-12-01T08:00:00.000Z';

function plugin(index: number): PluginInfo {
  return {
    id: `plugin-${index}`,
    title: `插件 ${index}`,
    summary: `第 ${index} 个待恢复插件`,
    detail: '',
    icon: 'folder',
    tone: 'brand',
    tools: [`tool.${index}`],
    toolDetails: [],
    highRisk: false,
    enabled: false,
    source: 'offline',
    stars: 10,
    license: 'MIT',
  };
}

function skill(index: number): TrashSkill {
  return {
    id: `skill-${index}`,
    name: `skill-${index}`,
    title: `技能 ${index}`,
    description: `第 ${index} 个待恢复技能`,
    category: '文档',
    source: 'offline',
    stars: 0,
    license: 'MIT',
    deleted_at: AT,
  };
}

function renderTrash(pluginCount: number, skillCount: number) {
  return render(
    <ExtensionTrash
      plugins={Array.from({ length: pluginCount }, (_, index) => plugin(index + 1))}
      skills={Array.from({ length: skillCount }, (_, index) => skill(index + 1))}
      onRestorePlugin={vi.fn()}
      onPurgePlugin={vi.fn()}
      onRestoreSkill={vi.fn()}
      onPurgeSkill={vi.fn()}
    />,
  );
}

describe('ExtensionTrash 六项分页', () => {
  it('插件和技能各自超过 6 个才出现翻页按钮，并且互不影响', () => {
    renderTrash(7, 6);

    const pluginPage = screen.getByTestId('plugin-trash-page');
    expect(pluginPage).toHaveAttribute('data-page', '1');
    expect(pluginPage).toHaveAttribute('data-page-total', '2');
    const pluginPageOne = pluginPage.querySelector('[aria-label^="插件回收第 1 页"]') as HTMLElement;
    expect(pluginPageOne).not.toBeNull();
    expect(within(pluginPageOne).getByText('插件 1')).toBeInTheDocument();
    expect(within(pluginPageOne).getByText('插件 6')).toBeInTheDocument();
    expect(within(pluginPageOne).queryByText('插件 7')).toBeNull();
    // 第二页已经在轨道上（为了滑动不闪），但对读屏与 Tab 是藏起来的。
    const pluginPageTwo = pluginPage.querySelector('[aria-label^="插件回收第 2 页"]') as HTMLElement;
    expect(pluginPageTwo).toHaveAttribute('aria-hidden', 'true');
    expect(within(pluginPageTwo).getByText('插件 7')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '插件回收下一页' })).toBeInTheDocument();
    expect(screen.getByLabelText('插件回收当前页')).toHaveTextContent('1/2');

    expect(screen.queryByRole('button', { name: '技能回收下一页' })).toBeNull();
    const skillPage = screen.getByTestId('skill-trash-page');
    expect(within(skillPage).getByText('技能 6')).toBeInTheDocument();
  });

  it('翻页只平移当前区块，两段页码互不影响', () => {
    renderTrash(7, 8);

    fireEvent.click(screen.getByRole('button', { name: '插件回收下一页' }));

    const pluginPage = screen.getByTestId('plugin-trash-page');
    expect(pluginPage).toHaveAttribute('data-page', '2');
    const pageOne = pluginPage.querySelector('[aria-label^="插件回收第 1 页"]') as HTMLElement;
    const pageTwo = pluginPage.querySelector('[aria-label^="插件回收第 2 页"]') as HTMLElement;
    expect(pageOne).toHaveAttribute('aria-hidden', 'true');
    expect(pageTwo).not.toHaveAttribute('aria-hidden');
    expect(within(pageTwo).getByText('插件 7')).toBeInTheDocument();

    // 技能还停在第 1 页：两段各自分页，不是共用一个页码。
    const skillPage = screen.getByTestId('skill-trash-page');
    expect(skillPage).toHaveAttribute('data-page', '1');
    expect(within(skillPage).getByText('技能 1')).toBeInTheDocument();
  });
});
