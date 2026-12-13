/**
 * 回收站的第二个模式：插件与技能。
 *
 * 产物回收解决「文件误删」，这里解决「能力误删」：插件被停用整组后藏在
 * 本地隐藏名单里，技能被删除后目录挪到 `.trash`。两类都允许恢复，也都允许
 * 彻底删除；不跟产物混在同一张列表里，是因为用户对「文件」和「能力」的
 * 判断标准不同。
 *
 * 两段各自分页、互不影响：一页 6 个（三列两行），不超过 6 个时整块不出现翻页。
 * 翻页用横向轨道平移（见 PagedGrid），不再把整页卸载重挂，所以不会闪一下白。
 *
 * 这是纯展示组件：状态和动作留在页面层，避免回收站自己再拉一遍接口、
 * 造成两份真相。
 */
import { useEffect, useState } from 'react';
import { formatDateTime } from '../../../shared/lib/format';
import { Button, Card } from '../../../shared/ui/primitives';
import {
  IconBook,
  IconInbox,
  IconPuzzle,
  IconRotate,
  IconTrash,
} from '../../../shared/ui/Icons';
import { PagedGrid, PagedPager } from './PagedGrid';
import { RecycleEmpty } from './RecycleEmpty';
import type { TrashSkill } from '../../skills';
import type { PluginInfo } from '../../skills/usePlugins';
import type { ReactNode } from 'react';

/** 每一段回收各自分页，一页 6 个（三列两行）；不超过 6 个不出现翻页按钮。 */
const EXTENSION_PAGE_SIZE = 6;

function provenance(source: string, stars: number, license: string): string {
  if (!source) return '本机能力';
  const parts = [source];
  if (stars) parts.push(`★ ${stars.toLocaleString('en-US')}`);
  if (license) parts.push(license);
  return parts.join(' · ');
}

function pageCount(total: number): number {
  return Math.max(1, Math.ceil(total / EXTENSION_PAGE_SIZE));
}

/** 卡片左侧的品牌竖条：hover 才亮起来，和全站卡片的「侧边色条」一致。 */
function HoverRail() {
  return (
    <span
      aria-hidden
      className="pointer-events-none absolute inset-y-2.5 left-0 w-[2px] rounded-full bg-brand opacity-0 transition-opacity duration-150 group-hover:opacity-100"
    />
  );
}

function SectionHead({
  id,
  title,
  count,
  hint,
  icon,
  tone,
  pager,
}: {
  id: string;
  title: string;
  count: number;
  hint: string;
  icon: ReactNode;
  tone: 'brand' | 'accent';
  pager: ReactNode;
}) {
  return (
    <div className="mb-2 flex flex-wrap items-center gap-2">
      <span
        className={`grid h-7 w-7 shrink-0 place-items-center rounded-[8px] ${
          tone === 'brand' ? 'bg-brand-soft text-brand' : 'bg-accent-soft text-accent'
        }`}
      >
        {icon}
      </span>
      <div className="min-w-0">
        <div className="flex items-center gap-1.5">
          <h2 id={id} className="text-[calc(14px*var(--font-scale))] font-semibold text-ink">
            {title}
          </h2>
          <span className="rounded-full border border-line bg-surface-soft px-1.5 py-px text-[10px] tabular-nums text-faint">
            {count}
          </span>
        </div>
        <p className="mt-0.5 text-caption text-faint">{hint}</p>
      </div>
      {pager}
    </div>
  );
}

