import { useEffect, useState } from 'react';
import { CLASSES, formatClass, formatCount, formatDays, formatLocation, formatRate, formatRating, formatTransmission, isInstant, localToUtcIso, rentalDays, utcIsoToLocal, validateDates } from './format';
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
  ownerType: string; // P9: COMPANY or HOST
  owner: { displayName: string | null } | null;
  rating: number | null; // P10
  reviewCount: number | null;
}

interface Offer {
  vehicleClass: string;
  dailyRateCents: number;
  example: { make: string; model: string };
}

const LOCATIONS_QUERY = `{ locations { id code name } }`;
const OFFERS_QUERY = `query Offers($l: ID!, $p: DateTime!, $r: DateTime!) { classOffers(locationId: $l, pickupAt: $p, returnAt: $r) {
  vehicleClass dailyRateCents example { make model } } }`;
const VEHICLES_QUERY = `query Vehicles($locationId: ID, $vehicleClass: VehicleClass, $pickupAt: DateTime, $returnAt: DateTime,
  $minSeats: Int, $transmission: Transmission, $sort: VehicleSort, $ownerType: OwnerType) {
  vehicles(locationId: $locationId, vehicleClass: $vehicleClass, pickupAt: $pickupAt, returnAt: $returnAt,
    minSeats: $minSeats, transmission: $transmission, sort: $sort, ownerType: $ownerType) {
    id make model year vehicleClass seats dailyRateCents location { id code name } ownerType owner { displayName } rating reviewCount
  }
}`;

const SEATS = ['4', '5', '7', '8'];
const TRANSMISSIONS = ['AUTOMATIC', 'MANUAL'];
const SORTS = ['PRICE_ASC', 'PRICE_DESC'];
const OWNERS = ['COMPANY', 'HOST']; // P9

