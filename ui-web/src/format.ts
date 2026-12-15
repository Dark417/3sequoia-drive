export const CLASSES = ['ECONOMY', 'COMPACT', 'MIDSIZE', 'FULLSIZE', 'SUV', 'LUXURY', 'MINIVAN', 'TRUCK'] as const;

export function formatRate(cents: number): string {
  const dollars = cents / 100;
  return `$${cents % 100 === 0 ? dollars : dollars.toFixed(2)}/day`;
}

export function formatClass(vehicleClass: string): string {
  return vehicleClass === 'SUV' ? 'SUV' : vehicleClass.charAt(0) + vehicleClass.slice(1).toLowerCase();
}

export function formatLocation(location: { name: string; code: string }): string {
  return `${location.name} (${location.code})`;
}

export function formatTransmission(transmission: string): string {
  return transmission.charAt(0) + transmission.slice(1).toLowerCase();
}

/** `SUV · 8 seats · Automatic` */
export function formatSpecs(v: { vehicleClass: string; seats: number; transmission: string }): string {
  return `${formatClass(v.vehicleClass)} · ${v.seats} seats · ${formatTransmission(v.transmission)}`;
}

export function formatAddress(location: { city: string; state: string }): string {
  return `${location.city}, ${location.state}`;
}

export function formatCount(n: number): string {
  return `${n} ${n === 1 ? 'vehicle' : 'vehicles'}`;
}

export function formatMoney(cents: number): string {
  return `$${(cents / 100).toFixed(2)}`;
}

const INSTANT = new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit' });

/** An instant in the browser time zone, e.g. `Jun 10, 2042, 9:00 AM`. */
export function formatInstant(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  return INSTANT.format(d).replace(/\u202f/g, ' '); // newer ICU puts a narrow no-break space before AM/PM
}

export function formatRange(pickupIso: string, returnIso: string): string {
  return `${formatInstant(pickupIso)} to ${formatInstant(returnIso)}`;
}

const MAX_RENTAL_MS = 30 * 86_400_000;

/** The first broken rule, in the backend's order (Design Doc 4.5); null when the times are fine. */
export function validateDates(pickupAt: Date, returnAt: Date, now: Date): string | null {
  if (returnAt.getTime() <= pickupAt.getTime()) return 'Return must be after pickup.';
  if (pickupAt.getTime() < now.getTime()) return 'Pickup must be in the future.';
  if (returnAt.getTime() - pickupAt.getTime() > MAX_RENTAL_MS) return 'Rentals can be at most 30 days.';
  return null;
}

export function formatDays(n: number): string {
  return `${n} ${n === 1 ? 'day' : 'days'}`;
}

/** Rental days as the backend counts them: ceil(duration / 24h), at least 1. */
export function rentalDays(pickupIso: string, returnIso: string): number {
  const ms = Date.parse(returnIso) - Date.parse(pickupIso);
  return Math.max(1, Math.ceil(ms / 86_400_000));
}

/** `datetime-local` value (browser time zone) to UTC ISO-8601 to the second with Z; null when empty or invalid. */
export function localToUtcIso(local: string): string | null {
  if (!local) return null;
  const t = new Date(local).getTime();
  if (Number.isNaN(t)) return null;
  return new Date(t).toISOString().replace(/\.\d{3}Z$/, 'Z');
}

/** The other way: an ISO-8601 instant to a `datetime-local` value in the browser time zone, to the minute. */
export function utcIsoToLocal(iso: string): string {
  const d = new Date(iso);
  const two = (n: number) => String(n).padStart(2, '0');
  return `${String(d.getFullYear()).padStart(4, '0')}-${two(d.getMonth() + 1)}-${two(d.getDate())}T${two(d.getHours())}:${two(d.getMinutes())}`;
}

const RFC3339 = /^(?!0000)\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,9})?(Z|[+-]\d{2}:\d{2})$/;

/** True when the text is an ISO-8601 instant with a time zone that the browser can read. */
export function isInstant(text: string | null): boolean {
  return !!text && RFC3339.test(text) && !Number.isNaN(Date.parse(text));
}

const STATUS: Record<string, string> = { CONFIRMED: 'Confirmed', ACTIVE: 'Active', COMPLETED: 'Completed', CANCELLED: 'Cancelled', NO_SHOW: 'No-show' };

export function formatStatus(status: string): string {
  return STATUS[status] ?? status;
}

/** A trip can be cancelled until its pickup time. */
export function canCancel(pickupIso: string, now: Date): boolean {
  return Date.parse(pickupIso) > now.getTime();
}

/** Fixed text for a date error code from the backend; null for any other code. Same table for quote and reserve. */
export function dateErrorText(code: string | undefined, pickupIso: string, returnIso: string): string | null {
  if (code === 'PICKUP_IN_PAST') return 'Pickup must be in the future.';
  if (code === 'RENTAL_TOO_LONG') return 'Rentals can be at most 30 days.';
  if (code !== 'INVALID_DATES') return null;
  return Date.parse(returnIso) <= Date.parse(pickupIso)
    ? 'Return must be after pickup.'
    : 'These dates are not valid. Go back and choose them again.';
}

const COUNTER_TEXT: Record<string, string> = {
  INVALID_READING: 'Check the odometer: it must be a whole number, and not lower than at pickup.',
  INVALID_TRANSITION: 'This reservation has changed. Search for it again.',
  RESERVATION_NOT_FOUND: 'This reservation no longer exists.',
  FORBIDDEN: 'Your account has no access to the counter. Log in again if your role has changed.',
};

export function counterErrorText(code: string | undefined): string {
  return (code && COUNTER_TEXT[code]) || 'Something went wrong. Please try again.';
}

export function cancelErrorText(code: string | undefined): string {
  return code === 'CANNOT_CANCEL'
    ? 'This trip has already started and can no longer be cancelled.'
    : 'Could not cancel this trip.';
}
