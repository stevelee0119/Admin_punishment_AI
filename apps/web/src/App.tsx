import { useEffect, useState } from 'react';
import { Navigate, Route, Routes, useLocation, useNavigate } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { setDamagedHandler, setLockedHandler } from './lib/api';
import { useAuthStatus } from './lib/auth';
import { AppShell } from './components/AppShell';
import { RecoverPage } from './pages/RecoverPage';
import { SetupPage } from './pages/SetupPage';
import { UnlockPage } from './pages/UnlockPage';
import { WelcomePage } from './pages/WelcomePage';
import { HomePage } from './pages/HomePage';
import { CasesPage } from './pages/CasesPage';
import { CaseWorkspace } from './pages/CaseWorkspace';
import { RemindersPage } from './pages/RemindersPage';
import { KnowledgePage } from './pages/KnowledgePage';
import { SettingsPage } from './pages/SettingsPage';
import { HelpPage } from './pages/HelpPage';
import { Skeleton } from './components/ui';

// 환영 화면은 프로그램을 켤 때 한 번만 보인다(자동 잠금 뒤에는 바로 로그인 화면).
let welcomedOnce = false;

export function App() {
  const auth = useAuthStatus();
  const [welcomed, setWelcomed] = useState(welcomedOnce);
  const nav = useNavigate();
  const loc = useLocation();
  const qc = useQueryClient();

  useEffect(() => {
    // 서버가 잠금을 알리면 화면 데이터를 비우고 /unlock으로 이동(PRD §12.1).
    setLockedHandler(() => {
      qc.clear();
      nav('/unlock', { replace: true });
    });
    setDamagedHandler(() => { qc.invalidateQueries({ queryKey: ['auth'] }); });  // 상태를 다시 읽으면 아래에서 복구 화면으로 간다
  }, [nav, qc]);

  if (auth.isLoading) return <div className="cc" style={{ height: '100vh' }}><div style={{ width: 320 }}><Skeleton /></div></div>;
  if (auth.isError)
    return (
      <div className="cc" style={{ height: '100vh' }}>
        <div className="card" role="alert" style={{ width: 420 }}>
          <b>로컬 서비스를 시작하지 못했습니다.</b>
          <p className="nt">프로그램을 다시 실행해 주세요. 입력한 자료는 암호화 저장소에 그대로 있습니다.</p>
          <button className="btn" onClick={() => auth.refetch()}>다시 시도</button>
        </div>
      </div>
    );
  const s = auth.data!;
  // 저장소가 깨졌으면 로그인·최초 설정 대신 복구 화면(2027-01-02). 일부만 깨졌으면 쓰던 화면에서 알리고 고르게 한다.
  const broken = !s.unlocked && s.vault?.state === 'damaged' && s.vault.code !== 'pages_damaged';
  if (broken && loc.pathname !== '/recover') return <Navigate to="/recover" replace />;
  if (!s.unlocked && !broken && !welcomed) return <WelcomePage firstRun={!s.setup_done} onEnter={() => { welcomedOnce = true; setWelcomed(true); }} />;
  const publicPaths = ['/setup', '/unlock', '/recover'];
  if (!s.setup_done && !['/setup', '/recover'].includes(loc.pathname)) return <Navigate to="/setup" replace />;
  if (s.setup_done && !s.unlocked && !publicPaths.includes(loc.pathname)) return <Navigate to="/unlock" replace />;

  return (
    <Routes>
      <Route path="/setup" element={<SetupPage />} />
      <Route path="/unlock" element={<UnlockPage />} />
      <Route path="/recover" element={<RecoverPage />} />
      <Route element={<AppShell auth={s} />}>
        <Route path="/home" element={<HomePage />} />
        <Route path="/cases" element={<CasesPage />} />
        <Route path="/cases/:caseId/steps/:step" element={<CaseWorkspace />} />
        <Route path="/reminders" element={<RemindersPage />} />
        <Route path="/knowledge" element={<KnowledgePage />} />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="/help" element={<HelpPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/home" replace />} />
    </Routes>
  );
}