/** The filters live in the URL (`#/?seats=5&sort=PRICE_ASC`), so a reload keeps them; a value this page does not offer is dropped. */
export default function BrowsePage({ params }: { params: URLSearchParams }) {
  const known = (name: string, values: readonly string[]) => (values.includes(params.get(name) ?? '') ? params.get(name)! : '');
  const instant = (name: string) => (isInstant(params.get(name)) ? utcIsoToLocal(params.get(name)!) : '');
  const [locations, setLocations] = useState<Location[]>([]);
  const [locationId, setLocationId] = useState(params.get('location') ?? '');
  const [vehicleClass, setVehicleClass] = useState(known('class', CLASSES));
  const [minSeats, setMinSeats] = useState(known('seats', SEATS));
  const [transmission, setTransmission] = useState(known('transmission', TRANSMISSIONS));
  const [sort, setSort] = useState(known('sort', SORTS));
  const [ownerType, setOwnerType] = useState(known('owner', OWNERS));
  const [vehicles, setVehicles] = useState<Vehicle[] | null>(null);
  const [offers, setOffers] = useState<Offer[]>([]);
  const [failed, setFailed] = useState('');
  const [pickup, setPickup] = useState(instant('pickupAt'));
  const [ret, setRet] = useState(instant('returnAt'));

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
    const q = new URLSearchParams();
    const all = { location: locationId, class: vehicleClass, seats: minSeats, transmission, sort, owner: ownerType, pickupAt, returnAt };
    for (const [name, value] of Object.entries(all)) if (value) q.set(name, value);
    const hash = q.size ? `#/?${q}` : '#/';
    // replaceState: no history entry per keystroke, and no hashchange, which would start the page again
    if ((window.location.hash || '#/') !== hash) window.history.replaceState(null, '', hash);
  }, [locationId, vehicleClass, minSeats, transmission, sort, ownerType, pickupAt, returnAt]);

  useEffect(() => {
    if (dateError !== null) return; // nothing to request; the list below is hidden
    let current = true; // a newer filter change makes this response stale
    setFailed('');
    gql<{ vehicles: Vehicle[] }>(VEHICLES_QUERY, {
      locationId: locationId || null,
      vehicleClass: vehicleClass || null,
      pickupAt: dates.pickupAt,
      returnAt: dates.returnAt,
      minSeats: minSeats ? Number(minSeats) : null,
      transmission: transmission || null,
      sort: sort || null,
      ownerType: ownerType || null,
    }, ['rating', 'reviewCount']) // booking answers these two: without it the vehicles are shown as "New"
      .then((d) => current && setVehicles(d.vehicles)) // previous list stays on screen while refetching
      .catch((e) => current && setFailed(failureText(e, 'Could not load vehicles. Please try again.')));
    return () => {
      current = false;
    };
  }, [locationId, vehicleClass, minSeats, transmission, sort, ownerType, dates.pickupAt, dates.returnAt, dateError]);

  // Booking by class needs a location and both times. An extra: when it fails, the vehicles below still work.
  useEffect(() => {
    setOffers([]);
    if (!locationId || !dates.pickupAt || !dates.returnAt) return;
    let current = true;
    gql<{ classOffers: Offer[] }>(OFFERS_QUERY, { l: locationId, p: dates.pickupAt, r: dates.returnAt })
      .then((d) => current && setOffers(d.classOffers))
      .catch(() => undefined);
    return () => {
      current = false;
    };
  }, [locationId, dates.pickupAt, dates.returnAt]);

  // A class promises neither seats nor a transmission (Staff may hand over any vehicle of it), so with such a filter none is offered.
  // P9: a class is the company's, so neither is offered among the hosts' vehicles.
  const fittingOffers = minSeats || transmission || ownerType === 'HOST' ? [] : offers.filter((o) => !vehicleClass || o.vehicleClass === vehicleClass);

  const classHash = (c: string) =>
    `#/classes/${encodeURIComponent(locationId)}/${c}?${new URLSearchParams({ pickupAt: dates.pickupAt ?? '', returnAt: dates.returnAt ?? '' })}`;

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
            <span>Seats</span>
            <select data-testid="seats-select" value={minSeats} onChange={(e) => setMinSeats(e.target.value)}>
              <option value="">Any</option>
              {SEATS.map((n) => (
                <option key={n} value={n}>{`${n} or more`}</option>
              ))}
            </select>
          </label>
          <label>
            <span>Transmission</span>
            <select data-testid="transmission-select" value={transmission} onChange={(e) => setTransmission(e.target.value)}>
              <option value="">Any</option>
              {TRANSMISSIONS.map((t) => (
                <option key={t} value={t}>{formatTransmission(t)}</option>
              ))}
            </select>
          </label>
          <label>
            <span>Sort by</span>
            <select data-testid="sort-select" value={sort} onChange={(e) => setSort(e.target.value)}>
              <option value="">Default</option>
              <option value="PRICE_ASC">Price: low to high</option>
              <option value="PRICE_DESC">Price: high to low</option>
            </select>
          </label>
          <label>
            <span>Owner</span>
            <select data-testid="owner-filter" value={ownerType} onChange={(e) => setOwnerType(e.target.value)}>
              <option value="">All</option>
              <option value="COMPANY">Company</option>
              <option value="HOST">Hosts</option>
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

        {fittingOffers.length > 0 && (
          <section aria-label="Book a class">
            <h2 className="section">Book a class, we choose the vehicle</h2>
            <ul className="offers">
              {fittingOffers.map((o) => (
                <li key={o.vehicleClass}>
                  <a className="offer" data-testid="class-offer" href={classHash(o.vehicleClass)}>
                    <strong data-testid="class-offer-name">{formatClass(o.vehicleClass)}</strong>
                    <span className="meta" data-testid="class-offer-example">{`${o.example.make} ${o.example.model} or similar`}</span>
                    <span className="rate" data-testid="class-offer-rate">{formatRate(o.dailyRateCents)}</span>
                  </a>
                </li>
              ))}
            </ul>
          </section>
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
                  <p className="meta" data-testid="vehicle-owner">
                    {v.ownerType === 'HOST' ? `Hosted by ${v.owner?.displayName ?? 'a host'}` : 'Sequoia Drive'}
                  </p>
                  <p className="meta">★ <span data-testid="vehicle-rating">{formatRating(v.rating, v.reviewCount)}</span></p>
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
