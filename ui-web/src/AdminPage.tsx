import { useEffect, useState, type FormEvent, type ReactNode } from 'react';
import { CLASSES, adminErrorText, dollarsToCents, formatClass, formatLocation, formatMoney, formatRange, formatRate, formatTransmission, localToUtcIso } from './format';
import { ApiError, failureText, gql } from './graphql';

interface Location {
  id: string;
  code: string;
  name: string;
  city: string;
  state: string;
  openingHours: string | null;
  airportFeeCents: number;
}
interface Vehicle {
  id: string;
  make: string;
  model: string;
  year: number;
  vehicleClass: string;
  seats: number;
  transmission: string;
  ownDailyRateCents: number;
  retiredAt: string | null;
  location: { id: string; code: string; name: string };
}
interface Data {
  locations: Location[];
  adminVehicles: Vehicle[];
  classRates: { location: { id: string; code: string; name: string }; vehicleClass: string; dailyRateCents: number }[];
  maintenance: { id: string; startAt: string; endAt: string; vehicle: { id: string; make: string; model: string; year: number; location: { code: string } } }[];
}

const LOAD = `query Admin {
  locations { id code name city state openingHours airportFeeCents }
  adminVehicles { id make model year vehicleClass seats transmission ownDailyRateCents retiredAt location { id code name } }
  classRates { location { id code name } vehicleClass dailyRateCents }
  maintenance { id startAt endAt vehicle { id make model year location { code } } }
}`;
const ADD_VEHICLE = `mutation AddVehicle($i: VehicleInput!) { addVehicle(input: $i) { id } }`;
const UPDATE_VEHICLE = `mutation UpdateVehicle($id: ID!, $i: VehicleInput!) { updateVehicle(id: $id, input: $i) { id } }`;
const RETIRE = `mutation Retire($id: ID!) { retireVehicle(id: $id) { id } }`;
const RESTORE = `mutation Restore($id: ID!) { restoreVehicle(id: $id) { id } }`;
const ADD_LOCATION = `mutation AddLocation($i: LocationInput!) { addLocation(input: $i) { id } }`;
const UPDATE_LOCATION = `mutation UpdateLocation($id: ID!, $i: LocationInput!) { updateLocation(id: $id, input: $i) { id } }`;
const SET_RATE = `mutation SetRate($l: ID!, $c: VehicleClass!, $r: Int!) { setClassRate(locationId: $l, vehicleClass: $c, dailyRateCents: $r) { dailyRateCents } }`;
const CLEAR_RATE = `mutation ClearRate($l: ID!, $c: VehicleClass!) { clearClassRate(locationId: $l, vehicleClass: $c) }`;
const ADD_MAINTENANCE = `mutation AddMaintenance($v: ID!, $p: DateTime!, $r: DateTime!) { addMaintenance(vehicleId: $v, startAt: $p, endAt: $r) { id } }`;
const END_MAINTENANCE = `mutation EndMaintenance($id: ID!) { endMaintenance(id: $id) }`;

const NEW_VEHICLE = { make: '', model: '', year: '', vehicleClass: 'ECONOMY', seats: '5', transmission: 'AUTOMATIC', rate: '', locationId: '' };
const NEW_LOCATION = { code: '', name: '', city: '', state: '', openingHours: '', fee: '' };
const vehicleName = (v: { year: number; make: string; model: string }) => `${v.year} ${v.make} ${v.model}`;

/** A whole number from a text field; NaN for anything else, so that the caller can refuse it before the server is asked. */
const whole = (text: string) => (/^\d{1,9}$/.test(text.trim()) ? Number(text) : NaN);

