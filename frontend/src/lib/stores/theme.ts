import { writable } from 'svelte/store';

export type ThemeName = 'dark' | 'light';

const STORAGE_KEY = 'quip_theme';

function normalizeTheme(value: string | null): ThemeName | null {
  if (value === 'dark' || value === 'light') return value;
  return null;
}

function getInitialTheme(): ThemeName {
  if (typeof window === 'undefined') return 'dark';
  let stored: string | null = null;
  try { stored = localStorage.getItem(STORAGE_KEY); } catch { /* Storage may be disabled. */ }
  return normalizeTheme(stored) ?? 'dark';
}

function applyThemeToDom(t: ThemeName): void {
  if (typeof window === 'undefined') return;
  document.documentElement.style.background = '';
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', t === 'light' ? '#ececee' : '#060606');
  document.querySelector('meta[name="color-scheme"]')?.setAttribute('content', t);
  document.documentElement.dataset.theme = `quip-${t}`;
  if (t === 'light') {
    document.documentElement.classList.remove('dark');
  } else {
    document.documentElement.classList.add('dark');
  }
}

export const theme = writable<ThemeName>(getInitialTheme());

if (typeof window !== 'undefined') {
  window.addEventListener('storage', (event) => {
    if (event.key !== STORAGE_KEY) return;
    const synced = normalizeTheme(event.newValue);
    if (!synced) return;
    theme.set(synced);
    applyThemeToDom(synced);
  });
}

export function setTheme(t: ThemeName): void {
  theme.set(t);
  if (typeof window === 'undefined') return;
  try { localStorage.setItem(STORAGE_KEY, t); } catch { /* Theme still works for this session. */ }
  applyThemeToDom(t);
}
