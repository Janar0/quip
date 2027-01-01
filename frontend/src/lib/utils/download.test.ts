import { describe, expect, it } from 'vitest';
import { sanitizeFilename } from './download';

describe('sanitizeFilename()', () => {
  it('preserves Unicode letters and digits while replacing whitespace with underscores', () => {
    expect(sanitizeFilename('Сводка продаж Q4')).toBe('Сводка_продаж_Q4');
  });

  it('falls back to artifact when title has only whitespace and punctuation', () => {
    expect(sanitizeFilename('   !!!   ')).toBe('artifact');
  });

  it('preserves dashes, underscores, and dots in ASCII filenames', () => {
    expect(sanitizeFilename('my-chart_v2.final')).toBe('my-chart_v2.final');
  });

  it('guards null/undefined and falls back for empty or dot-only stems', () => {
    expect(sanitizeFilename(null)).toBe('artifact');
    expect(sanitizeFilename(undefined)).toBe('artifact');
    expect(sanitizeFilename('')).toBe('artifact');
    expect(sanitizeFilename('.')).toBe('artifact');
    expect(sanitizeFilename('..')).toBe('artifact');
    expect(sanitizeFilename('...')).toBe('artifact');
    expect(sanitizeFilename(null, 'custom')).toBe('custom');
  });

  it('strips leading and trailing dots and underscores', () => {
    expect(sanitizeFilename('..secret..')).toBe('secret');
    expect(sanitizeFilename('._.report._.')).toBe('report');
  });
});
