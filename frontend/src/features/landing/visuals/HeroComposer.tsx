import { progressOf, useCycle } from './useCycle';

/**
 * 首屏那块「会自己演一遍」的演示：一句中文指令 → 四份文件落盘。
 *
 * 为什么不用录屏：录屏只能证明「录的时候是这样」，而这里每一步都由页面自己算出来，
 * 打字、排队、进度、完成钩都是真的在动，读者一眼就知道这不是一张图。
 */

const PROMPT = '把这份会议纪要整理成周报，附预算表和汇报 PPT';

const FILES = [
  { ext: 'DOCX', name: '秋季项目周报.docx', size: '38 KB', tone: 'blue' },
  { ext: 'XLSX', name: '预算分解表.xlsx', size: '21 KB', tone: 'green' },
  { ext: 'PPTX', name: '周会汇报.pptx', size: '1.2 MB', tone: 'orange' },
  { ext: 'PDF', name: '周报定稿.pdf', size: '402 KB', tone: 'red' },
] as const;

const TYPE_MS = 2000;
const RUN_MS = 400;
const FIRST_FILE = TYPE_MS + RUN_MS;
const FILE_STEP = 520;
const FILE_MS = 780;
/** 收尾要留足时间：截图、路过的人，大多数时候看到的是「四份都成了」这一帧。 */
const HOLD_MS = 3000;
const TOTAL = FIRST_FILE + FILE_STEP * (FILES.length - 1) + FILE_MS + HOLD_MS;

interface Props {
  playing: boolean;
}

export function HeroComposer({ playing }: Props) {
  const t = useCycle(TOTAL, playing);
  const typed = PROMPT.slice(0, Math.round((t / TYPE_MS) * PROMPT.length));
  const typing = t < TYPE_MS;

  return (
    <div className="oa-hero-vis">
      <div className="oa-hero-vis-prompt">
        <span className="oa-hero-vis-avatar" aria-hidden="true">
          豆
        </span>
        <div className="oa-hero-vis-said">
          <span className="oa-hero-vis-who">你</span>
          <p>
            {typed}
            <i className="oa-hero-vis-caret" data-on={typing || undefined} />
          </p>
        </div>
        <span className="oa-hero-vis-send" data-busy={t < FIRST_FILE || undefined}>
          {t < FIRST_FILE ? '生成中' : '已生成'}
        </span>
      </div>

      <ul className="oa-hero-vis-chips">
        <li>本机运行</li>
        <li>43 个工具</li>
        <li>3 个子代理</li>
        <li>不联网也能开工</li>
      </ul>

      <ul className="oa-hero-vis-files">
        {FILES.map((file, index) => {
          const start = FIRST_FILE + index * FILE_STEP;
          const done = progressOf(t, start, FILE_MS);
          const ready = done >= 1;
          return (
            <li
              key={file.name}
              className="oa-hero-vis-file"
              data-tone={file.tone}
              data-ready={ready || undefined}
              data-waiting={t < start || undefined}
            >
              <span className="oa-hero-vis-ext">{file.ext}</span>
              <span className="oa-hero-vis-name">{file.name}</span>
              <span className="oa-hero-vis-size">{file.size}</span>
              <span className="oa-hero-vis-track">
                <i style={{ width: `${Math.round(done * 100)}%` }} />
              </span>
              <span className="oa-hero-vis-mark">
                {ready ? '✓' : t < start ? '排队' : `${Math.round(done * 100)}%`}
              </span>
            </li>
          );
        })}
      </ul>

      <p className="oa-hero-vis-foot">
        <span>
          落盘在 <code>~/Office Agent/artifacts</code>
        </span>
        <span>点开即用，不用另存</span>
      </p>
    </div>
  );
}