import { useEffect, useRef, useState, type FormEvent } from 'react';
import { counterErrorText, formatClass, formatLocation, formatMoney, formatRange, formatStatus } from './format';
import { ApiError, failureText, gql } from './graphql';

interface Vehicle {
  id: string;
  make: string;
  model: string;
  year: number;
}
interface Row {
  id: string;
  confirmationCode: string;
  status: string;
  pickupAt: string;
  returnAt: string;
  totalCents: number;
  odometerOut: number | null;
  lateFeeCents: number | null;
  finalTotalCents: number | null;
  customer: { email: string; profile: { fullName: string; phone: string } | null };
  bookedClass: string | null;
  vehicle: Vehicle & { location: { id: string; code: string; name: string } };
}

// What booking-service owns. The mutations ask for nothing else: a pick-up that is committed must not look failed
// because user-service or fleet-service cannot fill in the customer or the vehicle.
const OWN = 'id confirmationCode status pickupAt returnAt totalCents odometerOut lateFeeCents finalTotalCents bookedClass';
const ROW = `${OWN}
  customer { email profile { fullName phone } } vehicle { id make model year location { id code name } }`;
const FIND = `query Find($c: String, $e: String) { staffReservations(confirmationCode: $c, email: $e) { ${ROW} } }`;
const PICK_UP = `mutation PickUp($c: String!, $o: Int!, $f: Int!, $v: ID) { pickUp(confirmationCode: $c, odometer: $o, fuel: $f, vehicleId: $v) { ${OWN} } }`;
const RETURN = `mutation Return($c: String!, $o: Int!, $f: Int!) { returnVehicle(confirmationCode: $c, odometer: $o, fuel: $f) { ${OWN} } }`;
const FREE = `query Free($l: ID!, $c: VehicleClass!, $p: DateTime!, $r: DateTime!) {
  vehicles(locationId: $l, vehicleClass: $c, pickupAt: $p, returnAt: $r) { id make model year } }`;
const NO_SHOWS = `mutation NoShows { markNoShows }`;

type Search = { c: string } | { e: string };

