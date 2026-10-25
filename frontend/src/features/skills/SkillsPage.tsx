/**
 * 技能页：把已加载的技能列出来、开关即时生效，并展示内置的 7 段「规范包」。
 *
 * 技能与规范包的区别（页面上也要说清）：
 * - 技能 = 用户/团队沉淀的做法（一个文件夹一份 SKILL.md），开启后进 system prompt 常驻；
 * - 规范包 = 内置的专业规范（排版、表格、比对…），按本轮需求自动挑 1–2 段，不常驻、不占上下文。
 */
import { useCallback, useEffect, useMemo, useState } from 'react';
import { errorMessage } from '../../shared/lib/api';
import { IconCheck, IconRefresh, IconSparkle } from '../../shared/ui/Icons';
import { PageShell } from '../../shared/ui/PageShell';
import { Badge, Button, Card, CardError, CardLoading } from '../../shared/ui/primitives';
import { promptPacksApi, skillsApi } from './api';
import type { PromptPack, SkillItem } from './api';

function SkillCard({
  skill,
  busy,
  onToggle,
}: {
  skill: SkillItem;
  busy: boolean;
  onToggle: (enabled: boolean) => void;
}) {
  return (
    <Card className="flex flex-col gap-2 p-3">
      <div className="flex items-start gap-2">
        <span className="mt-0.5 grid h-7 w-7 shrink-0 place-items-center rounded-control bg-brand-soft text-brand">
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
        </div>
        <button
          type="button"
          role="switch"
          aria-checked={skill.enabled}
          aria-label={`${skill.enabled ? '停用' : '启用'}技能 ${skill.name}`}
          disabled={busy}
          onClick={() => onToggle(!skill.enabled)}
          className={`relative h-5 w-9 shrink-0 rounded-full border transition-colors disabled:opacity-50 ${
            skill.enabled ? 'border-brand bg-brand' : 'border-line-strong bg-surface-sunken'
          }`}
        >
          <span
            className={`absolute top-0.5 h-3.5 w-3.5 rounded-full bg-surface shadow-card transition-all ${
              skill.enabled ? 'left-4.5' : 'left-0.5'
            }`}
          />
        </button>
      </div>

      {skill.triggers.length > 0 ? (
        <div className="flex flex-wrap gap-1">
          {skill.triggers.slice(0, 6).map((trigger) => (
            <span
              key={trigger}
              className="rounded-chip bg-surface-sunken px-1.5 py-px text-[10px] text-muted"
            >
              {trigger}
            </span>
          ))}
        </div>
      ) : null}

      <p className="text-caption text-faint">
        提示词 {skill.content_chars} 字 · 启用后常驻 system prompt，会占用每轮上下文
      </p>
    </Card>
  );
}

export function SkillsPage() {
  const [skills, setSkills] = useState<SkillItem[]>([]);
  const [packs, setPacks] = useState<PromptPack[]>([]);
  const [promptChars, setPromptChars] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busyName, setBusyName] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [skillResponse, packResponse] = await Promise.all([
        skillsApi.list(),
        promptPacksApi.list().catch(() => null),
      ]);
      setSkills(skillResponse.data.skills);
      setPromptChars(skillResponse.data.prompt_chars);
      setPacks(packResponse?.data ?? []);
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(null), 3500);
    return () => window.clearTimeout(timer);
  }, [notice]);

  const enabledCount = useMemo(() => skills.filter((skill) => skill.enabled).length, [skills]);

  const toggle = async (skill: SkillItem, enabled: boolean) => {
    setBusyName(skill.name);
    try {
      const response = await skillsApi.setEnabled(skill.name, enabled);
      setSkills((current) =>
        current.map((item) => (item.name === skill.name ? { ...item, enabled } : item)),
      );
      setPromptChars(response.data.prompt_chars);
      setNotice(`${enabled ? '已启用' : '已停用'}「${skill.name}」，下一轮任务立即生效`);
    } catch (cause) {
      setNotice(`操作失败：${errorMessage(cause)}`);
    } finally {
      setBusyName(null);
    }
  };

  return (
    <PageShell
      title="技能"
      description="技能是可复用的做法包：开启后写进系统提示词，Agent 按需参考。规范包则按需求自动匹配，不常驻。"
      actions={
        <Button
          variant="secondary"
          size="sm"
          onClick={() => void load()}
          leading={<IconRefresh size={13} />}
        >
          刷新
        </Button>
      }
    >
      {notice ? (
        <p className="mb-3 rounded-control border border-brand-line bg-brand-soft px-3 py-1.5 text-caption text-brand-strong">
          {notice}
        </p>
      ) : null}

      {loading ? (
        <CardLoading label="正在读取技能…" />
      ) : error ? (
        <CardError message={error} onRetry={() => void load()} />
      ) : (
        <div className="space-y-5">
          <section>
            <div className="mb-2 flex items-center gap-2">
              <h2 className="text-mini font-semibold text-ink">已安装技能</h2>
              <Badge tone="neutral">
                {enabledCount} / {skills.length} 启用
              </Badge>
              <span className="ml-auto text-caption text-faint">系统提示词共 {promptChars} 字</span>
            </div>

            {skills.length === 0 ? (
              <Card className="px-4 py-8 text-center">
                <p className="text-mini font-medium text-ink">还没有安装技能</p>
                <p className="mt-1 text-caption text-muted">
                  把技能文件夹放到后端的 <code className="font-mono">app/skills/&lt;名称&gt;/</code>
                  目录（含 SKILL.md），重启后即可在这里启停。
                </p>
                <p className="mt-1.5 text-caption text-faint">
                  从 GitHub / 本地 zip 一键导入正在做，本页先把手动安装的技能管起来。
                </p>
              </Card>
            ) : (
              <div className="grid gap-2.5 md:grid-cols-2">
                {skills.map((skill) => (
                  <SkillCard
                    key={skill.name}
                    skill={skill}
                    busy={busyName === skill.name}
                    onToggle={(enabled) => void toggle(skill, enabled)}
                  />
                ))}
              </div>
            )}
          </section>

          <section>
            <div className="mb-2 flex items-center gap-2">
              <h2 className="text-mini font-semibold text-ink">内置规范包</h2>
              <Badge tone="brand">{packs.length} 段</Badge>
              <span className="ml-auto text-caption text-faint">
                每轮按需求自动匹配 1–2 段，不常驻
              </span>
            </div>
            <Card className="divide-y divide-line">
              {packs.map((pack) => (
                <div key={pack.id} className="flex items-start gap-2 px-3 py-2">
                  <IconCheck size={12} className="mt-1 shrink-0 text-ok" />
                  <div className="min-w-0 flex-1">
                    <p className="text-caption font-medium text-ink">{pack.title}</p>
                    <p className="mt-0.5 truncate text-caption text-faint">
                      触发词：{pack.keywords.slice(0, 8).join('、') || '—'}
                    </p>
                  </div>
                  <span className="shrink-0 text-caption tabular-nums text-faint">
                    {pack.chars} 字
                  </span>
                </div>
              ))}
              {packs.length === 0 ? (
                <p className="px-3 py-4 text-caption text-faint">
                  没有读到规范包（检查后端 prompts/packs 目录）。
                </p>
              ) : null}
            </Card>
          </section>
        </div>
      )}
    </PageShell>
  );
}
