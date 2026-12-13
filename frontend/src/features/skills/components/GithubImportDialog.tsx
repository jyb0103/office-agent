/**
 * 「从 GitHub 导入技能」弹窗。
 *
 * 为什么要单独一步「检查」：技能正文会进系统提示词，等于让外部作者的话
 * 对 agent 发号施令。所以先拉下来看审查结论（有没有危险指令、有没有越权
 * 话术、体量多大），人看过再决定装不装、装到哪。
 *
 * 视觉口径：
 * - 判定徽标的颜色只表达状态（通过 / 有提醒 / 有硬问题），不拿颜色做装饰；
 * - 章节标题 15px > 正文 13.5px > 元信息 11.5px，层级不倒挂；
 * - 一次只交一个动作：检查 → 看结论 → 导入，不把三个按钮并排摆着。
 */
import { useCallback, useState } from 'react';
import { IconAlertTriangle, IconInfo, IconSpinner } from '../../../shared/ui/Icons';
import { Button, Modal, SectionLabel } from '../../../shared/ui/primitives';
import { skillsApi } from '../api';
import type { GithubSkillItem } from '../api';

const VERDICT_STYLE: Record<
  GithubSkillItem['verdict'],
  { label: string; className: string }
> = {
  pass: { label: '通过', className: 'border-line bg-surface text-muted' },
  warn: { label: '有提醒', className: 'border-warn-line bg-warn-soft text-warn' },
  fail: { label: '有硬问题', className: 'border-danger-line bg-danger-soft text-danger' },
};

