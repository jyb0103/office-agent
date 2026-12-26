/**
 * 执行轨迹类型模块。
 *
 * 职责：定义轨迹明细 TraceDetail 与归并行 TraceRow，供 ExecutionTrace、归并算法和对话流共用。
 */
import type { TimelineItem } from '../state/workbench';
import type { ReactNode } from 'react';

export interface TraceDetail {
  key: string;
  /** 保持原始 kind，子入口的说明文字才能写「工具调用 / 计划」而不是笼统一句。 */
  kind: TimelineItem['kind'];
  /** 工具名：完成态按工具类型收敛重复行，避免 10 条检索把页面拉长。 */
  toolName?: string;
  /**
   * 这次检索真正落到的站点（完整主机名）。
   * 有它才能把「同一个站被搜了两次」并成一行，也才能挂上站点图标；
   * 运行中的工具还没有结果，这里为空，此时退回按工具名收敛。
   */
  site?: string;
  /** 实际出结果的引擎：360 / bing。 */
  engine?: string;
  /** 本次结果条数、其中官方/专业条数。 */
  hits?: number;
  authoritative?: number;
  /** 本次耗时；合并行要把同站点的多次累加。 */
  durationMs?: number;
  node: ReactNode;
}

/** 明细层渲染用的一行：可能代表一次调用，也可能代表同站点的多次调用。 */
export interface TraceRow {
  key: string;
  detail: TraceDetail;
  /** 归并了几次调用；单次为 1。 */
  merged: number;
  hits: number;
  authoritative: number;
  durationMs: number;
  engines: string[];
}

