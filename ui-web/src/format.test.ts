import { describe, expect, it } from 'vitest';
import { formatClass, formatCount, formatLocation, formatRate } from './format';

describe('format', () => {
  it('formats rates', () => {
    expect(formatRate(5200)).toBe('$52/day');
    expect(formatRate(3450)).toBe('$34.50/day');
    expect(formatRate(3405)).toBe('$34.05/day');
  });
  it('formats classes', () => {
    expect(formatClass('SUV')).toBe('SUV');
    expect(formatClass('FULLSIZE')).toBe('Fullsize');
  });
  it('formats locations', () => {
    expect(formatLocation({ name: 'DFW Airport', code: 'DFW' })).toBe('DFW Airport (DFW)');
  });
  it('formats counts', () => {
    expect(formatCount(20)).toBe('20 vehicles');
    expect(formatCount(1)).toBe('1 vehicle');
    expect(formatCount(0)).toBe('0 vehicles');
  });
});
