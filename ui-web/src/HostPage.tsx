import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { counterErrorText, formatGuestRating, formatMoney, formatRange, formatStatus } from './format';
import TripReviews, { TRIP_REVIEW_FIELDS, type ReviewShown } from './Reviews';
import { ApiError, failureText, gql } from './graphql';

interface MyVehicle {
  id: string;
  make: string;
  model: string;
  year: number;
  retiredAt: string | null;
}
interface Request {
  id: string;
  confirmationCode: string;
  status: string;
  pickupAt: string;
  returnAt: string;
  totalCents: number;
  odometerOut: number | null;
  customer: { displayName: string | null };
  vehicle: { id: string; make: string; model: string; year: number };
  customerRating?: number | null; // P10: hosts' public reviews of this guest
  returnedAt?: string | null;
  myReview?: { id: string; public: boolean } | null;
  reviews?: ReviewShown[];
}

const MINE = '{ myVehicles { id make model year retiredAt } }';
const LIST = 'mutation List($i: HostVehicleInput!) { listMyVehicle(input: $i) { id } }';
const RETIRE = 'mutation Retire($v: ID!) { retireMyVehicle(id: $v) { id retiredAt } }';
// What booking-service owns comes back from the mutations; the guest and the vehicle stay as they were read.
const OWN = 'id confirmationCode status pickupAt returnAt totalCents odometerOut returnedAt';
const REQUESTS = `{ hostReservations { ${OWN} customer { displayName } vehicle { id make model year } customerRating ${TRIP_REVIEW_FIELDS} } }`;
const ACCEPT = `mutation Accept($c: String!) { acceptReservation(confirmationCode: $c) { ${OWN} } }`;
const DECLINE = `mutation Decline($c: String!) { declineReservation(confirmationCode: $c) { ${OWN} } }`;
const PICK_UP = `mutation PickUp($c: String!, $o: Int!, $f: Int!) { pickUp(confirmationCode: $c, odometer: $o, fuel: $f) { ${OWN} } }`;
const RETURN = `mutation Return($c: String!, $o: Int!, $f: Int!) { returnVehicle(confirmationCode: $c, odometer: $o, fuel: $f) { ${OWN} } }`;

const CLASSES = ['ECONOMY', 'COMPACT', 'MIDSIZE', 'FULLSIZE', 'SUV', 'LUXURY', 'MINIVAN', 'TRUCK'];
const EMPTY = { make: '', model: '', year: '', vehicleClass: 'COMPACT', seats: '', transmission: 'AUTOMATIC', rate: '', city: '', state: '', address: '', instantBook: true };
type Form = typeof EMPTY;

const vehicleName = (v: { year: number; make: string; model: string }) => `${v.year} ${v.make} ${v.model}`;

