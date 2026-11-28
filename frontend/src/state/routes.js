import { useCallback, useEffect, useState } from 'react';

export const workspaceRoutes = {
  chat: '/app',
  documents: '/app/documents',
  research: '/app/research',
  workspaces: '/app/workspaces',
  settings: '/app/settings',
};

const readPath = () => window.location.pathname.replace(/\/+$/, '') || '/';

export function useAppRoute() {
  const [path, setPath] = useState(readPath);
  useEffect(() => {
    const onPop = () => setPath(readPath());
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
  }, []);
  const navigate = useCallback((to, replace = false) => {
    if (readPath() === to) return;
    if (replace) window.history.replaceState(null, '', to);
    else window.history.pushState(null, '', to);
    setPath(to);
  }, []);
  return [path, navigate];
}

export function follow(navigate, to) {
  return event => {
    if (event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.defaultPrevented) return;
    event.preventDefault();
    navigate(to);
  };
}
