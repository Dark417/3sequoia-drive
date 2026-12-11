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

export function formatCount(n: number): string {
  return `${n} ${n === 1 ? 'vehicle' : 'vehicles'}`;
}

export function formatMoney(cents: number): string {
  return `$${(cents / 100).toFixed(2)}`;
}

const INSTANT = new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit' });

/** An instant in the browser time zone, e.g. `Jun 10, 2042, 9:00 AM`. */
export function formatInstant(iso: string): string {
  return INSTANT.format(new Date(iso)).replace(/\u202f/g, ' '); // newer ICU puts a narrow no-break space before AM/PM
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