/** P9: a signed-in user's own vehicles (list, retire) and the reservations on them (answer, hand over, take back). */
export default function HostPage() {
  const [form, setForm] = useState<Form>(EMPTY);
  const [vehicles, setVehicles] = useState<MyVehicle[]>([]);
  const [requests, setRequests] = useState<Request[]>([]);
  const [formError, setFormError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // A read that a later read or change overtook is dropped: the page's two first reads (StrictMode) once came back after a pick-up
  // and showed the reservation as Confirmed again (P10, the list reads reviews and is slower).
  const reads = useRef(0);
  const load = useCallback(async () => {
    const mine = ++reads.current;
    const [v, r] = await Promise.all([gql<{ myVehicles: MyVehicle[] }>(MINE), gql<{ hostReservations: Request[] }>(REQUESTS)]);
    if (mine !== reads.current) return;
    setVehicles(v.myVehicles);
    setRequests(r.hostReservations);
  }, []);

  useEffect(() => {
    load().catch((e) => setError(failureText(e, 'Could not load your vehicles. Please try again.')));
  }, [load]);

  const set = (field: keyof Form) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [field]: e.target.value }));

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setFormError(null);
    try {
      const input = {
        make: form.make.trim(), model: form.model.trim(), year: Number(form.year), vehicleClass: form.vehicleClass, seats: Number(form.seats),
        transmission: form.transmission, dailyRateCents: Math.round(Number(form.rate) * 100), city: form.city.trim(), state: form.state.trim(),
        address: form.address.trim(), instantBook: form.instantBook,
      };
      await gql(LIST, { i: input });
      setForm(EMPTY);
      await load();
    } catch (err) {
      setFormError(failureText(err, (err as ApiError).code === 'PROFILE_INCOMPLETE'
        ? 'Add your name and phone number in your account first.' : 'Could not list the vehicle. Please try again.'));
    } finally {
      setBusy(false);
    }
  }

  /** One change at a time; the row takes what booking-service answers. */
  async function change(work: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await work();
    } catch (e) {
      setError(failureText(e, counterErrorText((e as ApiError).code)));
    } finally {
      setBusy(false);
    }
  }

  function answer(row: Request, query: string, operation: string, variables: Record<string, unknown> = {}) {
    void change(async () => {
      const d = await gql<Record<string, Partial<Request>>>(query, { c: row.confirmationCode, ...variables });
      reads.current++; // a read still on its way is older than this answer
      setRequests((rs) => rs.map((r) => (r.id === row.id ? { ...r, ...d[operation] } : r)));
    });
  }

  function retire(v: MyVehicle) {
    void change(async () => {
      const d = await gql<{ retireMyVehicle: { retiredAt: string } }>(RETIRE, { v: v.id });
      reads.current++;
      setVehicles((vs) => vs.map((x) => (x.id === v.id ? { ...x, retiredAt: d.retireMyVehicle.retiredAt } : x)));
    });
  }

  return (
    <>
      <h2>List a vehicle</h2>
      <form className="filters host-form" onSubmit={submit}>
        <label>Make<input data-testid="host-make" value={form.make} onChange={set('make')} required /></label>
        <label>Model<input data-testid="host-model" value={form.model} onChange={set('model')} required /></label>
        <label>Year<input data-testid="host-year" inputMode="numeric" value={form.year} onChange={set('year')} required /></label>
        <label>
          Class
          <select data-testid="host-class" value={form.vehicleClass} onChange={set('vehicleClass')}>
            {CLASSES.map((c) => <option key={c} value={c}>{c[0] + c.slice(1).toLowerCase()}</option>)}
          </select>
        </label>
        <label>Seats<input data-testid="host-seats" inputMode="numeric" value={form.seats} onChange={set('seats')} required /></label>
        <label>
          Transmission
          <select data-testid="host-transmission" value={form.transmission} onChange={set('transmission')}>
            <option value="AUTOMATIC">Automatic</option>
            <option value="MANUAL">Manual</option>
          </select>
        </label>
        <label>Dollars a day<input data-testid="host-rate" inputMode="decimal" value={form.rate} onChange={set('rate')} required /></label>
        <label>City<input data-testid="host-city" value={form.city} onChange={set('city')} required /></label>
        <label>State<input data-testid="host-state" value={form.state} onChange={set('state')} required /></label>
        <label>Pick-up address<input data-testid="host-address" value={form.address} onChange={set('address')} required /></label>
        <label className="check">
          <input type="checkbox" data-testid="host-instant" checked={form.instantBook} onChange={(e) => setForm((f) => ({ ...f, instantBook: e.target.checked }))} />
          Accept bookings at once
        </label>
        <button type="submit" className="primary" data-testid="host-submit" disabled={busy}>List it</button>
      </form>
      {formError && <p className="notice error" data-testid="host-error" role="alert">{formError}</p>}

      <h2>My vehicles</h2>
      <ul className="trips">
        {vehicles.map((v) => (
          <li key={v.id} className="trip" data-testid="host-vehicle">
            <h3 data-testid="host-vehicle-name">{vehicleName(v)}</h3>
            <div className="trip-side">
              {v.retiredAt ? (
                <span className="badge" data-testid="host-vehicle-retired">Retired</span>
              ) : (
                <button type="button" className="secondary" data-testid="host-vehicle-retire" disabled={busy} onClick={() => retire(v)}>Retire</button>
              )}
            </div>
          </li>
        ))}
      </ul>

      <h2>Reservations on my vehicles</h2>
      {error && <p className="notice error" data-testid="host-request-error" role="alert">{error}</p>}
      <ul className="trips">
        {requests.map((r) => (
          <RequestRow key={r.id} row={r} busy={busy} onAnswer={answer} onInvalid={setError} onReviewed={() => load().catch(() => undefined)} />
        ))}
      </ul>
    </>
  );
}

