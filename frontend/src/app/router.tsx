import { Navigate, Route, Routes } from 'react-router-dom';
import { ArtifactsPage } from '../features/artifacts';
import { AuditPage } from '../features/audit';
import { SettingsPage } from '../features/settings';
import { WorkbenchPage } from '../features/workbench';
import { PlaceholderPage } from '../shared/ui';

/** 路由表：工作台 + 产物中心/审计用量/设置 + 知识库占位页。 */
export function AppRouter() {
  return (
    <Routes>
      <Route path="/" element={<WorkbenchPage />} />
      <Route path="/settings" element={<SettingsPage />} />
      <Route path="/artifacts" element={<ArtifactsPage />} />
      <Route path="/audit" element={<AuditPage />} />
      <Route path="/knowledge" element={<PlaceholderPage routeKey="knowledge" />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
