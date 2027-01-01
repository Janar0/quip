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
});
