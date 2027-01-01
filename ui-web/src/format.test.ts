import { describe, expect, it } from 'vitest';
import { cancelErrorText, canCancel, dateErrorText, formatAddress, formatSpecs, isInstant, formatClass, formatCount, formatDays, formatLocation, formatInstant, formatMoney, formatRange, formatRate, localToUtcIso, rentalDays, validateDates, formatStatus, utcIsoToLocal, adminErrorText, dollarsToCents, formatTripVehicle, formatRating, formatGuestRating, canReview, monthSums, reviewTextFits, reviewWaits } from './format';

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
  it('formats instants in the browser time zone, same on every second value', () => {
    const iso = new Date(2042, 5, 10, 9, 0).toISOString();
    expect(formatInstant(iso)).toBe('Jun 10, 2042, 9:00 AM');
    expect(formatInstant('2040-03-06T00:14:22Z')).not.toMatch(/Z|UTC/);
    expect(formatInstant(iso)).toBe(formatInstant(new Date(2042, 5, 10, 9, 0, 30).toISOString()));
  });
  it('formats ranges', () => {
    const a = new Date(2042, 5, 10, 9, 0).toISOString();
    const b = new Date(2042, 5, 13, 9, 0).toISOString();
    expect(formatRange(a, b)).toBe('Jun 10, 2042, 9:00 AM to Jun 13, 2042, 9:00 AM');
  });
  it('validates dates in the backend order', () => {
    const now = new Date('2035-01-01T00:00:00Z');
    const at = (s: string) => new Date(s);
    expect(validateDates(at('2035-01-02T10:00:00Z'), at('2035-01-05T10:00:00Z'), now)).toBeNull();
    expect(validateDates(at('2035-01-05T10:00:00Z'), at('2035-01-05T10:00:00Z'), now)).toBe('Return must be after pickup.');
    expect(validateDates(at('2020-01-05T10:00:00Z'), at('2020-01-04T10:00:00Z'), now)).toBe('Return must be after pickup.');
    expect(validateDates(at('2034-12-31T10:00:00Z'), at('2035-01-02T10:00:00Z'), now)).toBe('Pickup must be in the future.');
    expect(validateDates(at('2035-01-02T10:00:00Z'), at('2035-02-01T10:00:00Z'), now)).toBeNull(); // exactly 30 days
    expect(validateDates(at('2035-01-02T10:00:00Z'), at('2035-02-01T10:00:01Z'), now)).toBe('Rentals can be at most 30 days.');
  });
  it('converts local input to UTC ISO', () => {
    const d = new Date(2035, 0, 1, 10, 0);
    expect(localToUtcIso('2035-01-01T10:00')).toBe(d.toISOString().replace('.000Z', 'Z'));
    expect(localToUtcIso('')).toBeNull();
    expect(localToUtcIso('nonsense')).toBeNull();
  });
  it('returns an empty string for an instant it cannot read', () => {
    expect(formatInstant('garbage')).toBe('');
    expect(formatRange('garbage', 'nope')).toBe(' to ');
  });
  it('formats specs and address', () => {
    expect(formatSpecs({ vehicleClass: 'SUV', seats: 8, transmission: 'AUTOMATIC' })).toBe('SUV · 8 seats · Automatic');
    expect(formatSpecs({ vehicleClass: 'ECONOMY', seats: 4, transmission: 'MANUAL' })).toBe('Economy · 4 seats · Manual');
    expect(formatAddress({ city: 'Dallas', state: 'TX' })).toBe('Dallas, TX');
  });
  it('accepts only instants with a time zone', () => {
    expect(isInstant('2042-06-10T14:00:00Z')).toBe(true);
    expect(isInstant('2042-06-10T09:00:00-05:00')).toBe(true);
    expect(isInstant('2042-06-10T09:00:00')).toBe(false);
    expect(isInstant('garbage')).toBe(false);
    expect(isInstant(null)).toBe(false);
  });
  it('refuses instants the backend refuses by shape', () => {
    expect(isInstant('2042-06-10T14:00:00.123456789Z')).toBe(true);
    expect(isInstant('2042-06-10T14:00:00.1234567890Z')).toBe(false);
    expect(isInstant('0000-06-10T14:00:00Z')).toBe(false);
    expect(isInstant('2071-02-30T10:00:00Z')).toBe(Number.isFinite(Date.parse('2071-02-30T10:00:00Z')));
  });
  it('turns date error codes into fixed texts', () => {
    const a = '2042-06-10T10:00:00Z';
    const b = '2042-06-11T10:00:00Z';
    expect(dateErrorText('PICKUP_IN_PAST', a, b)).toBe('Pickup must be in the future.');
    expect(dateErrorText('RENTAL_TOO_LONG', a, b)).toBe('Rentals can be at most 30 days.');
    expect(dateErrorText('INVALID_DATES', b, a)).toBe('Return must be after pickup.');
    expect(dateErrorText('INVALID_DATES', a, b)).toBe('These dates are not valid. Go back and choose them again.');
    expect(dateErrorText('VEHICLE_UNAVAILABLE', a, b)).toBeNull();
    expect(dateErrorText(undefined, a, b)).toBeNull();
  });
  it('explains a cancel that came too late', () => {
    expect(cancelErrorText('CANNOT_CANCEL')).toBe('This trip has already started and can no longer be cancelled.');
    expect(cancelErrorText(undefined)).toBe('Could not cancel this trip.');
    expect(cancelErrorText('OTHER')).toBe('Could not cancel this trip.');
  });
  it('allows cancel only before pickup', () => {
    const now = new Date('2035-01-01T10:00:00Z');
    expect(canCancel('2035-01-01T10:00:01Z', now)).toBe(true);
    expect(canCancel('2035-01-01T10:00:00Z', now)).toBe(false);
    expect(canCancel('2034-12-31T10:00:00Z', now)).toBe(false);
  });
});

