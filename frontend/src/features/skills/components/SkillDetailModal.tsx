/**
 * 技能详情弹窗：左目录 + 右正文的阅读器，和插件详情同一套读法与高度约束。
 *
 * 左栏只放框架：概览 → 常见说法 → 正文各节标题；点一条跳到右栏对应段，
 * 两栏各自滚动，读正文时目录原地不动。弹窗到设定高度就停住，右栏内部滚动，
 * 右上角可切全屏——长技能不再被压成一条窄缝。
 *
 * 右栏的正文先过一遍「可读化」：代码块、函数名、字段名这类写给模型的实现细节
 * 不进界面（见 skillReadable.ts），段落之间留空、首行缩进两字符。
 */
import { useMemo, useState } from 'react';
import { IconCollapse, IconExpand, IconSpinner } from '../../../shared/ui/Icons';
import { Markdown } from '../../../shared/ui/Markdown';
import { Button, IconButton, Modal } from '../../../shared/ui/primitives';
import { DetailReader } from '../../../shared/ui/DetailReader';
import type { ReaderItem } from '../../../shared/ui/DetailReader';
import { useSkillDetail } from '../useSkillDetail';
import { readableSkillBody, splitSkillSections } from '../skillReadable';
import type { CatalogSkill } from '../api';

export function SkillDetailModal({
  skill,
  onClose,
  onInstall,
  installing = false,
}: {
  skill: CatalogSkill;
  onClose: () => void;
  /** 未添加时给一个「添加」入口：先看明白再决定装不装 */
  onInstall?: () => void;
  installing?: boolean;
}) {
  const { detail, loading, error, reload } = useSkillDetail(skill);
  const [fullscreen, setFullscreen] = useState(false);
  const content = detail?.content ?? '';
  const sections = useMemo(() => {
    const all = splitSkillSections(readableSkillBody(content), [
      skill.title,
      skill.name,
      skill.slug,
    ]);
    // 整节都是代码、清洗后没有正文的，不单独留一个空标题给用户看
    const readable = all.filter((section) => section.body.trim());
    return readable.length > 0 ? readable : all;
  }, [content, skill.title, skill.name, skill.slug]);
  const chars = detail?.content_chars ?? skill.content_chars;
  const triggers = detail?.triggers?.length ? detail.triggers : skill.triggers;
  /** 把 description 拆成「能做什么」的短句：卡片上只有一句摘要，详情页要能看出边界。 */
  const abilities = useMemo(
    () =>
      skill.description
        .split(/[。；]/)
        .map((line) => line.trim())
        .filter(Boolean)
        .slice(0, 4),
    [skill.description],
  );

  const items = useMemo<ReaderItem[]>(
    () => [
      { id: 'skill-overview', title: '概览' },
      { id: 'skill-abilities', title: '能做什么' },
      ...(triggers.length > 0 ? [{ id: 'skill-triggers', title: '什么时候用' }] : []),
      { id: 'skill-use', title: '怎么用' },
      ...sections.map((section) => ({
        id: section.id,
        title: section.title,
        level: section.level >= 3 ? (3 as const) : (2 as const),
      })),
      { id: 'skill-boundary', title: '边界与来源' },
    ],
    [sections, triggers.length],
  );

  return (
    <Modal
      title={skill.title}
      subtitle={`${skill.category || '其他'} · ${chars} 字 · ${
        skill.installed ? '已添加，对话里可唤起' : '未添加，暂不生效'
      }`}
      size="reader"
      padded={false}
      fullscreen={fullscreen}
      onClose={onClose}
      actions={
        <IconButton
          label={fullscreen ? '退出全屏' : '全屏查看'}
          className="h-7 w-7"
          onClick={() => setFullscreen((value) => !value)}
        >
          {fullscreen ? <IconCollapse size={14} /> : <IconExpand size={14} />}
        </IconButton>
      }
      footer={
        <>
          <span className="mr-auto min-w-0 truncate text-caption text-faint">
            只读 · 内容来自技能库
            {skill.source ? ` · 来源 ${skill.source}` : ''}
            {skill.stars ? ` · ★ ${skill.stars.toLocaleString('en-US')}` : ''}
            {skill.license ? ` · ${skill.license}` : ''}
          </span>
          {skill.installed || !onInstall ? null : (
            <Button variant="primary" size="sm" loading={installing} onClick={onInstall}>
              添加
            </Button>
          )}
          <Button variant="secondary" size="sm" data-modal-close onClick={onClose}>
            关闭
          </Button>
        </>
      }
    >
      {loading ? (
        <p className="flex items-center justify-center gap-2 py-16 text-caption text-muted">
          <IconSpinner size={14} />
          正在读取技能内容…
        </p>
      ) : error ? (
        <div className="px-5 py-10 text-center">
          <p className="text-caption text-muted">{error}</p>
          <Button variant="secondary" size="sm" className="mt-2" onClick={reload}>
            重试
          </Button>
        </div>
      ) : content ? (
        <div className={fullscreen ? 'flex h-full flex-col px-4 py-2' : 'px-5 py-3.5'}>
          <DetailReader
            items={items}
            navLabel="本技能目录"
            ariaLabel="技能目录"
            heightClassName={fullscreen ? 'min-h-0 flex-1' : 'h-[clamp(30rem,72vh,48rem)]'}
          >
            <section id="skill-overview" className="scroll-mt-3">
              <h3 className="doc-title">概览</h3>
              <p className="doc-p">{skill.description}</p>
              <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[calc(10.5px*var(--font-scale))] text-muted">
                <span className="rounded-chip border border-line bg-surface-soft px-1.5 py-px">
                  {skill.category || '其他'}
                </span>
                <span className="rounded-chip border border-line bg-surface-soft px-1.5 py-px tabular-nums">
                  正文 {chars.toLocaleString('zh-CN')} 字
                </span>
                <span
                  className={`rounded-chip border px-1.5 py-px ${
                    skill.installed
                      ? 'border-ok-line bg-ok-soft text-ok'
                      : 'border-line bg-surface-soft'
                  }`}
                >
                  {skill.installed ? '已添加，对话里可唤起' : '未添加，暂不生效'}
                </span>
              </div>
            </section>

            <section id="skill-abilities" className="mt-5 scroll-mt-3">
              <h3 className="doc-title">能做什么</h3>
              <p className="doc-p">
                这份技能不是一段百科说明，而是一套能被执行的做法：它把「怎么做、先做什么、做到什么算完」固定下来，Agent 在对话里可以按它推进。
              </p>
              <ul className="mt-2 space-y-1.5">
                {(abilities.length > 0
                  ? abilities
                  : ['把这类请求拆成可执行的步骤，减少临时发挥。']
                ).map((line) => (
                  <li
                    key={line}
                    className="flex gap-2 text-caption leading-relaxed text-muted"
                  >
                    <span
                      aria-hidden="true"
                      className="mt-[7px] h-1 w-1 shrink-0 rounded-full bg-brand"
                    />
                    <span>{line}</span>
                  </li>
                ))}
              </ul>
            </section>

            {triggers.length > 0 ? (
              <section id="skill-triggers" className="mt-5 scroll-mt-3">
                <h3 className="doc-title">什么时候用</h3>
                <p className="doc-p">
                  在对话里说到下面这些词，Agent 会先路由到这份技能；也可以直接点名要用它。
                  没命中时不应该硬套，先看素材和目标是否真的属于它的适用范围。
                </p>
                <div className="mt-1.5 flex flex-wrap gap-1">
                  {triggers.map((trigger) => (
                    <span
                      key={trigger}
                      className="rounded-chip border border-line bg-surface-soft px-1.5 py-px text-[calc(10.5px*var(--font-scale))] text-muted"
                    >
                      {trigger}
                    </span>
                  ))}
                </div>
              </section>
            ) : null}

            <section id="skill-use" className="mt-5 scroll-mt-3">
              <h3 className="doc-title">怎么用</h3>
              <ol className="mt-2 space-y-2.5">
                {[
                  {
                    title: '先把材料和目标说清',
                    desc: '要处理哪份文件、交付成什么格式、有没有不能动的边界；信息不全时，Agent 应该先问，而不是直接开写。',
                  },
                  {
                    title: '让 Agent 路由并展开正文',
                    desc: '技能路由只负责找候选，真正执行前要打开正文，按里面的步骤与验收项走，不能只看标题猜内容。',
                  },
                  {
                    title: '按步骤做，按验收项收',
                    desc: '中间结果要能落回素材；交付前逐条对照技能里的自检项，缺什么就说明什么，不拿“差不多”糊过去。',
                  },
                ].map((step, index) => (
                  <li key={step.title} className="flex gap-2.5">
                    <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-brand-soft text-[calc(10px*var(--font-scale))] font-semibold tabular-nums text-brand-strong">
                      {index + 1}
                    </span>
                    <div className="min-w-0">
                      <div className="text-caption font-medium text-ink">{step.title}</div>
                      <p className="mt-0.5 text-caption leading-relaxed text-muted">{step.desc}</p>
                    </div>
                  </li>
                ))}
              </ol>
            </section>

            {sections.map((section) => (
              <section
                key={section.id}
                id={section.id}
                className="mt-5 scroll-mt-3 border-t border-line pt-4 first-of-type:border-t-0"
              >
                {section.level >= 3 ? (
                  <h4 className="doc-subtitle">{section.title}</h4>
                ) : (
                  <h3 className="doc-title">{section.title}</h3>
                )}
                <div className="mt-1.5 text-caption leading-relaxed text-muted">
                  <Markdown text={section.body} />
                </div>
              </section>
            ))}
            <section id="skill-boundary" className="mt-5 scroll-mt-3">
              <h3 className="doc-title">边界与来源</h3>
              <p className="doc-p">
                技能是「方法」，不是事实来源。它不能替素材里没有的数据、也不能替用户做授权；
                需要引用时仍要回到原文或知识库核对。正文里的步骤可以复用，结论必须由这一轮的材料支撑。
              </p>
              <div className="mt-2 rounded-control border border-line bg-surface-soft/60 px-3 py-2.5">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="rounded-chip border border-line bg-surface px-1.5 py-px text-[calc(10.5px*var(--font-scale))] font-medium text-ink">
                    {skill.source || '本机技能库'}
                  </span>
                  {skill.stars ? (
                    <span className="rounded-chip border border-line bg-surface px-1.5 py-px text-[calc(10.5px*var(--font-scale))] tabular-nums text-muted">
                      ★ {skill.stars.toLocaleString('en-US')}
                    </span>
                  ) : null}
                  {skill.license ? (
                    <span className="rounded-chip border border-line bg-surface px-1.5 py-px text-[calc(10.5px*var(--font-scale))] text-muted">
                      {skill.license}
                    </span>
                  ) : null}
                  <span className="text-[calc(10px*var(--font-scale))] text-faint">
                    {chars.toLocaleString('zh-CN')} 字正文
                  </span>
                </div>
                <p className="mt-2 text-caption leading-relaxed text-muted">
                  {skill.source
                    ? '来源、星标与许可证都取自公开仓库；正文按本地运行需要做过中文化与路径适配，调用的是本机能力，不依赖外部服务在线。'
                    : '这份技能由本机维护，没有外部仓库来源；改动会直接影响 Agent 的做事方式，编辑前建议先备份。'}
                </p>
              </div>
            </section>
          </DetailReader>
        </div>
      ) : (
        <p className="mx-5 my-10 rounded-control border border-dashed border-line px-3 py-6 text-center text-caption text-faint">
          这份技能还没有正文
        </p>
      )}
    </Modal>
  );
}
