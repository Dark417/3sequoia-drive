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
