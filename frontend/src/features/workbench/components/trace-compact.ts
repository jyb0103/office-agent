/**
 * 执行轨迹归并算法。
 *
 * 职责：把同站点/同工具的多次检索合并成一行，并给出隐藏条数；纯函数，无 React 依赖。
 */
import type { TraceDetail, TraceRow } from './trace-types';

/** 单次调用折成一行；合并行也用这个起点，再往叠加统计。 */
export function rowOf(detail: TraceDetail, merged = 1): TraceRow {
  return {
    key: detail.key,
    detail,
    merged,
    hits: detail.hits ?? 0,
    authoritative: detail.authoritative ?? 0,
    durationMs: detail.durationMs ?? 0,
    engines: detail.engine ? [detail.engine] : [],
  };
}

/**
 * 完成态默认只留每种工具的最后一次成功步骤，检索则按站点归并。
 *
 * 真实联网任务常有 6–10 次 `web.search`，逐行摊开会把「深度思考 / 来源卡」
 * 挤到几屏之外；来源数据本身在 WebEvidence 里完整保留，这里只收敛过程明细。
 *
 * 检索的重复有两种：同一种工具做了很多次，和同一个站点被搜了很多次。
 * 后者才是用户眼里的「重复」——查的都是同一所学校，门户、教务处、学院各一条，
 * 就该一行说完；换了站点才是真正新开一条，也才配得上另一个图标。
 */
export function compactTraceDetails(details: TraceDetail[]): {
  items: TraceRow[];
  hidden: number;
} {
  if (details.length <= 4) {
    return { items: details.map((detail) => rowOf(detail)), hidden: 0 };
  }
  const seenTools = new Set<string>();
  const kept: TraceRow[] = [];
  const bySite = new Map<string, TraceRow>();
  for (let index = details.length - 1; index >= 0; index -= 1) {
    const detail = details[index];
    if (!detail) continue;
    const groupKey = detail.site ? `${detail.toolName || ''}|${detail.site}` : '';
    if (groupKey) {
      const existing = bySite.get(groupKey);
      if (existing) {
        existing.merged += 1;
        existing.hits += detail.hits ?? 0;
        existing.authoritative += detail.authoritative ?? 0;
        existing.durationMs += detail.durationMs ?? 0;
        if (detail.engine && !existing.engines.includes(detail.engine)) {
          // 从后往前扫，越晚遇到的越早发生；插到前面才是时间顺序。
          existing.engines.unshift(detail.engine);
        }
        continue;
      }
      const row = rowOf(detail);
      bySite.set(groupKey, row);
      kept.push(row);
      continue;
    }
    if (detail.kind === 'tool' && detail.toolName) {
      if (seenTools.has(detail.toolName)) continue;
      seenTools.add(detail.toolName);
    }
    kept.push(rowOf(detail));
  }
  kept.reverse();
  // 被并掉的是「行数差」，不是「次数差」：6 行同站点收成 1 行，hidden 就是 5。
  return { items: kept, hidden: details.length - kept.length };
}