interface RowProps {
  row: Request;
  busy: boolean;
  onAnswer: (row: Request, query: string, operation: string, variables?: Record<string, unknown>) => void;
  onInvalid: (text: string) => void;
  onReviewed: () => void;
}

function RequestRow({ row, busy, onAnswer, onInvalid, onReviewed }: RowProps) {
  const [now] = useState(() => new Date());
  const [odometer, setOdometer] = useState('');
  const [fuel, setFuel] = useState(''); // no default: a reading nobody took must not be saved
  const handOver = row.status === 'CONFIRMED' ? 'pickUp' : row.status === 'ACTIVE' ? 'returnVehicle' : null;

  function go() {
    if (!/^\d{1,9}$/.test(odometer.trim())) {
      onInvalid('Enter the odometer reading as a whole number.');
      return;
    }
    if (!fuel) {
      onInvalid('Choose the fuel level.');
      return;
    }
    onAnswer(row, handOver === 'pickUp' ? PICK_UP : RETURN, handOver!, { o: Number(odometer), f: Number(fuel) });
    setOdometer('');
    setFuel('');
  }

  return (
    <li className="trip staff-row" data-testid="host-request">
      <div>
        <strong>{row.confirmationCode}</strong>
        <h3>{vehicleName(row.vehicle)}</h3>
        <p className="meta">{formatRange(row.pickupAt, row.returnAt)}</p>
        <p className="meta">Guest <span data-testid="host-request-guest">{row.customer.displayName}</span>
          {' · '}<span data-testid="guest-rating">{formatGuestRating(row.customerRating)}</span></p>
        <TripReviews code={row.confirmationCode} status={row.status} returnedAt={row.returnedAt ?? null} mine={row.myReview ?? null}
          reviews={row.reviews ?? []} now={now} onSaved={onReviewed} />
      </div>
      <div className="trip-side">
        <span className="badge" data-testid="host-request-status">{formatStatus(row.status)}</span>
        <span className="meta">{`Total ${formatMoney(row.totalCents)}`}</span>
        {row.status === 'PENDING' && (
          <div className="reading">
            <button type="button" className="primary" data-testid="host-accept" disabled={busy} onClick={() => onAnswer(row, ACCEPT, 'acceptReservation')}>Accept</button>
            <button type="button" className="secondary" data-testid="host-decline" disabled={busy} onClick={() => onAnswer(row, DECLINE, 'declineReservation')}>Decline</button>
          </div>
        )}
        {handOver && (
          <div className="reading">
            {row.odometerOut !== null && <span className="meta">{`Odometer at pickup ${row.odometerOut}`}</span>}
            <label>
              Odometer
              <input inputMode="numeric" data-testid="host-odometer" value={odometer} onChange={(e) => setOdometer(e.target.value)} />
            </label>
            <label>
              Fuel
              <select data-testid="host-fuel" value={fuel} onChange={(e) => setFuel(e.target.value)}>
                <option value="" disabled>Choose</option>
                {[8, 7, 6, 5, 4, 3, 2, 1, 0].map((n) => (
                  <option key={n} value={n}>{n === 8 ? 'Full' : n === 0 ? 'Empty' : `${n}/8`}</option>
                ))}
              </select>
            </label>
            <button type="button" className="primary" data-testid={handOver === 'pickUp' ? 'host-pickup' : 'host-return'} disabled={busy} onClick={go}>
              {handOver === 'pickUp' ? 'Hand over' : 'Take back'}
            </button>
          </div>
        )}
      </div>
    </li>
  );
}
