import { useEffect } from 'react';
import { createBrowserRouter, Navigate, Outlet, RouterProvider } from 'react-router-dom';
import { ArtifactsPage } from '../features/artifacts';
import { AuditPage } from '../features/audit';
import { LoginPage, useAuth } from '../features/auth';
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

/**
 * 未登录时整页跳到静态展示页（frontend/public/welcome.html，服务端用干净的 /welcome 提供）。
 * 必须整页跳转：展示页是独立 HTML，不归 React Router 管。
 */
function WelcomeRedirect() {
  useEffect(() => {
    window.location.replace('/welcome');
  }, []);
  return <div className="route-frame grid place-items-center text-sm text-muted">正在打开产品展示页…</div>;
}

/** 登录守卫：只认后端 /auth/me 的结果，不看 localStorage 之类的本地标记。 */
function AuthGate() {
  const auth = useAuth();
  if (auth.loading) {
    return <div className="route-frame grid place-items-center text-sm text-muted">正在检查登录态…</div>;
  }
  if (!auth.known) {
    // 还没拿到服务端的确定答复（例如后端正好在重启）：不能当成未登录踢去展示页。
    return (
      <div className="route-frame grid place-items-center px-6">
        <div className="w-full max-w-[460px] rounded-card border border-line bg-surface p-6 text-center shadow-card">
          <p className="text-title font-semibold text-ink">暂时无法确认登录状态</p>
          <p className="mt-2 text-mini leading-relaxed text-muted">
            本机服务可能正在重启或短暂不可用，当前不会被退出登录。服务恢复后会自动重试，也可以手动再试一次。
          </p>
          {auth.probeFailed ? (
            <button
              type="button"
              onClick={() => void auth.refresh().catch(() => undefined)}
              className="mt-4 inline-flex h-9 items-center justify-center rounded-control bg-brand-solid px-4 text-regular font-medium text-white shadow-card transition-colors hover:bg-brand-solid-hover"
            >
              重试
            </button>
          ) : null}
        </div>
      </div>
    );
  }
  if (auth.authRequired && !auth.authenticated) {
    // 未登录先落到展示页：先讲清楚这是什么，再由页面上的按钮去 /login。
    return <WelcomeRedirect />;
  }
  return <Outlet />;
}

/** 路由表：登录页 + 工作台 + 产物/审计/设置/技能 + 项目页 + 独立知识库检索页（展示页在 /welcome 独立提供）。 */
const appRouter = createBrowserRouter([
  {
    element: <RouteFrame />,
    children: [
      // 正常情况下 /welcome 由服务端直接回 welcome.html；这里是静态文件缺失时的兜底，避免来回重定向。
      {
        path: '/welcome',
        element: (
          <div className="route-frame grid place-items-center text-sm text-muted">
            产品展示页尚未生成，请重新构建前端后再试。
          </div>
        ),
      },
      { path: '/login', element: <LoginPage /> },
      {
        element: <AuthGate />,
        children: [
          { path: '/', element: <WorkbenchPage /> },
          { path: '/settings', element: <SettingsPage /> },
          { path: '/artifacts', element: <ArtifactsPage /> },
          { path: '/audit', element: <AuditPage /> },
          { path: '/skills', element: <SkillsPage /> },
          { path: '/projects/:projectId', element: <ProjectPage /> },
          { path: '/knowledge', element: <KnowledgePage /> },
        ],
      },
      { path: '*', element: <Navigate to="/" replace /> },
    ],
  },
]);

export function AppRouter() {
  return <RouterProvider router={appRouter} />;
}