export function GithubImportDialog({
  onClose,
  onImported,
}: {
  onClose: () => void;
  onImported?: (message: string) => void;
}) {
  const [repo, setRepo] = useState('remotion-dev/skills');
  const [skill, setSkill] = useState('');
  const [target, setTarget] = useState<'catalog' | 'installed'>('catalog');
  const [checking, setChecking] = useState(false);
  const [installing, setInstalling] = useState(false);
  const [error, setError] = useState('');
  const [results, setResults] = useState<GithubSkillItem[] | null>(null);

  const run = useCallback(
    async (install: boolean) => {
      const trimmed = repo.trim();
      if (!trimmed) {
        setError('先填仓库地址');
        return;
      }
      setError('');
      if (install) setInstalling(true);
      else setChecking(true);
      try {
        const response = await skillsApi.importFromGithub(trimmed, {
          skill: skill.trim(),
          target,
          install,
        });
        const data = response.data;
        setResults(data.results);
        if (install) {
          const count = data.imported.length;
          onImported?.(
            count > 0
              ? `已导入 ${count} 个技能${target === 'catalog' ? '到技能库' : ''}`
              : '没有导入任何技能',
          );
          onClose();
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : '拉取失败');
      } finally {
        setChecking(false);
        setInstalling(false);
      }
    },
    [repo, skill, target, onClose, onImported],
  );

  const blocking = results?.filter((item) => item.verdict === 'fail') ?? [];

  return (
    <Modal
      title="从 GitHub 导入技能"
      subtitle="先审后装：技能正文会进系统提示词"
      size="lg"
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" size="sm" data-modal-close onClick={onClose}>
            关闭
          </Button>
          {results ? (
            <Button
              variant="primary"
              size="sm"
              loading={installing}
              disabled={blocking.length > 0}
              onClick={() => void run(true)}
            >
              导入{blocking.length > 0 ? `（${blocking.length} 个有硬问题）` : ''}
            </Button>
          ) : (
            <Button
              variant="primary"
              size="sm"
              loading={checking}
              onClick={() => void run(false)}
            >
              检查这些技能
            </Button>
          )}
        </>
      }
    >
      <p className="text-body leading-relaxed text-muted">
        填公开仓库地址，自动找出里面的 SKILL.md 逐个审查；有危险指令的会被拦下。
      </p>
      <p className="mt-1.5 text-note text-faint">
        点「检查」只审查、不落盘；看过结论再点「导入」。
      </p>

      <div className="mt-3.5 space-y-3">
        <label className="block">
          <span className="text-note text-faint">仓库地址</span>
          <input
            value={repo}
            onChange={(event) => setRepo(event.target.value)}
            placeholder="owner/repo"
            spellCheck={false}
            className="mt-1 w-full rounded-control border border-line bg-surface px-2.5 py-1.5 text-body text-ink outline-none placeholder:text-faint focus:border-brand-line"
          />
          <span className="mt-1 block text-micro text-faint">
            整仓 owner/repo；也认 @分支、/子目录、完整链接
          </span>
        </label>

        <label className="block">
          <span className="text-note text-faint">只导入某一个（留空则全部）</span>
          <input
            value={skill}
            onChange={(event) => setSkill(event.target.value)}
            placeholder="技能目录名，如 remotion-captions"
            spellCheck={false}
            className="mt-1 w-full rounded-control border border-line bg-surface px-2.5 py-1.5 text-body text-ink outline-none placeholder:text-faint focus:border-brand-line"
          />
        </label>

        <div>
          <span className="text-note text-faint">装到哪里</span>
          <div className="mt-1 flex flex-wrap gap-1.5">
            <button
              type="button"
              aria-pressed={target === 'catalog'}
              onClick={() => setTarget('catalog')}
              className={`rounded-full border px-2.5 py-1 text-note transition-colors ${
                target === 'catalog'
                  ? 'border-brand-line bg-brand-soft font-medium text-brand-strong'
                  : 'border-line bg-surface text-muted hover:border-line-strong hover:text-ink'
              }`}
            >
              先进技能库
            </button>
            <button
              type="button"
              aria-pressed={target === 'installed'}
              onClick={() => setTarget('installed')}
              className={`rounded-full border px-2.5 py-1 text-note transition-colors ${
                target === 'installed'
                  ? 'border-brand-line bg-brand-soft font-medium text-brand-strong'
                  : 'border-line bg-surface text-muted hover:border-line-strong hover:text-ink'
              }`}
            >
              直接装上并启用
            </button>
          </div>
          <span className="mt-1 block text-micro text-faint">
            技能库里的技能，再点「添加」才进提示词。
          </span>
        </div>
      </div>

      {error ? (
        <p className="mt-3 rounded-control border border-danger-line bg-danger-soft px-3 py-2 text-note text-danger">
          {error}
        </p>
      ) : null}

      {checking ? (
        <p className="mt-3 flex items-center gap-2 text-note text-muted">
          <IconSpinner size={13} />
          正在拉取并审查…
        </p>
      ) : null}

      {results ? (
        <div className="mt-4">
          <SectionLabel>审查结论</SectionLabel>
          {results.length === 0 ? (
            <p className="mt-2 rounded-control border border-dashed border-line px-3 py-6 text-center text-caption text-faint">
              这个仓库里没找到 SKILL.md。
            </p>
          ) : (
            <ul className="mt-2 space-y-1.5">
              {results.map((item) => {
                const tone = VERDICT_STYLE[item.verdict];
                return (
                  <li
                    key={item.name}
                    className="rounded-control border border-line bg-surface px-3 py-2.5"
                  >
                    <div className="flex items-center gap-2">
                      <span
                        className={`shrink-0 rounded-full border px-2 py-0.5 text-micro ${tone.className}`}
                      >
                        {tone.label}
                      </span>
                      <span className="min-w-0 flex-1 truncate text-body text-ink">
                        {item.title || item.name}
                      </span>
                      <span className="shrink-0 tabular-nums text-micro text-faint">
                        {item.content_chars} 字
                      </span>
                    </div>
                    {item.description ? (
                      <p className="mt-1 line-clamp-2 text-note leading-relaxed text-muted">
                        {item.description}
                      </p>
                    ) : null}
                    {item.triggers.length > 0 ? (
                      <p className="mt-1 text-micro text-faint">
                        命中说法：{item.triggers.join('、')}
                      </p>
                    ) : null}
                    {item.license ? (
                      <p className="mt-0.5 text-micro text-faint">许可证：{item.license}</p>
                    ) : null}
                    {item.dependencies && item.dependencies.length > 0 ? (
                      <p className="mt-0.5 text-micro text-faint">
                        一并拉下的依赖：{item.dependencies.join('、')}
                      </p>
                    ) : null}
                    {item.missing_dependencies && item.missing_dependencies.length > 0 ? (
                      <p className="mt-0.5 text-micro text-danger">
                        有 {item.missing_dependencies.length} 个引用没拉下来：{' '}
                        {item.missing_dependencies.join('、')}
                      </p>
                    ) : null}
                    {item.issues.length > 0 ? (
                      <ul className="mt-1.5 space-y-0.5">
                        {item.issues.map((issue, index) => (
                          <li
                            key={`${item.name}-${index}`}
                            className="flex items-start gap-1.5 text-note text-muted"
                          >
                            <IconInfo size={12} className="mt-0.5 shrink-0 text-faint" />
                            <span>{issue.message}</span>
                          </li>
                        ))}
                      </ul>
                    ) : null}
                    {item.skipped ? (
                      <p className="mt-1 text-note text-faint">没装上：{item.skipped}</p>
                    ) : null}
                  </li>
                );
              })}
            </ul>
          )}
          {blocking.length > 0 ? (
            <p className="mt-2 flex items-start gap-1.5 text-note text-danger">
              <IconAlertTriangle size={13} className="mt-0.5 shrink-0" />
              <span>
                有 {blocking.length} 个技能存在硬问题，不能导入。换别的技能，或先去上游看看。
              </span>
            </p>
          ) : null}
        </div>
      ) : null}
    </Modal>
  );
}
