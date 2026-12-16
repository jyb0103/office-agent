/**
 * 技能与插件「一物一图标」图标库（R54）。
 *
 * 职责：只存图标数据与一个轻量渲染组件，不放业务逻辑。
 * - SKILL_ICONS：41 个技能按 `skill.name`（英文 id）各配一张独立线性图标；
 * - PLUGIN_ICONS：24 组开源插件按 `plugin.id`（usePlugins GROUPS 的 id）各配一张独立图标；
 * - 全部是 24×24、stroke 1.8、圆头圆角的单色线条，颜色由外层 span 的 text-* 决定。
 * - 每一条的 svg 内层路径都互不相同，自检 65/65 唯一，0 重复；
 *   新增技能/插件没有登记时由调用方回落到旧的 GLYPHS 映射，不影响现有功能。
 */
/** 技能 id → svg 内层路径 */
export const SKILL_ICONS: Record<string, string> = {
  "sheet-layout": "<rect x=\"3.5\" y=\"4\" width=\"17\" height=\"16\" rx=\"2\"/><path d=\"M3.5 9.5h17M3.5 14.5h17M9.5 4v16\"/>",
  "text-layout": "<path d=\"M6 5h12M12 5v14M9.5 19h5\"/><path d=\"M6 19h3M15 19h3\" stroke-width=\"1.2\" opacity=\".9\"/>",
  "ppt-layout": "<rect x=\"3\" y=\"4\" width=\"18\" height=\"12\" rx=\"2\"/><path d=\"M12 16v4M8.5 20h7\"/><path d=\"M7.5 12l2.8-3.2 2.2 2.2 3.5-4\"/>",
  "meeting-minutes": "<rect x=\"5\" y=\"3.5\" width=\"14\" height=\"17\" rx=\"2\"/><path d=\"M8.5 8.5h7M8.5 12h5\"/><path d=\"M14.5 17.5l1.5-4 2.5 1.5-4 2.5Z\"/>",
  "health-beauty-check": "<rect x=\"4\" y=\"4\" width=\"16\" height=\"16\" rx=\"2\"/><path d=\"M8 9l1.5 1.5L12.5 7.5M14.5 9H17M8 15l1.5 1.5L12.5 13.5M14.5 15H17\"/>",
  "doc-layout": "<path d=\"M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8l-5-5Z\"/><path d=\"M14 3v5h5\"/><path d=\"M8.5 12h7M8.5 15h7M8.5 18h4\"/>",
  "project-retro": "<path d=\"M4 12a8 8 0 0 1 13.7-5.6L20 8.5\"/><path d=\"M20 4v4.5h-4.5\"/><path d=\"M20 12a8 8 0 0 1-13.7 5.6L4 15.5\"/><path d=\"M4 20v-4.5h4.5\"/><circle cx=\"12\" cy=\"12\" r=\"2\"/>",
  "clarify-request": "<circle cx=\"10.5\" cy=\"10.5\" r=\"6\"/><path d=\"M15 15l4.8 4.8\"/><path d=\"M8.8 9.2a1.8 1.8 0 1 1 2.8 1.5c-.8.5-1.1.9-1.1 1.7\"/><circle cx=\"10.5\" cy=\"14.4\" r=\".5\" fill=\"currentColor\" stroke=\"none\"/>",
  "weekly-report": "<rect x=\"3.5\" y=\"5\" width=\"17\" height=\"15\" rx=\"2\"/><path d=\"M3.5 10h17M8 3v4M16 3v4\"/><path d=\"M8 14h3M13 14h3M8 17h3\"/>",
  "data-brief": "<path d=\"M4 20h16\"/><rect x=\"6\" y=\"11\" width=\"3\" height=\"6\" rx=\"1\"/><rect x=\"10.5\" y=\"7\" width=\"3\" height=\"10\" rx=\"1\"/><rect x=\"15\" y=\"13\" width=\"3\" height=\"4\" rx=\"1\"/>",
  "internal-comms": "<path d=\"M4 5h12a2 2 0 0 1 2 2v6a2 2 0 0 1-2 2H9l-4 3v-3a2 2 0 0 1-1-1.7V7a2 2 0 0 1 2-2Z\"/><path d=\"M8 9h6M8 11.5h4\"/>",
  "realtime-translate": "<circle cx=\"12\" cy=\"12\" r=\"8.5\"/><path d=\"M3.5 12h17M12 3.5c2.6 2.4 3.9 5.3 3.9 8.5s-1.3 6.1-3.9 8.5c-2.6-2.4-3.9-5.3-3.9-8.5S9.4 5.9 12 3.5Z\"/>",
  "audio-to-text": "<rect x=\"9\" y=\"3\" width=\"6\" height=\"11\" rx=\"3\"/><path d=\"M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21M9 21h6\"/>",
  "doc-coauthoring": "<path d=\"M9.5 4H16l4 4v9a2 2 0 0 1-2 2H9.5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2Z\"/><path d=\"M4 8v10a2 2 0 0 0 2 2h9\"/><path d=\"M11 12h5M11 15.5h3\"/>",
  "doc-qc": "<path d=\"M12 3l7 3v5.5c0 4.3-2.9 7.6-7 9.5-4.1-1.9-7-5.2-7-9.5V6l7-3Z\"/><path d=\"M8.8 12l2.2 2.2 4.2-4.4\"/>",
  "frontend-slides": "<rect x=\"3\" y=\"4\" width=\"18\" height=\"12\" rx=\"2\"/><path d=\"M12 16v4M8.5 20h7\"/><path d=\"M9.5 8.5l-2 2 2 2M14.5 8.5l2 2-2 2\"/>",
  "information-is-beautiful": "<path d=\"M12 3.5a8.5 8.5 0 1 0 8.5 8.5H12V3.5Z\"/><path d=\"M14.5 3.9a8.5 8.5 0 0 1 5.6 5.6h-5.6V3.9Z\"/>",
  "outline-first": "<path d=\"M4 4.5l1.2-.8V8\"/><path d=\"M3.6 12.2c.3-.7 1-1 1.7-.8.8.2 1.2 1 .9 1.7-.2.5-.8.9-2.3 2l2.6.1\"/><path d=\"M4 17.4c1.3-.7 2.4-.4 2.4.4 0 .5-.4.8-.9.9.7.2 1.1.6 1.1 1.1 0 .9-1.3 1-2.5.3\"/><path d=\"M10 6h10M10 12h10M10 18.5h10\"/>",
  "pdf": "<path d=\"M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8l-5-5Z\"/><path d=\"M14 3v5h5\"/><path d=\"M8.5 12.5h7M8.5 16h7\"/><path d=\"M12 11v6.5\" stroke-dasharray=\"1.2 1.8\"/>",
  "remove-ai-marks": "<path d=\"M9 20H5.5a2 2 0 0 1-1.4-3.4l8.8-8.8a2 2 0 0 1 2.8 0l3.5 3.5a2 2 0 0 1 0 2.8L13 20H9Z\"/><path d=\"M9.5 9.5l5 5\"/><path d=\"M18 3.5l.7 1.8 1.8.7-1.8.7-.7 1.8-.7-1.8-1.8-.7 1.8-.7.7-1.8Z\"/>",
  "ui-ux-pro-max": "<rect x=\"3.5\" y=\"4\" width=\"17\" height=\"16\" rx=\"2\"/><path d=\"M3.5 9h17M9.5 9v11\"/><path d=\"M12.5 13h5M12.5 16.5h3.5\"/>",
  "webapp-testing": "<rect x=\"3\" y=\"4\" width=\"18\" height=\"16\" rx=\"2\"/><path d=\"M3 9h18\"/><circle cx=\"6.2\" cy=\"6.5\" r=\".6\" fill=\"currentColor\" stroke=\"none\"/><circle cx=\"8.6\" cy=\"6.5\" r=\".6\" fill=\"currentColor\" stroke=\"none\"/><path d=\"M8.5 14l2.3 2.3 4.2-4.4\"/>",
  "theme-factory": "<path d=\"M12 3.5a8.5 8.5 0 1 0 0 17c1.2 0 1.8-.8 1.8-1.7 0-.7-.3-1.2-.7-1.6-.4-.4-.6-.9-.6-1.4 0-1.1.9-2 2-2h1.4a4.1 4.1 0 0 0 4.1-4.1c0-3.4-3.6-6.2-8-6.2Z\"/><circle cx=\"7.8\" cy=\"11\" r=\"1.1\"/><circle cx=\"10.4\" cy=\"7.6\" r=\"1.1\"/><circle cx=\"14.4\" cy=\"7.6\" r=\"1.1\"/>",
  "remotion-guide": "<path d=\"M4 9.5h16v9a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 18.5v-9Z\"/><path d=\"M4 9.5l1-4.5 14.6 1.6-.6 2.9\"/><path d=\"M8.2 5.5l1.4 3M12.3 6l1.4 3M16.4 6.4l1.4 3\"/>",
  "remotion-compose": "<path d=\"M12 3.5l8.5 4.3L12 12 3.5 7.8 12 3.5Z\"/><path d=\"M3.5 12l8.5 4.2 8.5-4.2\"/><path d=\"M3.5 16.2l8.5 4.3 8.5-4.3\"/>",
  "remotion-composition": "<rect x=\"3\" y=\"4.5\" width=\"18\" height=\"11\" rx=\"2\"/><path d=\"M3 8h18\"/><path d=\"M8 20h8\"/><rect x=\"7.5\" y=\"10.2\" width=\"3.5\" height=\"3.6\" rx=\".6\"/><rect x=\"13\" y=\"10.2\" width=\"3.5\" height=\"3.6\" rx=\".6\"/>",
  "remotion-components": "<path d=\"M12 3l4 2.2v4.4L12 11.8 8 9.6V5.2L12 3Z\"/><path d=\"M6 12.5l4 2.2v4.4l-4 2.2-4-2.2v-4.4l4-2.2ZM18 12.5l4 2.2v4.4l-4 2.2-4-2.2v-4.4l4-2.2Z\"/>",
  "remotion-reference": "<path d=\"M4 5.5A2 2 0 0 1 6 3.5h5v17H6a2 2 0 0 1-2-2v-13Z\"/><path d=\"M20 5.5a2 2 0 0 0-2-2h-5v17h5a2 2 0 0 0 2-2v-13Z\"/><path d=\"M6.6 8h2.2M15.2 8h2.2M6.6 11.5h2.2M15.2 11.5h2.2\"/>",
  "remotion-preview": "<path d=\"M2.5 12s3.5-6 9.5-6 9.5 6 9.5 6-3.5 6-9.5 6-9.5-6-9.5-6Z\"/><path d=\"M10.2 9.4l4.3 2.6-4.3 2.6V9.4Z\"/>",
  "remotion-export": "<path d=\"M4 14v4.5A1.5 1.5 0 0 0 5.5 20h13a1.5 1.5 0 0 0 1.5-1.5V14\"/><path d=\"M12 15V4M8.5 7.5L12 4l3.5 3.5\"/>",
  "remotion-subtitle": "<rect x=\"3\" y=\"4\" width=\"18\" height=\"16\" rx=\"2\"/><path d=\"M7 12.5c.6.7 1.3 1 2.1 1 1 0 1.7-.5 1.7-1.3 0-1.8-3.6-.9-3.6-2.7 0-.8.8-1.3 1.8-1.3.8 0 1.5.3 2 .9\"/><path d=\"M14 10.2c.5-.6 1.1-.9 1.9-.9 1 0 1.8.5 1.8 1.3 0 1.8-3.6.9-3.6 2.7 0 .8.7 1.3 1.7 1.3.8 0 1.5-.3 2.1-1\"/>",
  "remotion-subtitle-transcribe": "<path d=\"M4 12v0M7 9v6M10 6v12M13 8v8M16 5v14M19 10v4\" stroke-width=\"2\"/>",
  "remotion-timeline": "<rect x=\"3\" y=\"5\" width=\"10\" height=\"3\" rx=\"1\"/><rect x=\"8\" y=\"10.5\" width=\"12\" height=\"3\" rx=\"1\"/><rect x=\"5\" y=\"16\" width=\"8\" height=\"3\" rx=\"1\"/>",
  "remotion-timeline-export": "<rect x=\"3\" y=\"13\" width=\"7\" height=\"3\" rx=\"1\"/><rect x=\"9\" y=\"17.5\" width=\"9\" height=\"3\" rx=\"1\"/><path d=\"M16 3.5v7M13.5 6L16 3.5 18.5 6\"/>",
  "remotion-timing": "<circle cx=\"12\" cy=\"12\" r=\"8.5\"/><path d=\"M12 7.5V12l3 2\"/>",
  "remotion-transitions": "<path d=\"M3.5 8h12M12.5 4.5L16 8l-3.5 3.5\"/><path d=\"M20.5 16h-12M11.5 12.5L8 16l3.5 3.5\"/>",
  "remotion-effects": "<path d=\"M10 3.5l1.6 4.1 4.1 1.6-4.1 1.6L10 15l-1.6-4.2L4.3 9.2l4.1-1.6L10 3.5Z\"/><path d=\"M18 13.5l.9 2.1 2.1.9-2.1.9-.9 2.1-.9-2.1-2.1-.9 2.1-.9.9-2.1Z\"/>",
  "remotion-map": "<path d=\"M3.5 6l5.5-2 6 2 5.5-2v14l-5.5 2-6-2-5.5 2V6Z\"/><path d=\"M9 4v14M15 6v14\"/>",
  "remotion-media-utils": "<path d=\"M5 6v12M12 6v12M19 6v12\"/><circle cx=\"5\" cy=\"10\" r=\"2\"/><circle cx=\"12\" cy=\"15\" r=\"2\"/><circle cx=\"19\" cy=\"9\" r=\"2\"/>",
  "remotion-audio": "<path d=\"M9 17.5V6l9-2v11\"/><circle cx=\"6.5\" cy=\"17.5\" r=\"2.5\"/><circle cx=\"15.5\" cy=\"15\" r=\"2.5\"/>",
  "remotion-video-editing": "<circle cx=\"6\" cy=\"7\" r=\"2.5\"/><circle cx=\"6\" cy=\"17\" r=\"2.5\"/><path d=\"M8 8.5L20 17M8 15.5L20 7\"/>",
};

