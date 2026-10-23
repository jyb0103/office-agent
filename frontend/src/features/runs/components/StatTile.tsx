/** 运行中心/审计页共用的小统计块。 */
export function StatTile({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-control border border-line bg-surface px-3 py-2">
      <div className="text-caption text-faint">{label}</div>
      <div className="mt-0.5 text-regular font-semibold text-ink">{value}</div>
    </div>
  );
}
