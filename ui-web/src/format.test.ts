import { describe, expect, it } from 'vitest';
import { formatClass, formatCount, formatDays, formatLocation, formatMoney, formatRate, localToUtcIso, rentalDays } from './format';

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
  it('formats money with two decimals', () => {
    expect(formatMoney(34500)).toBe('$345.00');
    expect(formatMoney(2846)).toBe('$28.46');
    expect(formatMoney(5)).toBe('$0.05');
  });
  it('formats days', () => {
    expect(formatDays(1)).toBe('1 day');
    expect(formatDays(3)).toBe('3 days');
  });
  it('counts rental days like the backend', () => {
    expect(rentalDays('2035-01-01T10:00:00Z', '2035-01-04T10:00:00Z')).toBe(3);
    expect(rentalDays('2035-01-01T10:00:00Z', '2035-01-02T10:00:01Z')).toBe(2);
    expect(rentalDays('2035-01-01T10:00:00Z', '2035-01-01T10:00:01Z')).toBe(1);
  });
  it('converts local input to UTC ISO', () => {
    const d = new Date(2035, 0, 1, 10, 0);
    expect(localToUtcIso('2035-01-01T10:00')).toBe(d.toISOString().replace('.000Z', 'Z'));
    expect(localToUtcIso('')).toBeNull();
    expect(localToUtcIso('nonsense')).toBeNull();
  });
});
