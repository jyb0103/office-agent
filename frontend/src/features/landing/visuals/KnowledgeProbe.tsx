import { useCycle } from './useCycle';

/**
 * 知识库这块做成一次真的检索：输入框自己打字，结果一条条刷出来，
 * 命中词高亮，右边挂着「共 29 条」这种会被差一眼看到的数字。
 * 数据是页面里的静态演示（不外呼接口），但节奏和真实检索一样。
 */

const QUERY = '公文格式';

const HITS = [
  {
    topic: '公文写作规范',
    chapter: '党政机关公文格式',
    lead: '正文 3 号',
    mark: '仿宋',
    tail: '，标题 2 号小标宋，页边距 3.7 / 3.5 cm',
  },
  {
    topic: '会议纪要模板',
    chapter: '纪要的四段式',
    lead: '时间、地点、主持人、议定事项，',
    mark: '一页装完',
    tail: '，只写结论不写过程',
  },
  {
    topic: '项目周报',
    chapter: '周报写作清单',
    lead: '本周完成 / 风险 / 下周计划，',
    mark: '数字写最前',
    tail: '，控在一页内',
  },
] as const;

const TYPE_MS = 1500;
const GAP_MS = 380;
const TOTAL = TYPE_MS + GAP_MS * (HITS.length + 0.5) + 2600;

interface Props {
  playing: boolean;
}

export function KnowledgeProbe({ playing }: Props) {
  const t = useCycle(TOTAL, playing);
  const typed = QUERY.slice(0, Math.round((t / TYPE_MS) * QUERY.length));
  const shown = HITS.filter((_, index) => t >= TYPE_MS + index * GAP_MS).length;
  const countLabel = ['检索中', '共 12 条', '共 24 条', '共 29 条'][shown] ?? '共 29 条';

  return (
    <div className="oa-vis oa-vis-know">
      <div className="oa-vis-know-search">
        <span className="oa-vis-know-glass" aria-hidden="true" />
        <span className="oa-vis-know-word">
          {typed}
          <i className="oa-hero-vis-caret" data-on={t < TYPE_MS || undefined} />
        </span>
        <span className="oa-vis-know-count">{countLabel}</span>
      </div>

      <ul className="oa-vis-know-hits">
        {HITS.map((hit, index) => (
          <li key={hit.chapter} data-on={index < shown || undefined}>
            <span className="oa-vis-know-topic">{hit.topic}</span>
            <span className="oa-vis-know-chapter">{hit.chapter}</span>
            <span className="oa-vis-know-snippet">
              {hit.lead}
              <mark>{hit.mark}</mark>
              {hit.tail}
            </span>
          </li>
        ))}
      </ul>

      <p className="oa-vis-hint">命中章节、来源、可下载清单，一次给全</p>
    </div>
  );
}