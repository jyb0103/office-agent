/**
 * 插件详情弹窗：左目录 + 右正文的阅读器（技能详情同一套读法）。
 *
 * 卡片上只摊得下能力短名，这里把「这组能力是干什么的、什么时候用、有哪些动作、要注意什么」
 * 按板块说全：左边只列框架与各能力分组，点一条跳到右边对应段；两栏各自滚动，
 * 弹窗高度到上限就停住，不再随正文长度越撑越高，右上角可切全屏。
 * 文档生成多两节「能产出什么 / 成稿流程」：入口能力先把交付形态和步骤说清，
 * 再进能力清单，避免整页只有两句摘要。
 *
 * 「能力清单」按用途分组（读素材 / 出成稿 / 视频 / 图片…），一组一枚胶囊标签当分隔，
 * 组内用小标题 + 一句说明展开——不再一项一张卡片，八个工具就是八道边框。
 * 只展示用户要判断「要不要开这组能力」所需的信息：后端那份写给模型的执行说明
 * （参数名、函数名、目录约定）不进界面，每项能力换成一句中文人话。
 */
import { useMemo, useState } from 'react';
import { DetailReader } from '../../../shared/ui/DetailReader';
import { IconCollapse, IconExpand, IconSpinner } from '../../../shared/ui/Icons';
import { Button, IconButton, Modal } from '../../../shared/ui/primitives';
import { toolCopy, TOOL_DETAILS } from '../toolCopy';
import { groupTools } from '../toolGroups';
import { toolLabel } from '../toolLabels';
import type { ReaderItem } from '../../../shared/ui/DetailReader';
import type { PluginInfo } from '../usePlugins';

/** 把「什么时候用：……」拆成一段段短句：一屏读下来不觉得是一堵字墙。
 *  只在句号/问号/叹号处断开——分号是同一句里的并列，断开会剩半句没主语。 */
function sceneParagraphs(detail: string): string[] {
  const text = detail.replace(/^\s*什么时候用\s*[:：]\s*/, '').trim();
  if (!text) return [];
  return text
    .split(/(?<=[。！？])/)
    .map((piece) => piece.trim())
    .filter(Boolean);
}

