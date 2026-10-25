/**
 * 技能页：管理已安装技能（启用/停用 / 删除 / 导入），内置规范包收在同一个框里。
 *
 * 技能与规范包的区别（页面上也要说清）：
 * - 技能 = 用户/团队沉淀的做法（一个文件夹一份 SKILL.md），启用后进 system prompt 常驻；
 * - 规范包 = 内置的专业规范（排版、表格、比对…），按本轮需求自动挑 1–2 段，不常驻、不占上下文。
 *
 * 布局取舍（用户反馈）：
 * - 规范包不再单独拎成一节，跟技能放同一个卡片框里，框内分段——都属于「Agent 会参考的东西」，
 *   分成两块反而要来回看；
 * - 启用/停用从复选框改成按钮：复选框只能表达「当前是什么」，按钮直接表达「点了会怎样」。
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import {
  IconChevronRight,
  IconPlus,
  IconRefresh,
  IconSparkle,
  IconSpinner,
  IconTrash,
} from '../../shared/ui/Icons';
import { PageShell } from '../../shared/ui/PageShell';
import {
  Badge,
  Button,
  Card,
  CardError,
  CardLoading,
  IconButton,
} from '../../shared/ui/primitives';
import { promptPacksApi } from './api';
import { useSkills } from './useSkills';
import type { PromptPack, SkillItem } from './api';

function SkillRow({
  skill,
  busy,
  onToggle,
  onRemove,
}: {
  skill: SkillItem;
  busy: boolean;
  onToggle: (enabled: boolean) => void;
  onRemove: () => void;
}) {
  const [confirming, setConfirming] = useState(false);

  return (
    <li className="flex items-start gap-2.5 px-3 py-2.5 transition-colors hover:bg-surface-hover">
      <span className="mt-0.5 grid h-7 w-7 shrink-0 place-items-center rounded-full bg-brand-soft text-brand">
        <IconSparkle size={14} />
      </span>

      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-1.5">
          <h3 className="truncate text-mini font-semibold text-ink">{skill.name}</h3>
          <Badge tone={skill.enabled ? 'ok' : 'neutral'}>
            {skill.enabled ? '已启用' : '已停用'}
          </Badge>
        </div>
        <p className="mt-0.5 line-clamp-2 text-caption text-muted">
          {skill.description || '这个技能没有写说明。'}
        </p>
        {skill.triggers.length > 0 ? (
          <div className="mt-1 flex flex-wrap gap-1">
            {skill.triggers.slice(0, 6).map((trigger) => (
              <span
                key={trigger}
                className="rounded-full bg-surface-sunken px-1.5 py-px text-[10px] text-muted"
              >
                {trigger}
              </span>
            ))}
          </div>
        ) : null}
        <p className="mt-1 text-caption text-faint">
          提示词 {skill.content_chars} 字 · 启用后常驻 system prompt，会占用每轮上下文
        </p>
      </div>

      <div className="flex shrink-0 items-center gap-1">
        {busy ? (
          <IconSpinner size={13} className="text-muted" />
        ) : (
          <Button
            size="sm"
            variant={skill.enabled ? 'secondary' : 'primary'}
            className="h-7 px-2 text-caption"
            aria-pressed={skill.enabled}
            onClick={() => onToggle(!skill.enabled)}
          >
            {skill.enabled ? '停用' : '启用'}
          </Button>
        )}
        {confirming ? (
          <span className="flex items-center gap-1">
            <button
              type="button"
              onClick={() => {
                setConfirming(false);
                onRemove();
              }}
              className="rounded-full bg-danger-soft px-2 py-0.5 text-caption font-medium text-danger"
            >
              删除
            </button>
            <button
              type="button"
              onClick={() => setConfirming(false)}
              className="rounded-full px-2 py-0.5 text-caption text-muted hover:bg-surface-hover"
            >
              取消
            </button>
          </span>
        ) : (
          <IconButton
            label={`删除技能 ${skill.name}`}
            className="h-6 w-6 shrink-0"
            disabled={busy}
            onClick={() => setConfirming(true)}
          >
            <IconTrash size={13} />
          </IconButton>
        )}
      </div>
    </li>
  );
}

export function SkillsPage() {
  const skills = useSkills();
  const [packs, setPacks] = useState<PromptPack[]>([]);
  const [packsOpen, setPacksOpen] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  const loadPacks = useCallback(async () => {
    try {
      const response = await promptPacksApi.list();
      setPacks(response.data);
    } catch {
      // 规范包只是展示用，读失败不影响技能管理
      setPacks([]);
    }
  }, []);

  useEffect(() => {
    void loadPacks();
  }, [loadPacks]);

  const enabledCount = skills.items.filter((item) => item.enabled).length;

  return (
    <PageShell
      title="技能"
      description="技能是可复用的做法包：点「启用」后写进系统提示词，Agent 按需参考。内置规范包在同一个框里，由系统按需求自动匹配、不常驻。"
      actions={
        <span className="flex items-center gap-2">
          <input
            ref={fileRef}
            type="file"
            accept=".md,.markdown"
            className="hidden"
            onChange={(event) => {
              const file = event.target.files?.[0];
              event.target.value = '';
              if (file) void skills.importFile(file);
            }}
          />
          <Button
            variant="secondary"
            size="sm"
            onClick={() => fileRef.current?.click()}
            leading={<IconPlus size={13} />}
          >
            导入技能
          </Button>
          <Button
            variant="secondary"
            size="sm"
            onClick={skills.reload}
            leading={<IconRefresh size={13} />}
          >
            刷新
          </Button>
        </span>
      }
    >
      {skills.notice ? (
        <p className="mb-3 rounded-control border border-brand-line bg-brand-soft px-3 py-1.5 text-caption text-brand-strong">
          {skills.notice}
        </p>
      ) : null}

      {skills.status === 'loading' ? (
        <CardLoading label="正在读取技能…" />
      ) : skills.status === 'error' ? (
        <CardError message={skills.error ?? '读取失败'} onRetry={skills.reload} />
      ) : (
        // 一个框装下「技能 + 规范包」：框内用分隔线分段，不再各占一块
        <Card className="overflow-hidden">
          <header className="flex items-center gap-2 border-b border-line px-3 py-2">
            <h2 className="text-mini font-semibold text-ink">已安装技能</h2>
            <Badge tone="neutral">
              {enabledCount} / {skills.items.length} 启用
            </Badge>
            <span className="ml-auto text-caption text-faint">
              系统提示词共 {skills.promptChars} 字
            </span>
          </header>

          {skills.items.length === 0 ? (
            <div className="px-4 py-8 text-center">
              <p className="text-mini font-medium text-ink">还没有安装技能</p>
              <p className="mt-1 text-caption text-muted">
                点右上角「导入技能」上传一个 SKILL.md；也可以把技能文件夹放到后端的{' '}
                <code className="font-mono">app/skills/&lt;名称&gt;/</code> 目录再刷新。
              </p>
            </div>
          ) : (
            <ul className="divide-y divide-line">
              {skills.items.map((skill) => (
                <SkillRow
                  key={skill.name}
                  skill={skill}
                  busy={skills.busyName === skill.name}
                  onToggle={(enabled) => void skills.toggle(skill.name, enabled)}
                  onRemove={() => void skills.remove(skill.name)}
                />
              ))}
            </ul>
          )}

          {/* 规范包：同一个框里的下半段，折叠着也不跳出这个框 */}
          <div className="border-t border-line">
            <button
              type="button"
              onClick={() => setPacksOpen((value) => !value)}
              aria-expanded={packsOpen}
              className="flex w-full items-center gap-2 px-3 py-2 text-left transition-colors hover:bg-surface-hover"
            >
              <IconChevronRight
                size={12}
                className={`shrink-0 text-muted transition-transform ${packsOpen ? 'rotate-90' : ''}`}
              />
              <h2 className="text-mini font-semibold text-ink">内置规范包</h2>
              <Badge tone="brand">{packs.length} 段</Badge>
              <span className="ml-auto truncate text-caption text-faint">
                每轮按需求自动匹配 1–2 段，不常驻
              </span>
            </button>

            {packsOpen ? (
              <ul className="divide-y divide-line border-t border-line bg-surface-sunken/40">
                {packs.map((pack) => (
                  <li key={pack.id} className="flex items-start gap-2 px-3 py-2">
                    <IconSparkle size={12} className="mt-1 shrink-0 text-brand" />
                    <div className="min-w-0 flex-1">
                      <p className="text-caption font-medium text-ink">{pack.title}</p>
                      <p className="mt-0.5 truncate text-caption text-faint">
                        触发词：{pack.keywords.slice(0, 8).join('、') || '—'}
                      </p>
                    </div>
                    <span className="shrink-0 text-caption tabular-nums text-faint">
                      {pack.chars} 字
                    </span>
                  </li>
                ))}
                {packs.length === 0 ? (
                  <p className="px-3 py-4 text-caption text-faint">
                    没有读到规范包（检查后端 prompts/packs 目录）。
                  </p>
                ) : null}
              </ul>
            ) : null}
          </div>
        </Card>
      )}
    </PageShell>
  );
}