/** The counter: find a reservation, hand the vehicle over, take it back. App shows it to Staff and Admin only. */
export default function StaffPage() {
  const [code, setCode] = useState('');
  const [email, setEmail] = useState('');
  const [rows, setRows] = useState<Row[] | null>(null); // null = not searched yet
  const [error, setError] = useState<string | null>(null);
  const [marked, setMarked] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const last = useRef<Search | null>(null);

  /** One request at a time; an error stays on the page until the next one starts. */
  async function attempt(work: () => Promise<void>) {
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

  async function find(search: Search) {
    const d = await gql<{ staffReservations: Row[] }>(FIND, search);
    last.current = search;
    setRows(d.staffReservations);
  }

  function submit(e: FormEvent) {
    e.preventDefault();
    const c = code.trim().toUpperCase();
    if (!c && !email.trim()) {
      setError('Enter a confirmation code or an email.');
      return;
    }
    last.current = null; // a search that fails must not leave the previous reservation's buttons on the page
    setRows(null);
    void attempt(() => find(c ? { c } : { e: email }));
  }

  function move(row: Row, operation: 'pickUp' | 'returnVehicle', odometer: number, fuel: number, swap?: Vehicle) {
    void attempt(async () => {
      const d = await gql<Record<string, Omit<Row, 'customer' | 'vehicle'>>>(operation === 'pickUp' ? PICK_UP : RETURN, { c: row.confirmationCode, o: odometer, f: fuel, ...(swap && { v: swap.id }) });
      setRows((rs) => rs && rs.map((r) => (r.id === row.id ? { ...r, ...d[operation], vehicle: { ...r.vehicle, ...swap } } : r)));
    });
  }

  function markNoShows() {
    setMarked(null);
    void attempt(async () => {
      const d = await gql<{ markNoShows: number }>(NO_SHOWS);
      setMarked(d.markNoShows);
      if (last.current) { // a row on the page may have changed: if the search fails, it must not stay with its old button
        setRows(null);
        await find(last.current);
      }
    });
  }

  return (
    <>
      <form className="filters" onSubmit={submit}>
        <label>
          Confirmation code
          <input data-testid="staff-search-code" value={code} onChange={(e) => { setCode(e.target.value); setEmail(''); }} />
        </label>
        <label>
          or customer email
          <input data-testid="staff-search-email" value={email} onChange={(e) => { setEmail(e.target.value); setCode(''); }} />
        </label>
        <button type="submit" className="primary" data-testid="staff-search" disabled={busy}>Find</button>
        <button type="button" className="secondary" data-testid="staff-no-show" disabled={busy} onClick={markNoShows}>Mark no-shows</button>
        {marked !== null && (
          <p className="count" data-testid="staff-no-show-result" role="status">{`${marked} ${marked === 1 ? 'reservation' : 'reservations'} marked as no-show`}</p>
        )}
      </form>
      {error && <p className="notice error" data-testid="staff-error" role="alert">{error}</p>}
      {rows?.length === 0 && <p className="notice" data-testid="staff-empty">No reservation found.</p>}
      {rows && rows.length > 0 && (
        <ul className="trips">
          {rows.map((r) => (
            <Result key={r.id + r.status} row={r} busy={busy} onMove={move} onInvalid={setError} />
          ))}
        </ul>
      )}
    </>
  );
}

interface ResultProps {
  row: Row;
  busy: boolean;
  onMove: (row: Row, operation: 'pickUp' | 'returnVehicle', odometer: number, fuel: number, swap?: Vehicle) => void;
  onInvalid: (text: string) => void;
}

const vehicleName = (v: Vehicle) => `${v.year} ${v.make} ${v.model}`;

function Result({ row, busy, onMove, onInvalid }: ResultProps) {
  const [odometer, setOdometer] = useState('');
  const [fuel, setFuel] = useState(''); // no default: a reading nobody took must not be saved
  const [free, setFree] = useState<Vehicle[]>([]);
  const [swap, setSwap] = useState('');
  const canSwap = row.status === 'CONFIRMED' && row.bookedClass !== null; // a vehicle the customer chose is not swapped
  const operation = row.status === 'CONFIRMED' ? 'pickUp' : row.status === 'ACTIVE' ? 'returnVehicle' : null;

  useEffect(() => {
    if (!canSwap) return;
    let current = true;
    gql<{ vehicles: Vehicle[] }>(FREE, { l: row.vehicle.location.id, c: row.bookedClass, p: row.pickupAt, r: row.returnAt })
      .then((d) => current && setFree(d.vehicles))
      .catch(() => undefined); // the assigned vehicle can still be handed over
    return () => {
      current = false;
    };
  }, [canSwap, row.vehicle.location.id, row.bookedClass, row.pickupAt, row.returnAt]);

  function go() {
    if (!/^\d{1,9}$/.test(odometer.trim())) {
      onInvalid('Enter the odometer reading as a whole number.');
      return;
    }
    if (!fuel) {
      onInvalid('Choose the fuel level.');
      return;
    }
    onMove(row, operation!, Number(odometer), Number(fuel), free.find((v) => v.id === swap));
  }

  return (
    <li className="trip staff-row" data-testid="staff-result">
      <div>
        <strong>{row.confirmationCode}</strong>
        <h2 data-testid="staff-vehicle">{vehicleName(row.vehicle)}</h2>
        {row.bookedClass && <p className="meta">{`Booked as ${formatClass(row.bookedClass)}`}</p>}
        <p className="meta">{formatLocation(row.vehicle.location)}</p>
        <p className="meta">{formatRange(row.pickupAt, row.returnAt)}</p>
        <p className="meta">{[row.customer.profile?.fullName, row.customer.profile?.phone, row.customer.email].filter(Boolean).join(' · ')}</p>
      </div>
      <div className="trip-side">
        <span className="badge" data-testid="staff-status">{formatStatus(row.status)}</span>
        <span className="meta">{`Booked total ${formatMoney(row.totalCents)}`}</span>
        {operation && (
          <div className="reading">
            {row.odometerOut !== null && <span className="meta">{`Odometer at pickup ${row.odometerOut}`}</span>}
            {canSwap && (
              <label>
                Vehicle
                <select data-testid="staff-swap" value={swap} onChange={(e) => setSwap(e.target.value)}>
                  <option value="">{`${vehicleName(row.vehicle)} (assigned)`}</option>
                  {free.map((v) => (
                    <option key={v.id} value={v.id}>{`${vehicleName(v)} (#${v.id})`}</option>
                  ))}
                </select>
              </label>
            )}
            <label>
              Odometer
              <input inputMode="numeric" data-testid="staff-odometer" value={odometer} onChange={(e) => setOdometer(e.target.value)} />
            </label>
            <label>
              Fuel
              <select data-testid="staff-fuel" value={fuel} onChange={(e) => setFuel(e.target.value)}>
                <option value="" disabled>Choose</option>
                {[8, 7, 6, 5, 4, 3, 2, 1, 0].map((n) => (
                  <option key={n} value={n}>{n === 8 ? 'Full' : n === 0 ? 'Empty' : `${n}/8`}</option>
                ))}
              </select>
            </label>
            <button type="button" className="primary" data-testid={operation === 'pickUp' ? 'staff-pickup' : 'staff-return'} disabled={busy} onClick={go}>
              {operation === 'pickUp' ? 'Hand over' : 'Take back'}
            </button>
          </div>
        )}
        {row.lateFeeCents !== null && (
          <span className="meta">Late fee <strong data-testid="staff-late-fee">{formatMoney(row.lateFeeCents)}</strong></span>
        )}
        {row.finalTotalCents !== null && (
          <span>Final total <strong data-testid="staff-final-total">{formatMoney(row.finalTotalCents)}</strong></span>
        )}
      </div>
    </li>
  );
}
