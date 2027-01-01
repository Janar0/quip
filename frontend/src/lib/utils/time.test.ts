import { expect, it } from 'vitest';
import { formatRelativeTime, parseServerDate } from './time';

it('treats naive server timestamps as UTC', () => {
  expect(parseServerDate('2026-09-10T07:00:00').toISOString()).toBe('2026-09-10T07:00:00.000Z');
});
it('preserves explicit offsets', () => {
  expect(parseServerDate('2026-09-10T10:00:00+03:00').toISOString()).toBe('2026-09-10T07:00:00.000Z');
});
it('localizes relative time for Russian and English locales', () => {
  const now = new Date().toISOString();
  const fiveMinAgo = new Date(Date.now() - 5 * 60 * 1000).toISOString();
  const twoHoursAgo = new Date(Date.now() - 2 * 60 * 60 * 1000).toISOString();

  expect(formatRelativeTime(now, 'en')).toBe('just now');
  expect(formatRelativeTime(fiveMinAgo, 'en')).toBe('5m');
  expect(formatRelativeTime(twoHoursAgo, 'en')).toBe('2h');

  expect(formatRelativeTime(now, 'ru')).toBe('только что');
  expect(formatRelativeTime(fiveMinAgo, 'ru')).toBe('5 мин');
  expect(formatRelativeTime(twoHoursAgo, 'ru')).toBe('2 ч');
});
