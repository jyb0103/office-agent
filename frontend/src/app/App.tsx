import { BrowserRouter } from 'react-router-dom';
import { ServiceDownBanner } from '../shared/ui/ServiceDownBanner';
import { StaleBuildBanner } from '../shared/ui/StaleBuildBanner';
import { TitlebarDock } from '../shared/ui/TitlebarDock';
import { AppProviders } from './providers';
import { AppRouter } from './router';

/** 应用入口组件：路由 + 全局 provider（错误边界等）。 */
export default function App() {
  return (
    <BrowserRouter>
      <AppProviders>
        {/* 独立窗口的标题栏让位层：挂在路由外面，任何页面都只有一条拖拽区 */}
        <TitlebarDock />
        {/* 本机服务断开时的提示：桌面图标只是窗口，服务才是程序本体 */}
        <ServiceDownBanner />
        {/* 前端产物比后端旧时的提示：本地没重新构建，看到的会是上一版界面 */}
        <StaleBuildBanner />
        <AppRouter />
      </AppProviders>
    </BrowserRouter>
  );
}
