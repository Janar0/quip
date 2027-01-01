import { describe, expect, it } from 'vitest';
import { evaluate } from './matheval';

describe('matheval evaluate()', () => {
  it('resolves uppercase plot parameters case-sensitively', () => {
    expect(evaluate('A * sin(K * x) + T', { A: 2, K: 3, T: 1, x: 0 })).toBe(1);
  });

  it('prefers user variables over constants while keeping constants and case-insensitive functions', () => {
    expect(evaluate('2A + E', { A: 5, E: 10 })).toBe(20);
    expect(evaluate('e')).toBe(Math.E);
    expect(evaluate('SIN(0)')).toBe(0);
  });
});