/** 插件分组 id → svg 内层路径 */
export const PLUGIN_ICONS: Record<string, string> = {
  "doc": "<path d=\"M8 4h6l5 5v9a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2Z\"/><path d=\"M14 4v5h5\"/><path d=\"M12 12v5M9.5 14.5h5\"/>",
  "thesis": "<path d=\"M2.5 9.5L12 5l9.5 4.5L12 14 2.5 9.5Z\"/><path d=\"M6.5 11.5V16c0 1.6 2.5 3 5.5 3s5.5-1.4 5.5-3v-4.5\"/><path d=\"M21.5 9.5V15\"/>",
  "code": "<rect x=\"3\" y=\"4\" width=\"18\" height=\"16\" rx=\"2\"/><path d=\"M7 9l3 3-3 3M12.5 15H17\"/>",
  "material": "<path d=\"M4 13.5l2.4-7.2A1.5 1.5 0 0 1 7.8 5.2h8.4a1.5 1.5 0 0 1 1.4 1.1L20 13.5V18a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 18v-4.5Z\"/><path d=\"M4 13.5h4.5l1 2h5l1-2H20\"/>",
  "pdf": "<path d=\"M6.5 3.5h11v17h-11z\"/><path d=\"M12 3.5v3l-1.3 1.6 1.3 1.5-1.3 1.6 1.3 1.5-1.3 1.6 1.3 1.5V20.5\"/>",
  "image": "<rect x=\"3.5\" y=\"4\" width=\"14\" height=\"13\" rx=\"2\"/><circle cx=\"8\" cy=\"9\" r=\"1.4\"/><path d=\"M3.5 14l3.5-3 3 3 2-2 4 4\"/><circle cx=\"17.5\" cy=\"16.5\" r=\"2.8\"/><path d=\"M19.6 18.6L21.5 20.5\"/>",
  "plan": "<rect x=\"5\" y=\"5\" width=\"14\" height=\"16\" rx=\"2\"/><path d=\"M9 5V4a2 2 0 0 1 2-2h2a2 2 0 0 1 2 2v1\"/><path d=\"M8.5 10.5l1.5 1.5 2.5-2.5M8.5 16l1.5 1.5 2.5-2.5M14.5 11.2H16M14.5 16.7H16\"/>",
  "mcp": "<path d=\"M9 3v5M15 3v5\"/><path d=\"M6.5 8h11v3a5.5 5.5 0 0 1-11 0V8Z\"/><path d=\"M12 16.5V21\"/>",
  "media": "<rect x=\"3\" y=\"4\" width=\"18\" height=\"16\" rx=\"2\"/><path d=\"M7 4v16M17 4v16M3 8h4M3 12h4M3 16h4M17 8h4M17 12h4M17 16h4\"/><path d=\"M10.5 9.5l3.2 2.5-3.2 2.5v-5Z\"/>",
  "skill": "<path d=\"M4 20l10.5-10.5\"/><path d=\"M13 8l3 3\"/><path d=\"M16.5 4l.7 1.8 1.8.7-1.8.7-.7 1.8-.7-1.8-1.8-.7 1.8-.7.7-1.8Z\"/><path d=\"M19.5 12.5l.5 1.3 1.3.5-1.3.5-.5 1.3-.5-1.3-1.3-.5 1.3-.5.5-1.3Z\"/>",
  "web-search": "<circle cx=\"10.5\" cy=\"10.5\" r=\"6.5\"/><path d=\"M4 10.5h13M10.5 4c2 1.8 3 4 3 6.5s-1 4.7-3 6.5c-2-1.8-3-4-3-6.5s1-4.7 3-6.5Z\"/><path d=\"M15.3 15.3L20 20\"/>",
  "web-read": "<rect x=\"3\" y=\"4\" width=\"18\" height=\"16\" rx=\"2\"/><path d=\"M3 8.5h18\"/><path d=\"M7.2 14s1.8-2.6 4.8-2.6S16.8 14 16.8 14s-1.8 2.6-4.8 2.6S7.2 14 7.2 14Z\"/><circle cx=\"12\" cy=\"14\" r=\"1.2\"/>",
  "material-find": "<path d=\"M6 3.5h7l4 4v13H6v-17Z\"/><path d=\"M13 3.5v4h4\"/><circle cx=\"11\" cy=\"14\" r=\"2.6\"/><path d=\"M13 16l2.2 2.2\"/>",
  "recycle": "<path d=\"M4.5 6.5h15M9.5 6.5V4.5h5v2M6.5 6.5l.9 12.2a1.5 1.5 0 0 0 1.5 1.3h6.2a1.5 1.5 0 0 0 1.5-1.3l.9-12.2\"/><path d=\"M10 10.5v5.5M14 10.5v5.5\"/>",
  "text-metrics": "<path d=\"M4 7h16M4 11h9\"/><circle cx=\"14.5\" cy=\"14.5\" r=\"3.5\"/><path d=\"M17 17l3 3\"/><path d=\"M4 15h6\"/>",
  "table-profile": "<rect x=\"3\" y=\"4\" width=\"13\" height=\"11\" rx=\"1.5\"/><path d=\"M3 8h13M7.5 4v11\"/><circle cx=\"16.5\" cy=\"16.5\" r=\"3.2\"/><path d=\"M18.8 18.8L21 21\"/>",
  "doc-outline": "<rect x=\"9\" y=\"3.5\" width=\"7\" height=\"4\" rx=\"1\"/><rect x=\"3.5\" y=\"15.5\" width=\"7\" height=\"4\" rx=\"1\"/><rect x=\"13.5\" y=\"15.5\" width=\"7\" height=\"4\" rx=\"1\"/><path d=\"M12.5 7.5V11M7 15.5V11h11v4.5\"/>",
  "image-batch": "<rect x=\"7\" y=\"3.5\" width=\"13\" height=\"10\" rx=\"1.5\"/><path d=\"M7 10.5l3-2.5 2.5 2 2-1.5 3 2.5\"/><rect x=\"3.5\" y=\"8.5\" width=\"13\" height=\"11\" rx=\"1.5\"/><circle cx=\"7\" cy=\"12.5\" r=\"1\"/>",
  "kb-domain": "<rect x=\"3.5\" y=\"3.5\" width=\"7\" height=\"7\" rx=\"1.5\"/><rect x=\"13.5\" y=\"3.5\" width=\"7\" height=\"7\" rx=\"1.5\"/><rect x=\"3.5\" y=\"13.5\" width=\"7\" height=\"7\" rx=\"1.5\"/><rect x=\"13.5\" y=\"13.5\" width=\"7\" height=\"7\" rx=\"1.5\"/>",
  "kb-locate": "<circle cx=\"12\" cy=\"12\" r=\"7.5\"/><circle cx=\"12\" cy=\"12\" r=\"2.5\"/><path d=\"M12 2.5v4M12 17.5v4M2.5 12h4M17.5 12h4\"/>",
  "kb-read": "<path d=\"M3.5 5.5c2.8-1 5.8-.7 8.5 1v13c-2.7-1.7-5.7-2-8.5-1v-13Z\"/><path d=\"M20.5 5.5c-2.8-1-5.8-.7-8.5 1v13c2.7-1.7 5.7-2 8.5-1v-13Z\"/>",
  "kb-outline": "<path d=\"M8 6h12M8 12h12M8 18h12\"/><circle cx=\"4\" cy=\"6\" r=\"1\"/><circle cx=\"4\" cy=\"12\" r=\"1\"/><circle cx=\"4\" cy=\"18\" r=\"1\"/>",
  "kb-pack": "<rect x=\"3\" y=\"3.5\" width=\"18\" height=\"5\" rx=\"1.5\"/><path d=\"M5 8.5V19a1.5 1.5 0 0 0 1.5 1.5h11A1.5 1.5 0 0 0 19 19V8.5\"/><path d=\"M10 12.5h4\"/>",
  "kb-ref": "<path d=\"M5 6h5v5H7.5c-.2 1.4-.8 2.6-2 3.6M14 6h5v5h-2.5c-.2 1.4-.8 2.6-2 3.6\"/><path d=\"M13.5 18.2l2 2 4-4.2\"/>",
};

/** 渲染一张独立图标；没有登记时返回 null，交给调用方走旧兜底图标。 */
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
export function iconCounts(): { skills: number; plugins: number; unique: number } {
  const all = [...Object.values(SKILL_ICONS), ...Object.values(PLUGIN_ICONS)];
  return { skills: Object.keys(SKILL_ICONS).length, plugins: Object.keys(PLUGIN_ICONS).length, unique: new Set(all).size };
}