export function ExtensionTrash({
  plugins,
  skills,
  loading = false,
  busyPluginId,
  busySkillId,
  onRestorePlugin,
  onPurgePlugin,
  onRestoreSkill,
  onPurgeSkill,
}: {
  plugins: PluginInfo[];
  skills: TrashSkill[];
  loading?: boolean;
  busyPluginId?: string | null;
  busySkillId?: string | null;
  onRestorePlugin: (plugin: PluginInfo) => void;
  onPurgePlugin: (plugin: PluginInfo) => void;
  onRestoreSkill: (skill: TrashSkill) => void;
  onPurgeSkill: (skill: TrashSkill) => void;
}) {
  const [pluginPage, setPluginPage] = useState(1);
  const [skillPage, setSkillPage] = useState(1);

  const pluginPageTotal = pageCount(plugins.length);
  const skillPageTotal = pageCount(skills.length);

  // 恢复/彻底删除后条目会变少，当前页可能越界：收回到最后一页，避免空白页。
  useEffect(() => {
    setPluginPage((current) => Math.min(current, pluginPageTotal));
  }, [pluginPageTotal]);
  useEffect(() => {
    setSkillPage((current) => Math.min(current, skillPageTotal));
  }, [skillPageTotal]);

  const goPluginPage = (next: number) => {
    if (next < 1 || next > pluginPageTotal || next === pluginPage) return;
    setPluginPage(next);
  };
  const goSkillPage = (next: number) => {
    if (next < 1 || next > skillPageTotal || next === skillPage) return;
    setSkillPage(next);
  };

  if (loading) {
    return (
      <Card>
        <p className="px-5 py-10 text-center text-caption text-muted">正在读取回收站…</p>
      </Card>
    );
  }

  return (
    <div className="space-y-5">
      <section aria-labelledby="plugin-trash-title">
        <SectionHead
          id="plugin-trash-title"
          title="插件回收"
          count={plugins.length}
          hint="删除时已停用整组工具，恢复后会重新启用"
          icon={<IconPuzzle size={14} />}
          tone="brand"
          pager={
            <PagedPager
              page={pluginPage}
              total={pluginPageTotal}
              label="插件回收"
              onPrev={() => goPluginPage(pluginPage - 1)}
              onNext={() => goPluginPage(pluginPage + 1)}
            />
          }
        />
        <PagedGrid
          items={plugins}
          pageSize={EXTENSION_PAGE_SIZE}
          page={pluginPage}
          label="插件回收"
          testId="plugin-trash-page"
          empty={
            <RecycleEmpty
              icon={<IconInbox size={16} />}
              label="没有待恢复的插件"
              hint="在「插件与技能」页删除插件后，会先放到这里；工具仍保持停用，不会偷偷在后台跑。"
            />
          }
          renderItem={(plugin) => (
            <Card
              key={plugin.id}
              className="trash-extension-card card-lift group relative flex h-full flex-col overflow-hidden p-0"
            >
              <HoverRail />
              <div className="flex items-start gap-2.5 px-3.5 pt-3.5">
                <span className="mt-0.5 grid h-8 w-8 shrink-0 place-items-center rounded-[9px] bg-brand-soft text-brand transition-colors duration-150 group-hover:bg-brand/15">
                  <IconPuzzle size={15} />
                </span>
                <div className="min-w-0 flex-1">
                  <div className="flex items-start gap-1.5">
                    <h3
                      className="min-w-0 flex-1 truncate text-caption font-semibold text-ink transition-colors group-hover:text-brand-strong"
                      title={plugin.title}
                    >
                      {plugin.title}
                    </h3>
                    <span className="shrink-0 rounded-chip border border-line bg-surface-soft px-1.5 py-px text-[calc(10px*var(--font-scale))] tabular-nums text-faint">
                      {plugin.tools.length} 项
                    </span>
                  </div>
                  <p className="mt-1 line-clamp-2 text-caption leading-relaxed text-muted">
                    {plugin.summary}
                  </p>
                </div>
              </div>
              <p
                className="mt-2.5 truncate px-3.5 text-[calc(10.5px*var(--font-scale))] text-faint"
                title={provenance(plugin.source, plugin.stars, plugin.license)}
              >
                {provenance(plugin.source, plugin.stars, plugin.license)}
              </p>
              <div className="mt-auto flex items-center justify-end gap-1.5 border-t border-line/55 px-3.5 py-2.5">
                <Button
                  variant="secondary"
                  size="sm"
                  className="active:scale-[0.97] hover:border-brand-line hover:bg-brand-soft hover:text-brand-strong"
                  loading={busyPluginId === plugin.id}
                  onClick={() => onRestorePlugin(plugin)}
                  leading={<IconRotate size={12} />}
                  title="恢复到插件目录并重新启用"
                >
                  恢复
                </Button>
                <Button
                  variant="danger"
                  size="sm"
                  className="active:scale-[0.97]"
                  disabled={busyPluginId === plugin.id}
                  onClick={() => onPurgePlugin(plugin)}
                  leading={<IconTrash size={12} />}
                  title="永久删除，不可恢复"
                >
                  彻底删除
                </Button>
              </div>
            </Card>
          )}
        />
      </section>

      <section aria-labelledby="skill-trash-title">
        <SectionHead
          id="skill-trash-title"
          title="技能回收"
          count={skills.length}
          hint="删除时目录已移出技能库，恢复后重新进入提示词索引"
          icon={<IconBook size={14} />}
          tone="accent"
          pager={
            <PagedPager
              page={skillPage}
              total={skillPageTotal}
              label="技能回收"
              onPrev={() => goSkillPage(skillPage - 1)}
              onNext={() => goSkillPage(skillPage + 1)}
            />
          }
        />
        <PagedGrid
          items={skills}
          pageSize={EXTENSION_PAGE_SIZE}
          page={skillPage}
          label="技能回收"
          testId="skill-trash-page"
          empty={
            <RecycleEmpty
              icon={<IconInbox size={16} />}
              label="没有待恢复的技能"
              hint="在「插件与技能」页移除技能后，会先放到这里；技能正文不再参与本轮提示词。"
            />
          }
          renderItem={(skill) => (
            <Card
              key={skill.id}
              className="trash-extension-card card-lift group relative flex h-full flex-col overflow-hidden p-0"
            >
              <HoverRail />
              <div className="flex items-start gap-2.5 px-3.5 pt-3.5">
                <span className="mt-0.5 grid h-8 w-8 shrink-0 place-items-center rounded-[9px] bg-accent-soft text-accent transition-colors duration-150 group-hover:bg-accent/15">
                  <IconBook size={15} />
                </span>
                <div className="min-w-0 flex-1">
                  <div className="flex items-start gap-1.5">
                    <h3
                      className="min-w-0 flex-1 truncate text-caption font-semibold text-ink transition-colors group-hover:text-brand-strong"
                      title={skill.title}
                    >
                      {skill.title}
                    </h3>
                    <span className="shrink-0 rounded-chip border border-line bg-surface-soft px-1.5 py-px text-[calc(10px*var(--font-scale))] text-faint">
                      {skill.category || '其他'}
                    </span>
                  </div>
                  <p className="mt-1 line-clamp-2 text-caption leading-relaxed text-muted">
                    {skill.description || '这份技能没有留下摘要'}
                  </p>
                </div>
              </div>
              <p
                className="mt-2.5 truncate px-3.5 text-[calc(10.5px*var(--font-scale))] text-faint"
                title={`${provenance(skill.source, skill.stars, skill.license)}${
                  skill.deleted_at ? ` · 删除于 ${formatDateTime(skill.deleted_at)}` : ''
                }`}
              >
                {provenance(skill.source, skill.stars, skill.license)}
                {skill.deleted_at ? ` · 删除于 ${formatDateTime(skill.deleted_at)}` : ''}
              </p>
              <div className="mt-auto flex items-center justify-end gap-1.5 border-t border-line/55 px-3.5 py-2.5">
                <Button
                  variant="secondary"
                  size="sm"
                  className="active:scale-[0.97] hover:border-brand-line hover:bg-brand-soft hover:text-brand-strong"
                  loading={busySkillId === skill.id}
                  onClick={() => onRestoreSkill(skill)}
                  leading={<IconRotate size={12} />}
                  title="恢复技能目录并重新进入提示词索引"
                >
                  恢复
                </Button>
                <Button
                  variant="danger"
                  size="sm"
                  className="active:scale-[0.97]"
                  disabled={busySkillId === skill.id}
                  onClick={() => onPurgeSkill(skill)}
                  leading={<IconTrash size={12} />}
                  title="永久删除，不可恢复"
                >
                  彻底删除
                </Button>
              </div>
            </Card>
          )}
        />
      </section>
    </div>
  );
}