export function PluginDetailModal({
  plugin,
  busy = false,
  onClose,
  onToggle,
}: {
  plugin: PluginInfo;
  /** 正在写后端时给个转圈，别让人连点 */
  busy?: boolean;
  onClose: () => void;
  onToggle: (enabled: boolean) => void;
}) {
  const [fullscreen, setFullscreen] = useState(false);
  const enabledTools = plugin.toolDetails.filter((tool) => tool.enabled).length;

  /** 左栏目录：概览（文档生成多两节产出与流程）/ 适用场景 / 能力清单（分组或逐项）/ 使用提示。
   *  只有 2–3 项能力的插件分组反而更碎，直接平铺；超过 3 项才按用途归堆。 */
  const grouped = plugin.toolDetails.length > 3;
  const groups = useMemo(
    () =>
      grouped
        ? groupTools(plugin.toolDetails)
        : [{ meta: null, tools: plugin.toolDetails }],
    [grouped, plugin.toolDetails],
  );
  const toolIndex = useMemo(
    () => new Map(plugin.toolDetails.map((tool, index) => [tool.name, index])),
    [plugin.toolDetails],
  );
  const items = useMemo<ReaderItem[]>(
    () => [
      { id: 'plugin-overview', title: '概览' },
      ...(plugin.source ? [{ id: 'plugin-source', title: '开源来源' }] : []),
      ...(plugin.id === 'doc'
        ? [
            { id: 'plugin-output', title: '能产出什么' },
            { id: 'plugin-flow', title: '成稿流程' },
          ]
        : []),
      { id: 'plugin-scene', title: '适用场景' },
      { id: 'plugin-tools', title: '能力清单' },
      ...(grouped
        ? groups.map((group) => ({
            id: `plugin-group-${group.meta?.key ?? 'all'}`,
            title: group.meta?.label ?? '能力清单',
            level: 3 as const,
          }))
        : plugin.toolDetails.map((tool, index) => ({
            id: `plugin-tool-${index}`,
            title: toolLabel(tool.name),
            level: 3 as const,
          }))),
      { id: 'plugin-notes', title: '使用提示' },
    ],
    [grouped, groups, plugin.id, plugin.source, plugin.toolDetails],
  );

  return (
    <Modal
      title={plugin.title}
      subtitle={`${plugin.tools.length} 项能力 · ${
        plugin.highRisk ? '含需确认的能力' : '都可直接执行'
      } · ${plugin.enabled ? '已启用' : '已停用'}`}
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
            停用后这组能力在对话里不再可用，随时可以再启用
          </span>
          <Button
            variant="secondary"
            size="sm"
            loading={busy}
            onClick={() => onToggle(!plugin.enabled)}
          >
            {plugin.enabled ? '停用整组' : '启用整组'}
          </Button>
          <Button variant="secondary" size="sm" data-modal-close onClick={onClose}>
            关闭
          </Button>
        </>
      }
    >
      <div className={fullscreen ? 'flex h-full flex-col px-4 py-2' : 'px-5 py-3.5'}>
        <DetailReader
          items={items}
          navLabel="本插件目录"
          ariaLabel="插件目录"
          heightClassName={fullscreen ? 'min-h-0 flex-1' : 'h-[clamp(30rem,72vh,48rem)]'}
        >
          <section id="plugin-overview" className="scroll-mt-3">
            <h3 className="doc-title">概览</h3>
            <p className="doc-p">{plugin.summary}</p>
            <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[calc(10.5px*var(--font-scale))] text-muted">
              <span className="rounded-chip border border-line bg-surface-soft px-1.5 py-px tabular-nums">
                {plugin.tools.length} 项能力
              </span>
              <span
                className={`inline-flex items-center gap-1 rounded-chip border px-1.5 py-px ${
                  plugin.highRisk
                    ? 'border-warn-line bg-warn-soft text-warn'
                    : 'border-line bg-surface-soft'
                }`}
              >
                <span
                  className={`h-1 w-1 rounded-full ${plugin.highRisk ? 'bg-warn' : 'bg-ok'}`}
                />
                {plugin.highRisk ? '含高风险能力，执行前会先征得你同意' : '全部低风险，可直接执行'}
              </span>
              <span className="rounded-chip border border-line bg-surface-soft px-1.5 py-px tabular-nums">
                已启用 {enabledTools} / {plugin.toolDetails.length}
              </span>
            </div>
          </section>

          {plugin.source ? (
            <section id="plugin-source" className="mt-5 scroll-mt-3">
              <h3 className="doc-title">开源来源</h3>
              <div className="mt-2 rounded-control border border-line bg-surface-soft/60 px-3 py-2.5">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="rounded-chip border border-line bg-surface px-1.5 py-px text-[calc(10.5px*var(--font-scale))] font-medium text-ink">
                    {plugin.source}
                  </span>
                  {plugin.stars ? (
                    <span className="rounded-chip border border-line bg-surface px-1.5 py-px text-[calc(10.5px*var(--font-scale))] tabular-nums text-muted">
                      ★ {plugin.stars.toLocaleString('en-US')}
                    </span>
                  ) : null}
                  {plugin.license ? (
                    <span className="rounded-chip border border-line bg-surface px-1.5 py-px text-[calc(10.5px*var(--font-scale))] text-muted">
                      {plugin.license}
                    </span>
                  ) : null}
                </div>
                <p className="mt-2 text-caption leading-relaxed text-muted">
                  这组能力的规范与接口参考上面的开源项目，执行仍走本机工具（所以能离线跑）；
                  仓库、星标和许可证都在这里能追溯到，不再用内部代号冒充第三方插件。
                </p>
              </div>
            </section>
          ) : null}

          {/* 文档生成是入口能力，光一句 summary 撑不起「值不值得用」的判断：
              先把交付形态和成稿顺序摆出来，再看下面的能力清单。 */}
          {plugin.id === 'doc' ? (
            <>
              <section id="plugin-output" className="mt-5 scroll-mt-3">
                <h3 className="doc-title">能产出什么</h3>
                <p className="doc-p mt-1">
                  不是把素材换个后缀存下来，而是按文档类型重新组织内容与版式；同一批素材可以出成不同格式，正文结构保持一致。
                </p>
                <div className="mt-2 grid grid-cols-2 gap-1.5 sm:grid-cols-3">
                  {[
                    { name: 'Word 文档', desc: '报告、周报、纪要、方案' },
                    { name: 'Excel 表格', desc: '数据清单、统计表、对照表' },
                    { name: 'PDF', desc: '定稿归档、打印交付' },
                    { name: 'PPT 演示', desc: '汇报提纲、逐页要点' },
                    { name: '纯文本', desc: '草稿、脚本、转写稿' },
                  ].map((format) => (
                    <div
                      key={format.name}
                      className="rounded-control border border-line bg-surface-soft/60 px-2.5 py-2"
                    >
                      <div className="text-caption font-medium text-ink">{format.name}</div>
                      <div className="mt-0.5 text-[calc(10px*var(--font-scale))] leading-snug text-faint">
                        {format.desc}
                      </div>
                    </div>
                  ))}
                </div>
              </section>

              <section id="plugin-flow" className="mt-5 scroll-mt-3">
                <h3 className="doc-title">成稿流程</h3>
                <ol className="mt-2 space-y-2.5">
                  {[
                    {
                      title: '先读素材，不急着写',
                      desc: '把段落、标题、表格、图片和字数过一遍；素材不够或读不出来会先说明，不拿猜测补内容。',
                    },
                    {
                      title: '再定结构，按类型套模板',
                      desc: '周报按进展与计划，纪要按议题、结论、待办，方案按背景、做法、风险；标题层级和编号一次排好。',
                    },
                    {
                      title: '最后排版交付',
                      desc: '统一字体、字号、行距与页边距，生成文件并登记到产物中心，可预览、下载或用 WPS / Office 继续改。',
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
                <p className="mt-2.5 rounded-control border border-line bg-surface-soft px-2.5 py-2 text-caption leading-relaxed text-muted">
                  素材可以是 Word、PDF、图片或录音转写稿。扫描件与照片要先确认文字能读出来；表格最好带表头，成稿时才不会把列对错。
                </p>
              </section>
            </>
          ) : null}

          <section id="plugin-scene" className="mt-5 scroll-mt-3">
            <h3 className="doc-title">适用场景</h3>
            <div className="mt-1.5 space-y-1.5">
              {sceneParagraphs(plugin.detail).map((paragraph) => (
                <p key={paragraph} className="doc-p">
                  {paragraph}
                </p>
              ))}
            </div>
          </section>

          <section id="plugin-tools" className="mt-5 scroll-mt-3">
            <div className="flex items-baseline gap-2">
              <h3 className="doc-title">能力清单</h3>
              <span className="text-[calc(10.5px*var(--font-scale))] tabular-nums text-faint">
                {grouped
                  ? `共 ${plugin.toolDetails.length} 项 · ${groups.length} 组`
                  : `共 ${plugin.toolDetails.length} 项`}
              </span>
            </div>
            <p className="doc-p mt-1">
              {grouped
                ? '按用途分成几组。标「需确认」的能力会先把要做什么说清楚，你点头之后才动手。'
                : '每项能力配一句说明；标「需确认」的会先把计划说清楚，你点头之后才执行。'}
            </p>

            {groups.map((group) => (
              <div
                key={group.meta?.key ?? 'all'}
                id={`plugin-group-${group.meta?.key ?? 'all'}`}
                className="mt-4 scroll-mt-3 first:mt-3"
              >
                {/* 分组头：一枚胶囊标签当分隔，后面跟组名与一句话用途。
                    少于四项的插件不分组，这一行整个不出现。 */}
                {group.meta ? (
                  <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                    <span className="rounded-chip border border-line bg-surface-soft px-2 py-px text-[calc(10.5px*var(--font-scale))] font-medium text-ink-soft">
                      {group.meta.label}
                    </span>
                    <span className="text-[calc(10px*var(--font-scale))] tabular-nums text-faint">
                      {group.tools.length} 项
                    </span>
                    <span className="min-w-0 flex-1 text-[calc(10.5px*var(--font-scale))] text-faint">
                      {group.meta.blurb}
                    </span>
                  </div>
                ) : null}

                <div className="mt-1">
                  {group.tools.map((tool, index) => (
                    <article
                      key={tool.name}
                      id={`plugin-tool-${toolIndex.get(tool.name) ?? index}`}
                      className={`scroll-mt-3 py-2 ${
                        index === 0 ? '' : 'border-t border-line/70'
                      }`}
                    >
                      <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
                        <h4 className="doc-subtitle">{toolLabel(tool.name)}</h4>
                        <span
                          className={`ml-auto inline-flex items-center gap-1 text-[calc(10px*var(--font-scale))] ${
                            tool.risk === 'high' ? 'text-warn' : 'text-faint'
                          }`}
                        >
                          <span
                            aria-hidden="true"
                            className={`h-1 w-1 rounded-full ${
                              tool.risk === 'high' ? 'bg-warn' : 'bg-ok'
                            }`}
                          />
                          {tool.risk === 'high' ? '需确认' : '直接执行'}
                        </span>
                        {tool.enabled ? null : (
                          <span className="text-[calc(10px*var(--font-scale))] text-faint">
                            已停用
                          </span>
                        )}
                      </div>
                      {TOOL_DETAILS[tool.name] ? (
                        <ul className="mt-1 space-y-1">
                          {TOOL_DETAILS[tool.name]?.map((line) => (
                            <li
                              key={line}
                              className="flex gap-1.5 text-caption leading-relaxed text-muted"
                            >
                              <span
                                aria-hidden="true"
                                className="mt-[7px] h-1 w-1 shrink-0 rounded-full bg-line-strong"
                              />
                              <span>{line}</span>
                            </li>
                          ))}
                        </ul>
                      ) : (
                        <p className="mt-0.5 text-caption leading-relaxed text-muted doc-flush">
                          {toolCopy(tool.name, toolLabel(tool.name))}
                        </p>
                      )}
                    </article>
                  ))}
                </div>
              </div>
            ))}
          </section>

          <section id="plugin-notes" className="mt-5 scroll-mt-3">
            <h3 className="doc-title">使用提示</h3>
            <ul className="mt-1.5 space-y-1.5">
              {[
                '需要哪种结果，直接在对话里说「用某某能力」，不用自己挑工具。',
                '高风险能力会先把要做的事说清楚，你点头之后才执行。',
                '整组停用后只是不再参与对话，配置与历史记录都保留。',
                '产出的文件会登记到产物中心，可预览、下载、继续改。',
              ].map((tip) => (
                <li key={tip} className="flex gap-2 text-caption leading-relaxed text-muted">
                  <span aria-hidden="true" className="mt-[7px] h-1 w-1 shrink-0 rounded-full bg-brand" />
                  <span>{tip}</span>
                </li>
              ))}
            </ul>
          </section>
        </DetailReader>

        {busy ? (
          <p className="mt-2 flex shrink-0 items-center gap-1.5 text-caption text-faint">
            <IconSpinner size={12} />
            正在保存设置…
          </p>
        ) : null}
      </div>
    </Modal>
  );
}
