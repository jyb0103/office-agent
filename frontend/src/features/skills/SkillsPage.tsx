/**
 * 技能页：管理已安装技能（启用/停用 / 删除 / 导入），内置规范包收在同一片网格里。
 *
 * 技能与规范包的区别（页面上也要说清）：
 * - 技能 = 用户/团队沉淀的做法（一个文件夹一份 SKILL.md），启用后进 system prompt 常驻；
 * - 规范包 = 内置的专业规范（排版、表格、比对…），按本轮需求自动挑 1–2 段，不常驻、不占上下文。
 *
 * 布局取舍（用户反馈）：
 * - 一个技能不再横着占满整行：改成和右栏产物同量级的卡片（约 270–300px），
 *   按 auto-fill 网格铺开——技能只会越来越多，一行一个的话列表会变得又长又空；
 * - 规范包跟技能在同一片网格里（同款卡片），不再单独拎成一节；展开时才横跨整行列明细；
 * - 启用/停用从复选框改成按钮：复选框只能表达「当前是什么」，按钮直接表达「点了会怎样」。
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import {
  IconBook,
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

/**
 * 卡片宽度参照右栏产物条目（≈300px）：宽屏一行能放四张，窄屏自动减列。
 * 用 auto-fill 而不是固定断点，技能数量变化时只是自然换行，不会撑出空白。
 */
const GRID_CLASS = 'grid grid-cols-[repeat(auto-fill,minmax(268px,1fr))] gap-2.5';

function SkillCard({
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
    <Card as="article" className="flex flex-col p-3 transition-colors hover:border-line-strong">
      <div className="flex items-start gap-2">
        <span className="mt-0.5 grid h-6 w-6 shrink-0 place-items-center rounded-[6px] bg-brand-soft text-brand">
          <IconSparkle size={13} />
        </span>

        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-1.5">
            <h3
              className="min-w-0 flex-1 truncate text-caption font-semibold text-ink"
              title={skill.name}
            >
              {skill.name}
            </h3>
            <Badge tone={skill.enabled ? 'ok' : 'neutral'} className="shrink-0">
              {skill.enabled ? '已启用' : '已停用'}
            </Badge>
          </div>
          <p className="mt-1 line-clamp-2 min-h-[2.6em] text-caption leading-snug text-muted">
            {skill.description || '这个技能没有写说明。'}
          </p>
        </div>

        {/* 删除放右上角：卡片窄，塞进底部操作条会把「停用」挤掉 */}
        {confirming ? null : (
          <IconButton
            label={`删除技能 ${skill.name}`}
            className="h-6 w-6 shrink-0"
            disabled={busy}
            onClick={() => setConfirming(true)}
          >
            <IconTrash size={12} />
          </IconButton>
        )}
      </div>

      {skill.triggers.length > 0 ? (
        <div className="mt-1.5 flex flex-wrap gap-1">
          {skill.triggers.slice(0, 3).map((trigger) => (
            <span
              key={trigger}
              className="rounded-full bg-surface-sunken px-1.5 py-px text-[10px] text-muted"
            >
              {trigger}
            </span>
          ))}
          {skill.triggers.length > 3 ? (
            <span className="px-0.5 py-px text-[10px] text-faint">
              +{skill.triggers.length - 3}
            </span>
          ) : null}
        </div>
      ) : null}

      {/* 底部用 mt-auto 贴底：同一行卡片描述长短不一也能对齐操作区 */}
      <div className="mt-auto flex items-center gap-1.5 border-t border-line pt-2">
        {confirming ? (
          <>
            <span className="text-[10px] text-muted">删除这个技能？</span>
            <button
              type="button"
              onClick={() => {
                setConfirming(false);
                onRemove();
              }}
              className="ml-auto rounded-full bg-danger-soft px-1.5 py-0.5 text-[10px] font-medium text-danger hover:bg-danger-soft/70"
            >
              删除
            </button>
            <button
              type="button"
              onClick={() => setConfirming(false)}
              className="rounded-full px-1.5 py-0.5 text-[10px] text-muted hover:bg-surface-hover"
            >
              取消
            </button>
          </>
        ) : (
          <>
            <span className="text-[10px] tabular-nums text-faint">
              提示词 {skill.content_chars} 字
            </span>
            <span className="ml-auto">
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
            </span>
          </>
        )}
      </div>
    </Card>
  );
}

