/**
 * 导入技能引导：不能只弹系统文件框，得先把「文件长什么样」交给用户。
 * 文案目标是「照做就行」——所以断言的是步骤与示例，不锁具体措辞以外的术语。
 */
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { SkillImportGuide } from './SkillImportGuide';

describe('SkillImportGuide', () => {
  it('三步流程与示例都在，主操作不藏在底部工具条', () => {
    render(
      <SkillImportGuide onClose={() => {}} onImport={() => {}} importing={false} notice={null} />,
    );

    expect(screen.getByRole('dialog')).toBeTruthy();
    expect(screen.getByText('下一张空便签')).toBeTruthy();
    expect(screen.getByText('照着高亮的三行，改成你自己的话')).toBeTruthy();
    expect(screen.getByText('把这个文件选进来')).toBeTruthy();
    expect(screen.getByRole('button', { name: /下载便签/ })).toBeTruthy();
    // 第 3 步的主按钮就在正文里，读完不用再往下找
    expect(screen.getByRole('button', { name: /选文件导入/ })).toBeTruthy();
    // 示例里给出可以直接照抄的写法
    expect(screen.getByText('title: 周报小助手')).toBeTruthy();
  });

  it('不讲实现细节：术语收进「进阶」折叠区', () => {
    render(
      <SkillImportGuide onClose={() => {}} onImport={() => {}} importing={false} notice={null} />,
    );

    // 主流程不提 frontmatter / Markdown
    expect(screen.queryByText(/frontmatter/i)).toBeNull();
    expect(screen.queryByText(/Markdown/)).toBeNull();
    // 可选项默认折叠着
    const details = document.querySelector('details');
    expect(details?.open).toBe(false);
    expect(details?.textContent).toContain('category');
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
