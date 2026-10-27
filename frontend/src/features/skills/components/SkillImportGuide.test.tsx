/**
 * 导入技能引导：不能只弹系统文件框，得先把「文件长什么样」交给用户。
 */
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { SkillImportGuide } from './SkillImportGuide';

describe('SkillImportGuide', () => {
  it('给出三步流程与可下载的模板', () => {
    render(
      <SkillImportGuide onClose={() => {}} onImport={() => {}} importing={false} notice={null} />,
    );

    expect(screen.getByRole('dialog')).toBeTruthy();
    expect(screen.getByText('下载一份模板')).toBeTruthy();
    expect(screen.getByText('改头部四行，再写做法')).toBeTruthy();
    expect(screen.getByText('选文件导入，立刻生效')).toBeTruthy();
    expect(screen.getByRole('button', { name: /下载 SKILL.md 模板/ })).toBeTruthy();
  });

  it('选中文件就把文件交给导入流程', () => {
    const onImport = vi.fn();
    render(
      <SkillImportGuide onClose={() => {}} onImport={onImport} importing={false} notice={null} />,
    );

    const input = document.querySelector('input[type="file"]') as HTMLInputElement;
    const file = new File(['# skill'], 'SKILL.md', { type: 'text/markdown' });
    fireEvent.change(input, { target: { files: [file] } });

    expect(onImport).toHaveBeenCalledWith(file);
    expect(screen.getByText('SKILL.md')).toBeTruthy();
  });

  it('导入结果就地显示：成功给技能名，失败给原因', () => {
    const { unmount } = render(
      <SkillImportGuide
        onClose={() => {}}
        onImport={() => {}}
        importing={false}
        notice="已导入「周报助手」"
      />,
    );
    expect(screen.getByText('已导入「周报助手」')).toBeTruthy();
    unmount();

    render(
      <SkillImportGuide
        onClose={() => {}}
        onImport={() => {}}
        importing={false}
        notice="导入失败：已有同名技能"
      />,
    );
    expect(screen.getByText(/导入失败：已有同名技能/)).toBeTruthy();
  });
});
