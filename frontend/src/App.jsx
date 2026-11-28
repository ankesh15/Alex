import React, { lazy, useEffect } from 'react';
import { AuthProvider, useAuth } from './auth/AuthProvider';
import Deferred from './components/Deferred';
import { Button, Loading } from './components/ui';
import { Landing, NotFound } from './pages/Entrance';
import { useAppearance } from './state/preferences';
import { useAppRoute, workspaceRoutes } from './state/routes';

const AuthScreen = lazy(() => import('./auth/AuthScreen'));
const WorkspaceHub = lazy(() => import('./pages/WorkspaceHub'));

export default function App() {
  return <AuthProvider><AppRoutes /></AuthProvider>;
}

function AppRoutes() {
  const { user, loading, error, restore } = useAuth();
  const [path, navigate] = useAppRoute();
  const [appearance, setAppearance] = useAppearance();
  const tab = Object.keys(workspaceRoutes).find(key => workspaceRoutes[key] === path);
  const authMode = path === '/register' ? 'signup' : 'login';
  const authPage = path === '/login' || path === '/register';
  useEffect(() => {
    if (user && authPage) navigate('/app', true);
  }, [user, authPage, navigate]);

  if (path === '/') return <Landing navigate={navigate} signedIn={!!user} />;
  if (!tab && !authPage) return <NotFound navigate={navigate} signedIn={!!user} />;
  if (loading || (authPage && user)) return <main className="route-state"><Loading>Checking your session…</Loading></main>;
  if (error) return <main className="route-state"><p role="alert">{error}</p><Button onClick={restore}>Try again</Button></main>;
  if (!user) return <Deferred key="auth" label="Loading your account…">
    <AuthScreen key={authMode} mode={authMode} navigate={navigate} />
  </Deferred>;
  return <Deferred key={user.id} label="Loading your workspace…">
    <WorkspaceHub tab={tab} navigate={navigate} appearance={appearance} setAppearance={setAppearance} />
  </Deferred>;
}
