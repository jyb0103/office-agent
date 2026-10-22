/**
 * 特性开关（计划书 6.4）：占位页入口按需开启。
 * 关掉只隐藏入口，路由仍注册，后续接入不需要改构建配置。
 */
export interface FeatureFlags {
  settings: boolean;
  knowledge: boolean;
  tasks: boolean;
  /** 审计入口：主链路完成后出现，属本版功能。 */
  audit: boolean;
}

export const FEATURE_FLAGS: FeatureFlags = {
  settings: true,
  knowledge: true,
  tasks: true,
  audit: true,
};

export type PlaceholderRoute = 'settings' | 'knowledge' | 'tasks';

export const PLACEHOLDER_NAV: Array<{
  key: PlaceholderRoute;
  label: string;
  path: string;
  description: string;
}> = [
  { key: 'settings', label: '设置', path: '/settings', description: '模型、连接器与审批策略配置' },
  { key: 'knowledge', label: '知识库', path: '/knowledge', description: '沉淀常用模板与素材' },
  { key: 'tasks', label: '任务中心', path: '/tasks', description: '批量任务与定时运行' },
];