/** The fleet manager's page (P6). App shows it to an Admin only; the server checks every operation again. */
export default function AdminPage() {
  const [data, setData] = useState<Data | null>(null); // null = loading
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [vehicle, setVehicle] = useState(NEW_VEHICLE);
  const [vehicleId, setVehicleId] = useState<string | null>(null); // the vehicle being edited; null: the form adds one
  const [location, setLocation] = useState(NEW_LOCATION);
  const [locationId, setLocationId] = useState<string | null>(null);
  const [rate, setRate] = useState({ locationId: '', vehicleClass: 'ECONOMY', amount: '' });
  const [service, setService] = useState({ vehicleId: '', start: '', end: '' });

  const load = async () => setData(await gql<Data>(LOAD));

  useEffect(() => {
    load().catch((e) => setError(failureText(e, 'Could not load the fleet. Please try again.')));
  }, []);

  /** One change at a time, then everything is read again; an error stays on the page until the next change starts. */
  async function change(query: string, variables: Record<string, unknown>, done?: () => void) {
    setBusy(true);
    setError(null);
    try {
      await gql(query, variables);
      done?.();
      await load().catch((e) => setError(failureText(e, 'Saved, but the page could not be refreshed. Please reload it.')));
    } catch (e) {
      const { code, extensions } = e as ApiError;
      setError(failureText(e, adminErrorText(code, extensions?.confirmationCodes as string[] | undefined)));
    } finally {
      setBusy(false);
    }
  }

  function saveVehicle(e: FormEvent) {
    e.preventDefault();
    const { rate: dollars, year, seats, ...rest } = vehicle;
    const dailyRateCents = dollarsToCents(dollars);
    if (dailyRateCents === null || Number.isNaN(whole(year)) || Number.isNaN(whole(seats)) || !vehicle.locationId) {
      setError(adminErrorText('INVALID_VEHICLE'));
      return;
    }
    const input = { ...rest, year: whole(year), seats: whole(seats), dailyRateCents };
    void change(vehicleId ? UPDATE_VEHICLE : ADD_VEHICLE, { id: vehicleId ?? undefined, i: input }, () => {
      setVehicle(NEW_VEHICLE);
      setVehicleId(null);
    });
  }

  function editVehicle(v: Vehicle) {
    setVehicleId(v.id);
    setVehicle({
      make: v.make, model: v.model, year: String(v.year), vehicleClass: v.vehicleClass, seats: String(v.seats), transmission: v.transmission,
      rate: (v.ownDailyRateCents / 100).toFixed(2), locationId: v.location.id,
    });
  }

  function saveLocation(e: FormEvent) {
    e.preventDefault();
    const { fee, ...rest } = location;
    const airportFeeCents = dollarsToCents(fee.trim() || '0'); // empty: none
    if (airportFeeCents === null) {
      setError(adminErrorText('INVALID_LOCATION'));
      return;
    }
    const input = { ...rest, openingHours: location.openingHours || null, airportFeeCents }; // empty hours: not known
    void change(locationId ? UPDATE_LOCATION : ADD_LOCATION, { id: locationId ?? undefined, i: input }, () => {
      setLocation(NEW_LOCATION);
      setLocationId(null);
    });
  }

  function saveRate(e: FormEvent) {
    e.preventDefault();
    const cents = dollarsToCents(rate.amount);
    if (cents === null || !rate.locationId) {
      setError(adminErrorText('INVALID_RATE'));
      return;
    }
    void change(SET_RATE, { l: rate.locationId, c: rate.vehicleClass, r: cents }, () => setRate({ ...rate, amount: '' }));
  }

  function saveMaintenance(e: FormEvent) {
    e.preventDefault();
    const [p, r] = [localToUtcIso(service.start), localToUtcIso(service.end)];
    if (!service.vehicleId || !p || !r) {
      setError('Choose a vehicle, a start and an end.');
      return;
    }
    void change(ADD_MAINTENANCE, { v: service.vehicleId, p, r }, () => setService({ vehicleId: '', start: '', end: '' }));
  }

  const problem = error && <p className="notice error admin-error" data-testid="admin-error" role="alert">{error}</p>;
  if (!data) return problem || <p className="notice">Loading the fleet…</p>;

  const text = (label: string, testid: string, value: string, set: (value: string) => void, type = 'text') => (
    <label>
      {label}
      <input type={type} data-testid={testid} value={value} onChange={(e) => set(e.target.value)} />
    </label>
  );
  const choice = (label: string, testid: string, value: string, set: (value: string) => void, options: ReactNode) => (
    <label>
      {label}
      <select data-testid={testid} value={value} onChange={(e) => set(e.target.value)}>{options}</select>
    </label>
  );
  const classes = CLASSES.map((c) => <option key={c} value={c}>{formatClass(c)}</option>);
  const places = [
    <option key="" value="" disabled>Choose</option>,
    ...data.locations.map((l) => <option key={l.id} value={l.id}>{formatLocation(l)}</option>),
  ];

  return (
    <div className="admin">
      {problem}

      <h2 className="section">Locations</h2>
      <form className="filters" noValidate onSubmit={saveLocation}>
        {text('Code', 'admin-location-code', location.code, (code) => setLocation({ ...location, code: code.toUpperCase() }))}
        {text('Name', 'admin-location-name', location.name, (name) => setLocation({ ...location, name }))}
        {text('City', 'admin-location-city', location.city, (city) => setLocation({ ...location, city }))}
        {text('State', 'admin-location-state', location.state, (state) => setLocation({ ...location, state: state.toUpperCase() }))}
        {text('Opening hours (optional)', 'admin-location-hours', location.openingHours, (openingHours) => setLocation({ ...location, openingHours }))}
        {text('Airport fee in dollars (optional)', 'admin-location-fee', location.fee, (fee) => setLocation({ ...location, fee }))}
        <button type="submit" className="primary" data-testid="admin-location-save" disabled={busy}>{locationId ? 'Save location' : 'Add location'}</button>
        {locationId && <button type="button" className="secondary" onClick={() => { setLocationId(null); setLocation(NEW_LOCATION); }}>Cancel</button>}
      </form>
      <ul className="rows">
        {data.locations.map((l) => (
          <li key={l.id} data-testid="admin-location-row">
            <span><strong>{formatLocation(l)}</strong> {`${l.city}, ${l.state}`}{l.openingHours && ` · ${l.openingHours}`}{l.airportFeeCents > 0 && ` · Airport fee ${formatMoney(l.airportFeeCents)}`}</span>
            <button type="button" className="secondary" data-testid="admin-location-edit" disabled={busy}
              onClick={() => { setLocationId(l.id); setLocation({ code: l.code, name: l.name, city: l.city, state: l.state, openingHours: l.openingHours ?? '', fee: (l.airportFeeCents / 100).toFixed(2) }); }}>
              Edit
            </button>
          </li>
        ))}
      </ul>

      <h2 className="section">Class rates</h2>
      <p className="meta">A class rate replaces the vehicles' own rates at that location.</p>
      <form className="filters" noValidate onSubmit={saveRate}>
        {choice('Location', 'admin-rate-location', rate.locationId, (id) => setRate({ ...rate, locationId: id }), places)}
        {choice('Class', 'admin-rate-class', rate.vehicleClass, (vehicleClass) => setRate({ ...rate, vehicleClass }), classes)}
        {text('Dollars per day', 'admin-rate-amount', rate.amount, (amount) => setRate({ ...rate, amount }))}
        <button type="submit" className="primary" data-testid="admin-rate-save" disabled={busy}>Set rate</button>
      </form>
      <ul className="rows">
        {data.classRates.map((r) => (
          <li key={r.location.id + r.vehicleClass} data-testid="admin-rate-row">
            <span><strong>{`${formatClass(r.vehicleClass)}, ${formatLocation(r.location)}`}</strong> {formatRate(r.dailyRateCents)}</span>
            <button type="button" className="secondary" data-testid="admin-rate-clear" disabled={busy} onClick={() => void change(CLEAR_RATE, { l: r.location.id, c: r.vehicleClass })}>Clear</button>
          </li>
        ))}
      </ul>

      <h2 className="section">Maintenance</h2>
      <form className="filters" noValidate onSubmit={saveMaintenance}>
        {choice('Vehicle', 'admin-maintenance-vehicle', service.vehicleId, (id) => setService({ ...service, vehicleId: id }), [
          <option key="" value="" disabled>Choose</option>,
          ...data.adminVehicles.map((v) => <option key={v.id} value={v.id}>{`${vehicleName(v)}, ${v.location.code} (#${v.id})`}</option>),
        ])}
        {text('From', 'admin-maintenance-start', service.start, (start) => setService({ ...service, start }), 'datetime-local')}
        {text('Until', 'admin-maintenance-end', service.end, (end) => setService({ ...service, end }), 'datetime-local')}
        <button type="submit" className="primary" data-testid="admin-maintenance-save" disabled={busy}>Take out of service</button>
      </form>
      <ul className="rows">
        {data.maintenance.map((m) => (
          <li key={m.id} data-testid="admin-maintenance-row">
            <span><strong>{`${vehicleName(m.vehicle)}, ${m.vehicle.location.code}`}</strong> {formatRange(m.startAt, m.endAt)}</span>
            <button type="button" className="secondary" data-testid="admin-maintenance-end-now" disabled={busy} onClick={() => void change(END_MAINTENANCE, { id: m.id })}>End</button>
          </li>
        ))}
      </ul>

      <h2 className="section">Vehicles</h2>
      <form className="filters" noValidate onSubmit={saveVehicle}>
        {text('Make', 'admin-vehicle-make', vehicle.make, (make) => setVehicle({ ...vehicle, make }))}
        {text('Model', 'admin-vehicle-model', vehicle.model, (model) => setVehicle({ ...vehicle, model }))}
        {text('Year', 'admin-vehicle-year', vehicle.year, (year) => setVehicle({ ...vehicle, year }))}
        {choice('Class', 'admin-vehicle-class', vehicle.vehicleClass, (vehicleClass) => setVehicle({ ...vehicle, vehicleClass }), classes)}
        {text('Seats', 'admin-vehicle-seats', vehicle.seats, (seats) => setVehicle({ ...vehicle, seats }))}
        {choice('Transmission', 'admin-vehicle-transmission', vehicle.transmission, (transmission) => setVehicle({ ...vehicle, transmission }),
          ['AUTOMATIC', 'MANUAL'].map((t) => <option key={t} value={t}>{formatTransmission(t)}</option>))}
        {text('Dollars per day', 'admin-vehicle-rate', vehicle.rate, (dollars) => setVehicle({ ...vehicle, rate: dollars }))}
        {choice('Location', 'admin-vehicle-location', vehicle.locationId, (id) => setVehicle({ ...vehicle, locationId: id }), places)}
        <button type="submit" className="primary" data-testid="admin-vehicle-save" disabled={busy}>{vehicleId ? 'Save vehicle' : 'Add vehicle'}</button>
        {vehicleId && <button type="button" className="secondary" onClick={() => { setVehicleId(null); setVehicle(NEW_VEHICLE); }}>Cancel</button>}
      </form>
      <ul className="rows">
        {data.adminVehicles.map((v) => (
          <li key={v.id} data-testid="admin-vehicle-row">
            <span>
              <strong>{vehicleName(v)}</strong> {`${formatClass(v.vehicleClass)} · ${v.seats} seats · ${formatTransmission(v.transmission)} · ${formatLocation(v.location)} · ${formatRate(v.ownDailyRateCents)}`}
            </span>
            <span className="row-actions">
              <span className="badge" data-testid="admin-vehicle-state">{v.retiredAt ? 'Retired' : 'In use'}</span>
              <button type="button" className="secondary" data-testid="admin-vehicle-edit" disabled={busy} onClick={() => editVehicle(v)}>Edit</button>
              {v.retiredAt ? (
                <button type="button" className="secondary" data-testid="admin-vehicle-restore" disabled={busy} onClick={() => void change(RESTORE, { id: v.id })}>Restore</button>
              ) : (
                <button type="button" className="secondary" data-testid="admin-vehicle-retire" disabled={busy} onClick={() => void change(RETIRE, { id: v.id })}>Retire</button>
              )}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
