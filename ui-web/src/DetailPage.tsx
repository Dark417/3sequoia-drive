import { useEffect, useState } from 'react';
import { formatAddress, dateErrorText, formatClass, formatDays, formatLocation, formatMoney, formatRange, formatRate, formatSpecs, formatStatus, isInstant } from './format';
import { getToken, loginHash, useSession } from './auth';
import { ApiError, failureText, gql } from './graphql';

interface Vehicle {
  id: string;
  make: string;
  model: string;
  year: number;
  vehicleClass: string;
  seats: number;
  transmission: string;
  dailyRateCents: number;
  location: { id: string; code: string; name: string; city: string; state: string };
}
interface Quote {
  days: number;
  subtotalCents: number;
  taxCents: number;
  totalCents: number;
}
interface Reservation {
  confirmationCode: string;
  status: string;
  totalCents: number;
}

const VEHICLE = `id make model year vehicleClass seats transmission dailyRateCents location { id code name city state }`;
const DETAIL_QUERY = `query Detail($id: ID!) { vehicle(id: $id) { ${VEHICLE} } }`;
const DETAIL_QUOTE_QUERY = `query DetailQuote($id: ID!, $p: DateTime!, $r: DateTime!) {
  vehicle(id: $id) { ${VEHICLE} }
  quote(vehicleId: $id, pickupAt: $p, returnAt: $r) { days subtotalCents taxCents totalCents }
}`;
const RESERVE = `mutation Reserve($id: ID!, $p: DateTime!, $r: DateTime!) {
  createReservation(vehicleId: $id, pickupAt: $p, returnAt: $r) { confirmationCode status totalCents }
}`;

const CODE_TEXT: Record<string, string> = {
  VEHICLE_NOT_FOUND: 'Vehicle not found.',
};

export default function DetailPage({ id, pickupAt, returnAt }: { id: string; pickupAt: string | null; returnAt: string | null }) {
  const { token, email } = useSession();
  const identityUnknown = !!token && !email; // a token whose owner the server has not confirmed yet
  const hasDates = !!pickupAt && !!returnAt;
  const badDates = (!!pickupAt || !!returnAt) && !(isInstant(pickupAt) && isInstant(returnAt));
  const range = !badDates && pickupAt && returnAt ? formatRange(pickupAt, returnAt) : null;
  const [vehicle, setVehicle] = useState<Vehicle | null | undefined>(undefined); // undefined = loading
  const [quote, setQuote] = useState<Quote | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [reserving, setReserving] = useState(false);
  const [reserveError, setReserveError] = useState<string | null>(null);
  const [licenseExpired, setLicenseExpired] = useState(false);
  const [done, setDone] = useState<Reservation | null>(null);

  useEffect(() => {
    if (badDates) return;
    let current = true;
    const request = hasDates
      ? gql<{ vehicle: Vehicle | null; quote: Quote }>(DETAIL_QUOTE_QUERY, { id, p: pickupAt, r: returnAt })
      : gql<{ vehicle: Vehicle | null; quote?: Quote }>(DETAIL_QUERY, { id });
    request
      .then((d) => {
        if (!current) return;
        setVehicle(d.vehicle);
        setQuote(d.quote ?? null);
      })
      .catch((e: ApiError) => {
        if (!current) return;
        setVehicle(null);
        setProblem(
          failureText(e, '') ||
            (e.code && CODE_TEXT[e.code]) ||
            (hasDates && dateErrorText(e.code, pickupAt!, returnAt!)) ||
            'Could not load this vehicle. Please try again.',
        );
      });
    return () => {
      current = false;
    };
  }, [id, hasDates, badDates, pickupAt, returnAt]);

  async function reserve() {
    if (!getToken()) {
      window.location.replace(loginHash(window.location.hash)); // sign in first; signing in does not book. Replace, so one Back after signing in leaves the vehicle
      return;
    }
    setReserving(true);
    setReserveError(null);
    setLicenseExpired(false);
    try {
      const d = await gql<{ createReservation: Reservation }>(RESERVE, { id, p: pickupAt, r: returnAt });
      setDone(d.createReservation);
    } catch (e) {
      const code = (e as ApiError).code;
      setLicenseExpired(code === 'LICENSE_EXPIRED');
      setReserveError(
        failureText(e, '') ||
          (code === 'VEHICLE_UNAVAILABLE'
            ? 'This vehicle was just booked for these dates.'
            : code === 'LICENSE_EXPIRED'
            ? 'Your driving license expires before the pickup date.'
            : dateErrorText(code, pickupAt!, returnAt!) ?? 'Could not complete the reservation. Please try again.'),
      );
    } finally {
      setReserving(false);
    }
  }

  const back = <a href="#/" className="back">Back to all vehicles</a>;
  if (badDates)
    return (
      <>
        {back}
        <p className="notice error" data-testid="detail-error" role="alert">These dates are not valid. Go back and choose them again.</p>
      </>
    );
  if (vehicle === undefined) return <p className="notice">Loading vehicle…</p>;
  if (vehicle === null)
    return (
      <>
        {back}
        <p className="notice error" data-testid="detail-error" role="alert">{problem ?? 'Vehicle not found.'}</p>
      </>
    );

  return (
    <>
      {back}
      <section className="detail">
        <span className="badge">{formatClass(vehicle.vehicleClass)}</span>
        <h2 data-testid="detail-name">{`${vehicle.year} ${vehicle.make} ${vehicle.model}`}</h2>
        <p className="meta" data-testid="detail-specs">{formatSpecs(vehicle)}</p>
        <p className="meta" data-testid="detail-location">{formatLocation(vehicle.location)}</p>
        <p className="meta" data-testid="detail-address">{formatAddress(vehicle.location)}</p>
        <p className="rate">{formatRate(vehicle.dailyRateCents)}</p>
        {range && !done && <p className="meta" data-testid="detail-dates">{range}</p>}

        {done ? (
          <div className="confirmation">
            <h3>Reservation confirmed</h3>
            <p>
              Confirmation code: <strong data-testid="confirmation-code">{done.confirmationCode}</strong>
            </p>
            {range && <p data-testid="confirmation-dates">{range}</p>}
            <p>
              Status: <span data-testid="confirmation-status">{formatStatus(done.status)}</span>
            </p>
            <p>
              Total: <strong data-testid="confirmation-total">{formatMoney(done.totalCents)}</strong>
            </p>
            <a href="#/trips">See my trips</a>
          </div>
        ) : !hasDates ? (
          <p className="notice" data-testid="quote-hint">Choose pickup and return times to see the price.</p>
        ) : quote ? (
          <div className="quote">
            <dl>
              <dt>Rental length</dt>
              <dd data-testid="quote-days">{formatDays(quote.days)}</dd>
              <dt>Subtotal</dt>
              <dd data-testid="quote-subtotal">{formatMoney(quote.subtotalCents)}</dd>
              <dt>Tax</dt>
              <dd data-testid="quote-tax">{formatMoney(quote.taxCents)}</dd>
              <dt>Total</dt>
              <dd data-testid="quote-total">{formatMoney(quote.totalCents)}</dd>
            </dl>
            {reserveError && (
              <p className="notice error" data-testid="reserve-error" role="alert">
                {reserveError}
                {licenseExpired && (
                  <> <a href="#/account" data-testid="reserve-license-link">Update your license</a></>
                )}
              </p>
            )}
            <button type="button" className="primary" data-testid="reserve-button" disabled={reserving || identityUnknown} onClick={reserve}>
              Reserve
            </button>
          </div>
        ) : null}
      </section>
    </>
  );
}
