import { useEffect, useState } from 'react';
import { CLASSES, formatClass, formatCount, formatLocation, formatRate } from './format';
import { gql } from './graphql';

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
const VEHICLES_QUERY = `query Vehicles($locationId: ID, $vehicleClass: VehicleClass) {
  vehicles(locationId: $locationId, vehicleClass: $vehicleClass) {
    id make model year vehicleClass seats dailyRateCents location { id code name }
  }
}`;

export default function BrowsePage() {
  const [locations, setLocations] = useState<Location[]>([]);
  const [locationId, setLocationId] = useState('');
  const [vehicleClass, setVehicleClass] = useState('');
  const [vehicles, setVehicles] = useState<Vehicle[] | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    gql<{ locations: Location[] }>(LOCATIONS_QUERY)
      .then((d) => setLocations(d.locations))
      .catch(() => setFailed(true));
  }, []);

  useEffect(() => {
    let current = true; // a newer filter change makes this response stale
    setFailed(false);
    gql<{ vehicles: Vehicle[] }>(VEHICLES_QUERY, {
      locationId: locationId || null,
      vehicleClass: vehicleClass || null,
    })
      .then((d) => current && setVehicles(d.vehicles)) // previous list stays on screen while refetching
      .catch(() => current && setFailed(true));
    return () => {
      current = false;
    };
  }, [locationId, vehicleClass]);

  return (
    <>
      <header className="site-header">
        <div className="container">
          <h1>Sequoia Drive</h1>
          <p>Rent the right car, right where you land.</p>
        </div>
      </header>
      <main className="container">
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
          {vehicles && !failed && (
            <p className="count" data-testid="result-count">
              {formatCount(vehicles.length)}
            </p>
          )}
        </section>

        {failed ? (
          <p className="notice error" data-testid="error-state" role="alert">
            Could not load vehicles. Please try again.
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
              <li key={v.id} className="card" data-testid="vehicle-card">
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
      </main>
    </>
  );
}
