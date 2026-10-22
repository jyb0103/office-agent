import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { Workbench } from './pages/Workbench';
import { PlaceholderPage } from './pages/PlaceholderPage';

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Workbench />} />
        <Route path="/settings" element={<PlaceholderPage routeKey="settings" />} />
        <Route path="/knowledge" element={<PlaceholderPage routeKey="knowledge" />} />
        <Route path="/tasks" element={<PlaceholderPage routeKey="tasks" />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
