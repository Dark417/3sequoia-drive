import { useEffect, useState } from 'react';
import { CLASSES, formatClass, formatCount, formatDays, formatLocation, formatRate, localToUtcIso, rentalDays, validateDates } from './format';
import { failureText, gql } from './graphql';

interface Location {
  id: string;
  code: string;
  name: string;
}
interface Vehicle {
  id: string;
  make: string;
  model: string;
  year: number;
  vehicleClass: string;
  seats: number;
  dailyRateCents: number;
  location: Location;
}

const LOCATIONS_QUERY = `{ locations { id code name } }`;
const VEHICLES_QUERY = `query Vehicles($locationId: ID, $vehicleClass: VehicleClass, $pickupAt: DateTime, $returnAt: DateTime) {
  vehicles(locationId: $locationId, vehicleClass: $vehicleClass, pickupAt: $pickupAt, returnAt: $returnAt) {
    id make model year vehicleClass seats dailyRateCents location { id code name }
  }
}`;

export default function BrowsePage() {
  const [locations, setLocations] = useState<Location[]>([]);
  const [locationId, setLocationId] = useState('');
  const [vehicleClass, setVehicleClass] = useState('');
  const [vehicles, setVehicles] = useState<Vehicle[] | null>(null);
  const [failed, setFailed] = useState('');
  const [pickup, setPickup] = useState('');
  const [ret, setRet] = useState('');

  const pickupAt = localToUtcIso(pickup);
  const returnAt = localToUtcIso(ret);
  const bothSet = pickupAt !== null && returnAt !== null;
  const dateError = bothSet ? validateDates(new Date(pickupAt), new Date(returnAt), new Date()) : null;
  const dateHint = !bothSet && (pickupAt !== null || returnAt !== null);
  const days = bothSet && dateError === null ? rentalDays(pickupAt, returnAt) : null;
  const dates = bothSet && dateError === null ? { pickupAt, returnAt } : { pickupAt: null, returnAt: null };

  useEffect(() => {
    gql<{ locations: Location[] }>(LOCATIONS_QUERY)
      .then((d) => setLocations(d.locations))
      .catch((e) => setFailed(failureText(e, 'Could not load vehicles. Please try again.')));
  }, []);

  useEffect(() => {
    if (dateError !== null) return; // nothing to request; the list below is hidden
    let current = true; // a newer filter change makes this response stale
    setFailed('');
    gql<{ vehicles: Vehicle[] }>(VEHICLES_QUERY, {
      locationId: locationId || null,
      vehicleClass: vehicleClass || null,
      pickupAt: dates.pickupAt,
      returnAt: dates.returnAt,
    })
      .then((d) => current && setVehicles(d.vehicles)) // previous list stays on screen while refetching
      .catch((e) => current && setFailed(failureText(e, 'Could not load vehicles. Please try again.')));
    return () => {
      current = false;
    };
  }, [locationId, vehicleClass, dates.pickupAt, dates.returnAt, dateError]);

  const detailHash = (id: string) => {
    const q = new URLSearchParams();
    if (dates.pickupAt && dates.returnAt) {
      q.set('pickupAt', dates.pickupAt);
      q.set('returnAt', dates.returnAt);
    }
    return `#/vehicles/${id}${q.size ? `?${q}` : ''}`;
  };

  return (
    <>
        <section className="filters" aria-label="Filters">
          <label>
            <span>Location</span>
            <select data-testid="location-select" value={locationId} onChange={(e) => setLocationId(e.target.value)}>
              <option value="">All locations</option>
              {locations.map((l) => (
                <option key={l.id} value={l.id}>
                  {formatLocation(l)}
                </option>
              ))}
            </select>
          </label>
          <label>
            <span>Class</span>
            <select data-testid="class-select" value={vehicleClass} onChange={(e) => setVehicleClass(e.target.value)}>
              <option value="">All classes</option>
              {CLASSES.map((c) => (
                <option key={c} value={c}>
                  {formatClass(c)}
                </option>
              ))}
            </select>
          </label>
          <label>
            <span>Pickup</span>
            <input type="datetime-local" data-testid="pickup-input" value={pickup} onChange={(e) => setPickup(e.target.value)} />
          </label>
          <label>
            <span>Return</span>
            <input type="datetime-local" data-testid="return-input" value={ret} onChange={(e) => setRet(e.target.value)} />
          </label>
          {days !== null && (
            <p className="count" data-testid="search-dates">
              {formatDays(days)}
            </p>
          )}
          {vehicles && !failed && dateError === null && (
            <p className="count" data-testid="result-count">
              {formatCount(vehicles.length)}
            </p>
          )}
        </section>

        {dateHint && (
          <p className="meta" data-testid="date-hint">
            Choose both pickup and return times to see availability.
          </p>
        )}

        {dateError !== null ? (
          <p className="notice error" data-testid="date-error" role="alert">
            {dateError}
          </p>
        ) : failed ? (
          <p className="notice error" data-testid="error-state" role="alert">
            {failed}
          </p>
        ) : vehicles === null ? (
          <p className="notice">Loading vehicles…</p>
        ) : vehicles.length === 0 ? (
          <p className="notice" data-testid="empty-state">
            No vehicles match these filters.
          </p>
        ) : (
          <ul className="grid">
            {vehicles.map((v) => (
              <li key={v.id} className="card" data-testid="vehicle-card" onClick={() => (window.location.hash = detailHash(v.id))}>
                <div className="photo" aria-hidden="true">
                  {formatClass(v.vehicleClass).charAt(0)}
                </div>
                <div className="body">
                  <span className="badge" data-testid="vehicle-class">
                    {formatClass(v.vehicleClass)}
                  </span>
                  <h2 data-testid="vehicle-name">{`${v.year} ${v.make} ${v.model}`}</h2>
                  <p className="meta" data-testid="vehicle-seats">{`${v.seats} seats`}</p>
                  <p className="meta" data-testid="vehicle-location">
                    {formatLocation(v.location)}
                  </p>
                  <p className="rate" data-testid="vehicle-rate">
                    {formatRate(v.dailyRateCents)}
                  </p>
                </div>
              </li>
            ))}
          </ul>
        )}
    </>
  );
}
