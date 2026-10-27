import { useRef, useState } from 'react';
import { IconCheck, IconDownload, IconFile, IconSpinner } from '../../../shared/ui/Icons';
import { Button, Modal } from '../../../shared/ui/primitives';
import type { ReactNode } from 'react';

/**
 * 「导入技能」的新手引导。
 *
 * 之前点「导入技能」直接弹系统文件选择框：用户手里没有符合格式的文件，
 * 也不知道 SKILL.md 该写成什么样，等于把门槛留给了用户。
 *
 * 现在把流程拆成三步，并且给了能直接下载的模板：
 *   1. 先下载模板（一个真实可编辑的 SKILL.md）
 *   2. 改四行头部信息 + 写做法（字段含义就地解释）
 *   3. 选文件导入，结果就在弹窗里给（成功给技能名，失败给原因）
 *
 * 另一条更省事的路也写清楚了：技能库里的内置技能点「添加」即可，不用导入。
 */

const TEMPLATE = `---
name: my-skill
title: 我的技能
description: 一句话说明这个技能解决什么问题、产出什么
triggers: [关键词1, 关键词2]
category: 办公文档
icon: doc
enabled: true
---

# 技能：我的技能

## 适用场景

用户让我做什么的时候该用它（写具体一点，模型按这段判断要不要用）。

## 做法

1. 第一步做什么
2. 第二步做什么
3. 怎么检查结果对不对

## 禁止事项

- 不要编造材料里没有的事实
- 不要改动用户原始文件
`;

const CATEGORIES = '办公文档 / 表格数据 / 会议协作 / 内容写作 / 文件处理';
const GLYPHS = 'doc / sheet / minutes / retro / shield / book / terminal / folder / list / puzzle';

export function SkillImportGuide({
  onClose,
  onImport,
  importing,
  notice,
}: {
  onClose: () => void;
  onImport: (file: File) => void;
  importing: boolean;
  /** 导入结果（成功给技能名，失败给原因），由 useSkills 统一给 */
  notice: string | null;
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [fileName, setFileName] = useState<string | null>(null);

  const downloadTemplate = () => {
    const blob = new Blob([TEMPLATE], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = 'SKILL.md';
    link.click();
    URL.revokeObjectURL(url);
  };

  const failed = notice?.startsWith('导入失败') ?? false;

  return (
    <Modal
      title="导入技能"
      onClose={onClose}
      footer={
        <>
          <Button variant="ghost" size="sm" onClick={onClose}>
            关闭
          </Button>
          <Button
            variant="primary"
            size="sm"
            disabled={importing}
            onClick={() => inputRef.current?.click()}
            leading={importing ? <IconSpinner size={13} /> : <IconFile size={13} />}
          >
            {importing ? '正在导入…' : '选择 SKILL.md'}
          </Button>
        </>
      }
    >
      <input
        ref={inputRef}
        type="file"
        accept=".md,.markdown"
        className="hidden"
        onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = '';
          if (!file) return;
          setFileName(file.name);
          onImport(file);
        }}
      />

      <ol className="space-y-2.5">
        <Step index={1} title="下载一份模板">
          <p className="text-caption leading-relaxed text-muted">
            技能就是一个 Markdown 文件，开头几行写「叫什么、什么时候用」，后面写做法。
          </p>
          <Button
            variant="secondary"
            size="sm"
            className="mt-1.5"
            onClick={downloadTemplate}
            leading={<IconDownload size={12} />}
          >
            下载 SKILL.md 模板
          </Button>
        </Step>

        <Step index={2} title="改头部四行，再写做法">
          <ul className="space-y-1 text-caption leading-relaxed text-muted">
            <li>
              <code className="rounded bg-surface-sunken px-1">title</code> 显示在技能库里的名字；{' '}
              <code className="rounded bg-surface-sunken px-1">description</code> 一句话说清产出。
            </li>
            <li>
              <code className="rounded bg-surface-sunken px-1">triggers</code>{' '}
              是触发词，用户这么说话时才会用上它。
            </li>
            <li>
              <code className="rounded bg-surface-sunken px-1">category</code> 可选：{CATEGORIES}。
            </li>
            <li>
              <code className="rounded bg-surface-sunken px-1">icon</code> 可选：{GLYPHS}。
            </li>
          </ul>
        </Step>

        <Step index={3} title="选文件导入，立刻生效">
          <p className="text-caption leading-relaxed text-muted">
            选中后会复制进技能目录并默认启用，下面的「技能」列表里马上能看到它。
          </p>
          {fileName ? (
            <p className="mt-1.5 flex items-center gap-1.5 text-caption text-ink-soft">
              <IconFile size={12} className="shrink-0 text-faint" />
              <span className="truncate">{fileName}</span>
            </p>
          ) : null}
          {notice ? (
            <p
              className={`mt-1.5 flex items-start gap-1.5 rounded-control px-2 py-1.5 text-caption ${
                failed ? 'bg-danger-soft text-danger' : 'bg-ok-soft text-ok'
              }`}
            >
              {failed ? null : <IconCheck size={12} className="mt-0.5 shrink-0" />}
              <span>{notice}</span>
            </p>
          ) : null}
        </Step>
      </ol>

      <p className="mt-3 border-t border-line pt-2.5 text-[11px] leading-relaxed text-faint">
        不想自己写也可以：技能库里已经内置 6 个技能（周报、会议纪要、数据速读…），
        点「添加」就能用，不用导入。
      </p>
    </Modal>
  );
}

function Step({ index, title, children }: { index: number; title: string; children: ReactNode }) {
  return (
    <li className="flex gap-2.5">
      <span className="mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-full bg-brand-soft text-[11px] font-semibold text-brand-strong">
        {index}
      </span>
      <div className="min-w-0 flex-1">
        <div className="text-mini font-medium text-ink">{title}</div>
        <div className="mt-0.5">{children}</div>
      </div>
    </li>
  );
}
