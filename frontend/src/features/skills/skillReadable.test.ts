/**
 * 技能正文可读化的用例：代码块、表格、代码密集段落都不该进界面；
 * 中文正文与标题要原样留下。这层只管展示，改坏了用户会直接看到实现细节。
 */
import { describe, expect, it } from 'vitest';
import { readableSkillBody, splitSkillSections } from './skillReadable';

const SAMPLE = [
  '# 技能：表格排版（sheet-layout）',
  '',
  '## 适用场景',
  '',
  '要交一份别人能直接算、能透视、能继续填的表格：台账、明细、汇总、对比。',
  '生成用 `code_run_python` + `xlsx_utils`（`write_grid` / `write_table` / `append_records`），改既有表先 `backup`。',
  '',
  '## 零点一、先分清记录表还是网格表',
  '',
  '| | 长什么样 | 用什么写 |',
  '|---|---|---|',
  '| 记录表 | 一行一条记录 | `write_table(headers=..., rows=...)` |',
  '',
  '**网格表必须先把格子摆满再写。** 空格子不是省略，是信息。',
  '',
  '```python',
  'rows = [["节次", "时间"]]',
  'write_grid(out, rows, sheet="课表")',
  '```',
  '',
  '## 二、列怎么定',
  '',
  '- **第一列是主键**：序号、编号、订单号。',
  '- 列名是名词：日期 / 客户 / 金额。',
].join('\n');

describe('readableSkillBody', () => {
  it('丢掉代码块与表格：界面上不出现函数签名和 python 片段', () => {
    const text = readableSkillBody(SAMPLE);
    expect(text).not.toContain('write_grid(out');
    expect(text).not.toContain('```');
    expect(text).not.toContain('| 记录表 |');
  });

  it('整段都是标识符的段落直接不要，正常中文段落留着', () => {
    const text = readableSkillBody(SAMPLE);
    // 这一行有 6 处行内代码，属于「写给模型看的实现说明」
    expect(text).not.toContain('xlsx_utils');
    expect(text).toContain('要交一份别人能直接算');
    expect(text).toContain('第一列是主键');
    expect(text).toContain('空格子不是省略，是信息');
  });

  it('标题骨架保留，段落之间留空行', () => {
    const text = readableSkillBody(SAMPLE);
    expect(text).toContain('## 适用场景');
    expect(text).toContain('## 二、列怎么定');
    expect(text).not.toMatch(/\n{3,}/);
  });

  it('提到代码的句子整句丢掉，不留下缺主语的病句', () => {
    const text = readableSkillBody('图片转文字（`paddleocr`）之后再排版。交付前再看一遍。');
    expect(text).toBe('交付前再看一遍。');
  });
});

describe('splitSkillSections', () => {
  it('按标题切段，并丢掉与弹窗标题重复的一级标题', () => {
    const sections = splitSkillSections(readableSkillBody(SAMPLE), ['表格排版', 'sheet-layout']);
    expect(sections.map((section) => section.title)).toEqual([
      '适用场景',
      '零点一、先分清记录表还是网格表',
      '二、列怎么定',
    ]);
    expect(sections[0]?.body).toContain('要交一份别人能直接算');
  });
});
