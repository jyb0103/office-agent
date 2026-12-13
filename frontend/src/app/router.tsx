import { createBrowserRouter, Navigate, Outlet, RouterProvider } from 'react-router-dom';
import { ArtifactsPage } from '../features/artifacts';
import { AuditPage } from '../features/audit';
import { KnowledgePage } from '../features/knowledge';
import { ProjectPage } from '../features/projects';
import { SettingsPage } from '../features/settings';
import { SkillsPage } from '../features/skills';
import { WorkbenchPage } from '../features/workbench';

/**
 * 路由外壳：只负责给页面一个稳定的高度，不再用 `key={pathname}` 整棵重挂。
 *
 * 之前的换页动画靠「pathname 一变就换 key」，代价是页面组件、顶栏、列表状态
 * 全部重建：滚动位置丢失、接口重新请求、骨架屏闪一下，动画再顺也像在“刷新”。
 * 现在改用 React Router data router 的 View Transition：旧页面快照保留，新页面
 * 在同一个 DOM 树里切换，浏览器负责合成过渡；不支持 View Transition 的浏览器
 * 直接切换，不额外制造淡入淡出。
 */
function RouteFrame() {
  return (
    <div className="route-frame">
      <Outlet />
    </div>
  );
}

/** 路由表：工作台 + 产物/审计/设置/技能 + 项目页 + 独立知识库检索页。 */
const appRouter = createBrowserRouter([
  {
    element: <RouteFrame />,
    children: [
      { path: '/', element: <WorkbenchPage /> },
      { path: '/settings', element: <SettingsPage /> },
      { path: '/artifacts', element: <ArtifactsPage /> },
      { path: '/audit', element: <AuditPage /> },
      { path: '/skills', element: <SkillsPage /> },
      { path: '/projects/:projectId', element: <ProjectPage /> },
      { path: '/knowledge', element: <KnowledgePage /> },
      { path: '*', element: <Navigate to="/" replace /> },
    ],
  },
]);

export function AppRouter() {
  return <RouterProvider router={appRouter} />;
}
