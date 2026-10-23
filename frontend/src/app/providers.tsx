import { ErrorBoundary } from './error-boundary';
import type { ReactNode } from 'react';

/**
 * 全局 provider 组合点。
 * 目前只有错误边界；后续新增主题/鉴权/查询缓存时都在这里挂载，App 不改。
 */
export function AppProviders({ children }: { children: ReactNode }) {
  return <ErrorBoundary>{children}</ErrorBoundary>;
}