/** 规范包：平时是网格里的一格（跟技能同款），展开后横跨整行列明细。 */
function PacksCard({
  packs,
  open,
  onToggle,
}: {
  packs: PromptPack[];
  open: boolean;
  onToggle: () => void;
}) {
  return (
    <Card
      as="article"
      className={`overflow-hidden transition-colors hover:border-line-strong ${
        open ? '[grid-column:1/-1]' : ''
      }`}
    >
      <button
        type="button"
        onClick={onToggle}
        aria-expanded={open}
        className="flex w-full items-start gap-2 p-3 text-left"
      >
        <span className="mt-0.5 grid h-6 w-6 shrink-0 place-items-center rounded-[6px] bg-surface-sunken text-muted">
          <IconBook size={13} />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-1.5">
            <h3 className="text-caption font-semibold text-ink">内置规范包</h3>
            <Badge tone="brand">{packs.length} 段</Badge>
          </div>
          <p className="mt-1 text-caption leading-snug text-muted">
            每轮按需求自动匹配 1–2 段，不常驻、不占上下文。
          </p>
        </div>
        <IconChevronRight
          size={12}
          className={`mt-1 shrink-0 text-muted transition-transform ${open ? 'rotate-90' : ''}`}
        />
      </button>

      {open ? (
        <ul className="grid border-t border-line bg-surface-sunken/40 sm:grid-cols-2">
          {packs.map((pack) => (
            <li
              key={pack.id}
              className="flex items-start gap-2 border-t border-line px-3 py-2 first:border-t-0 sm:[&:nth-child(2)]:border-t-0"
            >
              <IconSparkle size={11} className="mt-1 shrink-0 text-brand" />
              <div className="min-w-0 flex-1">
                <p className="text-caption font-medium text-ink">{pack.title}</p>
                <p className="mt-0.5 truncate text-[10px] text-faint">
                  触发词：{pack.keywords.slice(0, 6).join('、') || '—'}
                </p>
              </div>
              <span className="shrink-0 text-[10px] tabular-nums text-faint">{pack.chars} 字</span>
            </li>
          ))}
          {packs.length === 0 ? (
            <p className="px-3 py-4 text-caption text-faint">
              没有读到规范包（检查后端 prompts/packs 目录）。
            </p>
          ) : null}
        </ul>
      ) : null}
    </Card>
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
      description="技能是可复用的做法包：点「启用」后写进系统提示词，Agent 按需参考。内置规范包在同一片列表里，由系统按需求自动匹配、不常驻。"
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
        <>
          <div className="mb-2.5 flex items-center gap-2">
            <h2 className="text-mini font-semibold text-ink">已安装技能</h2>
            <Badge tone="neutral">
              {enabledCount} / {skills.items.length} 启用
            </Badge>
            <span className="ml-auto text-caption text-faint">
              系统提示词共 {skills.promptChars} 字
            </span>
          </div>

          <div className={GRID_CLASS} data-testid="skills-grid">
            {skills.items.length === 0 ? (
              <Card className="[grid-column:1/-1] px-4 py-6 text-center">
                <p className="text-mini font-medium text-ink">还没有安装技能</p>
                <p className="mt-1 text-caption text-muted">
                  点右上角「导入技能」上传一个 SKILL.md；也可以把技能文件夹放到后端的{' '}
                  <code className="font-mono">app/skills/&lt;名称&gt;/</code> 目录再刷新。
                </p>
              </Card>
            ) : (
              skills.items.map((skill) => (
                <SkillCard
                  key={skill.name}
                  skill={skill}
                  busy={skills.busyName === skill.name}
                  onToggle={(enabled) => void skills.toggle(skill.name, enabled)}
                  onRemove={() => void skills.remove(skill.name)}
                />
              ))
            )}

            <PacksCard
              packs={packs}
              open={packsOpen}
              onToggle={() => setPacksOpen((value) => !value)}
            />
          </div>
        </>
      )}
    </PageShell>
  );
}
