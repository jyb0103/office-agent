import { useRamp } from './useCycle';
import type { StatItem } from '../showcase';

/**
 * 审计这块要回答一个很实际的问题：「花了吗、花了多少」。
 * 所以是一块会自己画出来的曲线 + 三个数完就停住的数字 + 一串逐笔回执，
 * 而不是三个静态大字。
 */

const LEDGER = [
  { at: '09:41', task: '周报.docx', cost: '0.42' },
  { at: '10:07', task: '预算表.xlsx', cost: '0.31' },
  { at: '10:26', task: '汇报.pptx', cost: '0.68' },
  { at: '11:02', task: '成片.mp4', cost: '1.24' },
] as const;

const CURVE =
  'M0 66 C 26 60, 42 68, 62 55 S 96 40, 118 46 S 150 30, 172 34 S 206 14, 232 20 S 272 8, 320 12';

interface Props {
  playing: boolean;
  stats?: StatItem[];
}

function format(value: number, decimals = 0): string {
  return value.toLocaleString('zh-CN', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

export function AuditLedger({ playing, stats = [] }: Props) {
  const ramp = useRamp(playing);
  const ease = 1 - (1 - ramp) ** 3;

  return (
    <div className="oa-vis oa-vis-audit">
      <div className="oa-vis-bar">
        <span className="oa-vis-bar-title">用量看板 · 近 30 天</span>
        <span className="oa-vis-bar-meta">按调用逐笔记账</span>
      </div>

      <div className="oa-vis-chart">
        <svg viewBox="0 0 320 84" preserveAspectRatio="none" aria-hidden="true">
          <defs>
            <linearGradient id="oa-audit-fill" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="rgba(47,107,255,0.28)" />
              <stop offset="100%" stopColor="rgba(47,107,255,0)" />
            </linearGradient>
          </defs>
          <path d={`${CURVE} L320 84 L0 84 Z`} fill="url(#oa-audit-fill)" data-fade={playing || undefined} />
          <path
            d={CURVE}
            pathLength={1}
            fill="none"
            stroke="#2f6bff"
            strokeWidth="2"
            strokeLinecap="round"
            data-draw={playing || undefined}
          />
        </svg>
        <span className="oa-vis-chart-axis">11-15</span>
        <span className="oa-vis-chart-axis">12-15</span>
      </div>

      <ul className="oa-vis-stats">
        {stats.map((stat) => (
          <li key={stat.label}>
            <span className="oa-vis-stat-value">
              {stat.prefix}
              {format(stat.value * ease, stat.decimals ?? 0)}
              {stat.suffix}
            </span>
            <span className="oa-vis-stat-label">{stat.label}</span>
          </li>
        ))}
      </ul>

      <ul className="oa-vis-ledger">
        {LEDGER.map((row, index) => (
          <li key={row.at} style={{ animationDelay: `${index * 120}ms` }} data-on={playing || undefined}>
            <span className="oa-vis-ledger-at">{row.at}</span>
            <span className="oa-vis-ledger-task">{row.task}</span>
            <span className="oa-vis-ledger-cost">¥{row.cost}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}