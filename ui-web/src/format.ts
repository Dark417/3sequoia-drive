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
  return `${cents < 0 ? '-' : ''}$${(Math.abs(cents) / 100).toFixed(2)}`;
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

const STATUS: Record<string, string> = { CONFIRMED: 'Confirmed', ACTIVE: 'Active', COMPLETED: 'Completed', CANCELLED: 'Cancelled', NO_SHOW: 'No-show',
  PENDING: 'Pending', DECLINED: 'Declined', EXPIRED: 'Expired' }; // P9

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
  VEHICLE_NOT_RETURNED: 'This vehicle is still out with another customer. Take it back first, or choose another vehicle.',
  INVALID_SWAP: 'That vehicle cannot be handed over for this reservation.',
  VEHICLE_UNAVAILABLE: 'That vehicle is not free until the return. Choose another one.',
  FORBIDDEN: 'Your account has no access to the counter. Log in again if your role has changed.',
};

export function counterErrorText(code: string | undefined): string {
  return (code && COUNTER_TEXT[code]) || 'Something went wrong. Please try again.';
}

/** What a trip is called: until the pick-up, a class booking is "Midsize or similar", because Staff may still swap the vehicle. */
export function formatTripVehicle(t: { status: string; bookedClass: string | null; vehicle: { year: number; make: string; model: string } }): string {
  const handedOver = t.status === 'ACTIVE' || t.status === 'COMPLETED';
  return t.bookedClass && !handedOver ? `${formatClass(t.bookedClass)} or similar` : `${t.vehicle.year} ${t.vehicle.make} ${t.vehicle.model}`;
}

const CHANGE_TEXT: Record<string, string> = {
  VEHICLE_UNAVAILABLE: 'The vehicle is not free for these dates. Your trip stays as it was.',
  CANNOT_CHANGE: 'This trip can no longer be changed.',
  LICENSE_EXPIRED: 'Your driving license expires before the new pickup date.',
  RESERVATION_NOT_FOUND: 'This trip no longer exists.',
  PRICE_CHANGED: 'The price has changed. Look at the new total and confirm again.',
  PAYMENT_DECLINED: 'The card was declined. Your trip stays as it was.',
  PAYMENT_TIMEOUT: 'The bank did not answer. Your trip stays as it was; please try again.',
};

export function changeErrorText(code: string | undefined, pickupIso: string, returnIso: string): string {
  return (code && CHANGE_TEXT[code]) || dateErrorText(code, pickupIso, returnIso) || 'Could not change the dates. Your trip stays as it was.';
}

/** "62.5" to 6250; null when it is not a plain amount with at most two decimals. */
export function dollarsToCents(text: string): number | null {
  return /^\d{1,6}(\.\d{1,2})?$/.test(text.trim()) ? Math.round(Number(text) * 100) : null;
}

const ADMIN_TEXT: Record<string, string> = {
  INVALID_VEHICLE: 'Check the vehicle: make and model, a year from 1990, 1 to 15 seats, a rate from $1 to $10,000, and a location.',
  INVALID_LOCATION: 'Check the location: a code of 2 to 8 letters or digits, a name, a city, a two-letter state, and an airport fee of at most $1,000.',
  INVALID_RATE: 'Choose a location and enter a rate from $1 to $10,000.',
  INVALID_DATES: 'The end must be after the start.',
  LOCATION_CODE_TAKEN: 'Another location already has this code.',
  VEHICLE_HAS_BOOKINGS: 'Reservations hold this vehicle, so its class and location cannot change now.',
  VEHICLE_NOT_FOUND: 'This vehicle no longer exists.',
  LOCATION_NOT_FOUND: 'This location no longer exists.',
  FORBIDDEN: 'Your account cannot manage the fleet. Log in again if your role has changed.',
};

export function adminErrorText(code: string | undefined, confirmationCodes: string[] = []): string {
  if (code === 'MAINTENANCE_CONFLICT')
    return confirmationCodes.length
      ? `These reservations are in the way: ${confirmationCodes.join(', ')}. Change or cancel them first.`
      : 'The vehicle is already out of service during that time.';
  return (code && ADMIN_TEXT[code]) || 'Something went wrong. Please try again.';
}

export function cancelErrorText(code: string | undefined): string {
  return code === 'CANNOT_CANCEL'
    ? 'This trip has already started and can no longer be cancelled.'
    : 'Could not cancel this trip.';
}

/** P10: a vehicle's rating, `4.0 (1)`; `New` when it has no public review (docs/Tasks.md 12.1). */
export function formatRating(rating: number | null | undefined, count: number | null | undefined): string {
  return rating == null || !count ? 'New' : `${rating.toFixed(1)} (${count})`;
}

/** P10: a guest's rating for the host, `4.0`; `New` when there is none yet. */
export function formatGuestRating(rating: number | null | undefined): string {
  return rating == null ? 'New' : rating.toFixed(1);
}

const REVIEW_DAYS_MS = 14 * 86_400_000; // card D5: a review can be written for 14 days after the return

/** P10: whether the form shows: the trip is back, this side has not written, and it is not 14 days yet. */
export function canReview(status: string, returnedAt: string | null, written: boolean, now: Date): boolean {
  return status === 'COMPLETED' && !written && returnedAt !== null && now.getTime() < Date.parse(returnedAt) + REVIEW_DAYS_MS;
}

/** P10, merged PR #16 finding 2: whether a review that is not shown yet will be: the 14 days still run and the other side's is not shown
 * (one that both sides wrote, or that is older than 14 days, and is still not shown was hidden by an Admin). */
export function reviewWaits(returnedAt: string | null, otherShown: boolean, now: Date): boolean {
  return !otherShown && returnedAt !== null && now.getTime() < Date.parse(returnedAt) + REVIEW_DAYS_MS;
}

/** P10, PR #16 finding 1: the contract's limit of a review text: 1000 Unicode code points, spaces (U+0020) at both ends not counted. */
export function reviewTextFits(text: string): boolean {
  return [...text.replace(/^ +| +$/g, '')].length <= 1000;
}

const MONTH = new Intl.DateTimeFormat('en-US', { month: 'long', year: 'numeric' });

/** P10: the month of an instant in the viewer's time zone, `December 2026`. */
export function monthOf(iso: string): string {
  return MONTH.format(new Date(iso));
}

/** P10: the sum per month, in the order the months first appear (the earnings come newest first). */
export function monthSums(rows: { at: string; cents: number }[]): { month: string; cents: number }[] {
  const sums = new Map<string, number>();
  for (const r of rows) sums.set(monthOf(r.at), (sums.get(monthOf(r.at)) ?? 0) + r.cents);
  return [...sums].map(([month, cents]) => ({ month, cents }));
}
