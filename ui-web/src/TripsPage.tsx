import { useEffect, useState } from 'react';
import ChangeDates from './ChangeDates';
import { cancelErrorText, canCancel, formatLocation, formatMoney, formatRange, formatStatus, formatTripVehicle } from './format';
import { ApiError, failureText, gql } from './graphql';

interface Trip {
  id: string;
  confirmationCode: string;
  status: string;
  pickupAt: string;
  returnAt: string;
  totalCents: number;
  lateFeeCents: number | null;
  finalTotalCents: number | null;
  bookedClass: string | null;
  vehicle: { make: string; model: string; year: number; location: { code: string; name: string } };
}

const TRIPS = `query Trips { reservations { id confirmationCode status pickupAt returnAt totalCents lateFeeCents finalTotalCents bookedClass vehicle { make model year location { code name } } } }`;
const CANCEL = `mutation Cancel($c: String!) { cancelReservation(confirmationCode: $c) { id status } }`;

export default function TripsPage() {
  const [trips, setTrips] = useState<Trip[] | null>(null);
  const [loadError, setLoadError] = useState('');
  const [busy, setBusy] = useState<string | null>(null);
  const [now] = useState(() => new Date());
  const [changing, setChanging] = useState<string | null>(null); // the one trip whose date form is open
  const [failed, setFailed] = useState<Map<string, string>>(new Map());

  useEffect(() => {
    let current = true;
    gql<{ reservations: Trip[] }>(TRIPS)
      .then((d) => current && setTrips(d.reservations))
      .catch((e) => current && setLoadError(failureText(e, 'Could not load your trips. Please try again.')));
    return () => {
      current = false;
    };
  }, []);

  async function cancel(code: string) {
    setBusy(code);
    setFailed((f) => {
      const n = new Map(f);
      n.delete(code);
      return n;
    });
    try {
      const d = await gql<{ cancelReservation: { status: string } }>(CANCEL, { c: code });
      setTrips((ts) => ts && ts.map((t) => (t.confirmationCode === code ? { ...t, status: d.cancelReservation.status } : t)));
    } catch (e) {
      const text = failureText(e, cancelErrorText((e as ApiError).code));
      setFailed((f) => new Map(f).set(code, text));
    } finally {
      setBusy(null);
    }
  }

  if (loadError) return <p className="notice error" role="alert">{loadError}</p>;
  if (!trips) return <p className="notice">Loading trips…</p>;
  if (trips.length === 0) return <p className="notice" data-testid="trips-empty">You have no trips yet.</p>;

  return (
    <ul className="trips">
      {trips.map((t) => (
        <li key={t.id} className="trip" data-testid="trip-row">
          <div>
            <strong data-testid="trip-code">{t.confirmationCode}</strong>
            <h2 data-testid="trip-vehicle">{formatTripVehicle(t)}</h2>
            <p className="meta" data-testid="trip-location">{formatLocation(t.vehicle.location)}</p>
            <p className="meta" data-testid="trip-dates">{formatRange(t.pickupAt, t.returnAt)}</p>
            {changing === t.id && (
              <ChangeDates
                code={t.confirmationCode}
                trip={t}
                onChanged={(dates) => {
                  setTrips((ts) => ts && ts.map((x) => (x.id === t.id ? { ...x, ...dates } : x)));
                  setChanging(null);
                }}
              />
            )}
          </div>
          <div className="trip-side">
            <span className="badge" data-testid="trip-status">{formatStatus(t.status)}</span>
            <strong data-testid="trip-total">{formatMoney(t.totalCents)}</strong>
            {t.lateFeeCents !== null && <span className="meta">Late fee <span data-testid="trip-late-fee">{formatMoney(t.lateFeeCents)}</span></span>}
            {t.finalTotalCents !== null && <span>Final total <strong data-testid="trip-final-total">{formatMoney(t.finalTotalCents)}</strong></span>}
            {t.status === 'CONFIRMED' && canCancel(t.pickupAt, now) && (
              <button type="button" className="secondary" data-testid="change-button" onClick={() => setChanging(changing === t.id ? null : t.id)}>
                {changing === t.id ? 'Keep these dates' : 'Change dates'}
              </button>
            )}
            {t.status === 'CONFIRMED' && canCancel(t.pickupAt, now) && failed.get(t.confirmationCode) !== cancelErrorText('CANNOT_CANCEL') && (
              <button type="button" className="secondary" data-testid="cancel-button" disabled={busy === t.confirmationCode} onClick={() => cancel(t.confirmationCode)}>
                Cancel
              </button>
            )}
            {failed.has(t.confirmationCode) && <p className="trip-error" role="alert">{failed.get(t.confirmationCode)}</p>}
          </div>
        </li>
      ))}
    </ul>
  );
}