describe('formatStatus', () => {
  it('names every reservation status', () => {
    expect(['CONFIRMED', 'ACTIVE', 'COMPLETED', 'CANCELLED', 'NO_SHOW'].map(formatStatus)).toEqual(['Confirmed', 'Active', 'Completed', 'Cancelled', 'No-show']);
  });
});

it('utcIsoToLocal undoes localToUtcIso in any time zone', () => {
  for (const local of ['2040-03-04T10:00', '2040-07-31T23:59', '2041-01-01T00:00']) {
    expect(utcIsoToLocal(localToUtcIso(local)!)).toBe(local);
  }
});

it('dollarsToCents takes plain amounts only', () => {
  expect(['62.50', '62.5', '70', ' 1.07 ', '0.29', '10000'].map(dollarsToCents)).toEqual([6250, 6250, 7000, 107, 29, 1000000]);
  expect(['', 'abc', '-5', '1.234', '1e3', '$5', '1,000', '.5'].map(dollarsToCents)).toEqual(Array(8).fill(null));
});

it('adminErrorText names the reservations in the way', () => {
  expect(adminErrorText('MAINTENANCE_CONFLICT', ['SQ-A', 'SQ-B'])).toContain('SQ-A, SQ-B');
  expect(adminErrorText('MAINTENANCE_CONFLICT', [])).toContain('already out of service');
  expect(adminErrorText(undefined)).toBe('Something went wrong. Please try again.');
});

it('formatTripVehicle hides the vehicle of a class booking until it is handed over', () => {
  const vehicle = { year: 2025, make: 'Toyota', model: 'Camry' };
  for (const status of ['CONFIRMED', 'CANCELLED', 'NO_SHOW']) expect(formatTripVehicle({ status, bookedClass: 'MIDSIZE', vehicle })).toBe('Midsize or similar');
  for (const status of ['ACTIVE', 'COMPLETED']) expect(formatTripVehicle({ status, bookedClass: 'MIDSIZE', vehicle })).toBe('2025 Toyota Camry');
  expect(formatTripVehicle({ status: 'CONFIRMED', bookedClass: null, vehicle })).toBe('2025 Toyota Camry');
});

describe('P10 reviews', () => {
  it('P10: ratings are New until there is a public review', () => {
    expect(formatRating(null, 0)).toBe('New');
    expect(formatRating(undefined, null)).toBe('New');
    expect(formatRating(4, 1)).toBe('4.0 (1)');
    expect(formatRating(4.3, 12)).toBe('4.3 (12)');
    expect(formatGuestRating(null)).toBe('New');
    expect(formatGuestRating(3)).toBe('3.0');
  });
  it('P10: a review can be written for 14 days after the return, once', () => {
    const back = '2030-01-01T12:00:00Z';
    expect(canReview('COMPLETED', back, false, new Date('2030-01-15T11:59:59Z'))).toBe(true);
    expect(canReview('COMPLETED', back, false, new Date('2030-01-15T12:00:00Z'))).toBe(false);
    expect(canReview('COMPLETED', back, true, new Date('2030-01-02T00:00:00Z'))).toBe(false);
    expect(canReview('ACTIVE', null, false, new Date('2030-01-02T00:00:00Z'))).toBe(false);
  });
  it('merged PR #16 finding 2: a review that is not shown waits only inside the 14 days, while the other side has not written', () => {
    const back = '2030-01-01T12:00:00Z';
    expect(reviewWaits(back, false, new Date('2030-01-15T11:59:59Z'))).toBe(true);
    expect(reviewWaits(back, false, new Date('2030-01-15T12:00:00Z'))).toBe(false); // hidden: after 14 days it would be public
    expect(reviewWaits(back, true, new Date('2030-01-02T00:00:00Z'))).toBe(false); // hidden: both wrote and it is still not shown
    expect(reviewWaits(null, false, new Date('2030-01-02T00:00:00Z'))).toBe(false);
  });
  it('PR #16 finding 1: a review text has at most 1000 code points, spaces at both ends not counted', () => {
    expect(reviewTextFits('')).toBe(true);
    expect(reviewTextFits('a'.repeat(1000))).toBe(true);
    expect(reviewTextFits('a'.repeat(1001))).toBe(false);
    expect(reviewTextFits('😀'.repeat(1000))).toBe(true); // 2000 UTF-16 code units
    expect(reviewTextFits('😀'.repeat(1001))).toBe(false);
    expect(reviewTextFits('  ' + 'a'.repeat(1000) + '   ')).toBe(true);
    expect(reviewTextFits('\n' + 'a'.repeat(1000))).toBe(false); // only spaces (U+0020) are dropped
  });
  it('P10: earnings are summed per month, newest month first', () => {
    const rows = [{ at: '2026-12-30T10:00:00Z', cents: 6405 }, { at: '2026-12-02T10:00:00Z', cents: 100 }, { at: '2026-11-15T10:00:00Z', cents: 7 }];
    expect(monthSums(rows)).toEqual([{ month: 'December 2026', cents: 6505 }, { month: 'November 2026', cents: 7 }]);
    expect(monthSums([])).toEqual([]);
  });
});
