import { NewBuildBanner } from '../shared/ui/NewBuildBanner';
import { RouteProgress } from '../shared/ui/RouteProgress';
import { ServiceDownBanner } from '../shared/ui/ServiceDownBanner';
import { StaleBuildBanner } from '../shared/ui/StaleBuildBanner';
import { TitlebarDock } from '../shared/ui/TitlebarDock';
import { AppProviders } from './providers';
import { AppRouter } from './router';

/** 应用入口组件：路由 + 全局 provider（错误边界等）。 */
export default function App() {
  return (
    <AppProviders>
      {/* 顶部 2px 加载光带：整个应用只此一条，快请求不会亮 */}
      <RouteProgress />
      {/* 独立窗口的标题栏让位层：挂在路由外面，任何页面都只有一条拖拽区 */}
      <TitlebarDock />
      {/* 本机服务断开时的提示：桌面图标只是窗口，服务才是程序本体 */}
      <ServiceDownBanner />
      {/* 前端产物比后端旧时的提示：本地没重新构建，看到的会是上一版界面 */}
      <StaleBuildBanner />
      {/* dist 已经换新构建、而当前页面还跑旧 JS：右下角提示刷新 */}
      <NewBuildBanner />
      {/* 路由层自己负责 View Transition；Banner 属于全局家具，不跟着页面切换 */}
      <AppRouter />
    </AppProviders>
  );
}
