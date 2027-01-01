import '@testing-library/svelte/vitest';
import { vi } from 'vitest';

// Mock svelte-i18n
vi.mock('svelte-i18n', () => {
  let currentLocale = 'en';
  const localeSubs = new Set<(v: string) => void>();
  return {
    t: {
      subscribe(fn: (v: (key: string) => string) => void) {
        fn((key: string) => key);
        return { unsubscribe: () => {} };
      },
    },
    locale: {
      subscribe(fn: (v: string) => void) {
        localeSubs.add(fn);
        fn(currentLocale);
        return { unsubscribe: () => { localeSubs.delete(fn); } };
      },
      set(val: string) {
        currentLocale = val;
        for (const fn of localeSubs) fn(currentLocale);
      },
    },
  };
});

// Provide localStorage mock before any module tries to access it
const _storage: Record<string, string> = {};
Object.defineProperty(globalThis, 'localStorage', { configurable: true, value: {
  getItem: vi.fn((key: string) => _storage[key] ?? null),
  setItem: vi.fn((key: string, value: string) => { _storage[key] = value; }),
  removeItem: vi.fn((key: string) => { delete _storage[key]; }),
} });
