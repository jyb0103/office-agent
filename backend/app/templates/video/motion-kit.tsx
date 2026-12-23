/**
 * motion-kit.tsx — Office-Agent 内置动态图形共享组件入口（R118）
 *
 * 由 media.render_video(kit=True) 自动注入到 Root.tsx 所在目录；
 * 具体组件按职责拆在 ./motion-kit/ 目录下：theme / motion / icons / backdrop /
 * chrome / primitives / visuals / charts。所有颜色、文案、数据由 props 驱动，
 * 组件本身不绑定题材；需要覆盖时传同名 motion-kit.tsx 或 motion-kit/ 文件即可。
 */
export * from './motion-kit/index';