/**
 * motion-kit/index.tsx — 内置动态图形组件库统一出口
 *
 * 按职责分层：theme（主题）、motion（时间/缓动）、icons（图标）、
 * backdrop（背景装饰）、chrome（顶栏/进度）、primitives（基础原语）、
 * hero（开场/片尾主视觉锁合）、visuals（场景构图）、charts（图表）、
 * timeline（多场景重叠交叉淡化时间线）。
 * 调用方只需从 './motion-kit' 导入。
 */
export * from './theme';
export * from './motion';
export * from './icons';
export * from './backdrop';
export * from './chrome';
export * from './layout';
export * from './primitives';
export * from './hero';
export * from './visuals';
export * from './charts';
export * from './timeline';