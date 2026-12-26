/**
 * 技能与插件独立图标渲染组件。
 *
 * 职责：根据图标表里的 svg 内层路径渲染一个 24×24 线性图标；数据表在 skillIconData.ts。
 */
export function UniqueGlyph({ markup, size = 18 }: { markup?: string; size?: number }) {
  if (!markup) return null;
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.8}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      dangerouslySetInnerHTML={{ __html: markup }}
    />
  );
}

/** 供测试断言：返回某类图标表的条数（技能 / 插件）。 */
