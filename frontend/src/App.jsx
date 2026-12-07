import { useEffect } from 'react';
import { BrowserRouter, Navigate, Route, Routes, useNavigate } from 'react-router-dom';
import { getToken } from './lib/api.js';
import { ToastProvider } from './components/Toast.jsx';
import ErrorBoundary from './components/ErrorBoundary.jsx';
import Shell from './components/Shell.jsx';
import Login from './pages/Login.jsx';
import Wizard from './pages/Wizard.jsx';
import Feed from './pages/Feed.jsx';
import JobDetail from './pages/JobDetail.jsx';
import Applications from './pages/Applications.jsx';
import Queue from './pages/Queue.jsx';
import Live from './pages/Live.jsx';
import Me from './pages/Me.jsx';
import Applicant from './pages/Applicant.jsx';
import ProfilePrompt from './pages/ProfilePrompt.jsx';
import Providers from './pages/Providers.jsx';
import Sources from './pages/Sources.jsx';
import Settings from './pages/Settings.jsx';
import Companies from './pages/Companies.jsx';
import More from './pages/More.jsx';
import McpConnect from './pages/McpConnect.jsx';

function Guard({ children }) {
  const nav = useNavigate();
  useEffect(() => {
    const h = () => nav('/giris', { replace: true });
    window.addEventListener('tph:unauthorized', h);
    return () => window.removeEventListener('tph:unauthorized', h);
  }, [nav]);
  return getToken() ? children : <Navigate to="/giris" replace />;
}

export default function App() {
  return (
    <ToastProvider>
      <BrowserRouter>
        <ErrorBoundary>
        <Routes>
          <Route path="/giris" element={<Login />} />
          <Route path="/kurulum" element={<Guard><Wizard /></Guard>} />
          <Route path="/canli/:id" element={<Guard><Live /></Guard>} />
          <Route element={<Guard><Shell /></Guard>}>
            <Route index element={<Feed />} />
            <Route path="ilan/:id" element={<JobDetail />} />
            <Route path="basvurularim" element={<Applications />} />
            <Route path="onay" element={<Queue />} />
            <Route path="ben" element={<Me />} />
            <Route path="basvuran" element={<Applicant />} />
            <Route path="menu" element={<More />} />
            <Route path="profil" element={<ProfilePrompt />} />
            <Route path="saglayicilar" element={<Providers />} />
            <Route path="kaynaklar" element={<Sources />} />
            <Route path="ayarlar" element={<Settings />} />
            <Route path="firmalar" element={<Companies />} />
            <Route path="claude" element={<McpConnect />} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
        </ErrorBoundary>
      </BrowserRouter>
    </ToastProvider>
  );
}
