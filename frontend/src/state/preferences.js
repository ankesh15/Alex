import { useEffect, useState } from 'react';

export const appearances = ['system', 'light', 'dark'];
const themeKey = 'alex.appearance';

function stored(key) {
  try { return localStorage.getItem(key); }
  catch { return null; }
}

function persist(key, value) {
  try {
    if (value === null) localStorage.removeItem(key);
    else localStorage.setItem(key, value);
    return true;
  } catch { return false; }
}

export function useAppearance() {
  const [appearance, setAppearance] = useState(() => {
    const value = stored(themeKey);
    return appearances.includes(value) ? value : 'system';
  });
  useEffect(() => {
    const media = window.matchMedia('(prefers-color-scheme: dark)');
    const apply = () => {
      document.documentElement.dataset.theme = appearance === 'system'
        ? media.matches ? 'dark' : 'light'
        : appearance;
    };
    apply();
    persist(themeKey, appearance);
    media.addEventListener('change', apply);
    return () => media.removeEventListener('change', apply);
  }, [appearance]);
  return [appearance, setAppearance];
}

const feedbackKey = (account, workspace) => `alex.feedback.${account}.${workspace || 'personal'}`;

export function readFeedback(account, workspace) {
  try { return new Map(JSON.parse(stored(feedbackKey(account, workspace)) || '[]')); }
  catch { return new Map(); }
}

export function saveFeedback(account, workspace, values) {
  const recent = [...values].slice(-200);
  return persist(feedbackKey(account, workspace), JSON.stringify(recent));
}
