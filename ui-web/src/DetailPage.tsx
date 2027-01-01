import { useEffect, useState } from 'react';
import BookingBox, { QUOTE_FIELDS, type Booking, type Extras, type Quote, type Reservation } from './BookingBox';
import { formatAddress, dateErrorText, formatClass, formatLocation, formatRate, formatRating, formatSpecs, isInstant } from './format';
import { REVIEW_FIELDS, ReviewList, type ReviewShown } from './Reviews';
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
  location: { id: string; code: string; name: string; city: string; state: string; openingHours: string | null };
  rating: number | null; // P10: null when booking cannot answer or there is no public review
  reviewCount: number | null;
  reviews: ReviewShown[] | null;
}
const VEHICLE = `id make model year vehicleClass seats transmission dailyRateCents location { id code name city state openingHours }
  rating reviewCount reviews { ${REVIEW_FIELDS} }`;
const FROM_BOOKING = ['rating', 'reviewCount', 'reviews']; // without booking the page opens, with no rating and no reviews
const DETAIL_QUERY = `query Detail($id: ID!) { vehicle(id: $id) { ${VEHICLE} } }`;
const DETAIL_QUOTE_QUERY = `query DetailQuote($id: ID!, $p: DateTime!, $r: DateTime!) {
  vehicle(id: $id) { ${VEHICLE} }
  quote(vehicleId: $id, pickupAt: $p, returnAt: $r) { ${QUOTE_FIELDS} }
}`;
const ARGS = '$id: ID!, $p: DateTime!, $r: DateTime!, $o: [OptionInput!], $d: ID';
const PASS = 'vehicleId: $id, pickupAt: $p, returnAt: $r, options: $o, dropoffLocationId: $d';
const PRICE = `query Price(${ARGS}) { quote(${PASS}) { ${QUOTE_FIELDS} } }`;
const RESERVE = `mutation Reserve(${ARGS}, $m: PaymentMethod, $t: Int) {
  createReservation(${PASS}, paymentMethod: $m, expectedTotalCents: $t) { confirmationCode status totalCents expiresAt }
}`;

const CODE_TEXT: Record<string, string> = {
  VEHICLE_NOT_FOUND: 'Vehicle not found.',
};

export default function DetailPage({ id, pickupAt, returnAt }: { id: string; pickupAt: string | null; returnAt: string | null }) {
  const hasDates = !!pickupAt && !!returnAt;
  const badDates = (!!pickupAt || !!returnAt) && !(isInstant(pickupAt) && isInstant(returnAt));
  const [vehicle, setVehicle] = useState<Vehicle | null | undefined>(undefined); // undefined = loading
  const [quote, setQuote] = useState<Quote | null>(null);
  const [loads, setLoads] = useState(0); // other dates or another vehicle: the booking starts again
  const [problem, setProblem] = useState<string | null>(null);

  useEffect(() => {
    if (badDates) return;
    let current = true;
    const request = hasDates
      ? gql<{ vehicle: Vehicle | null; quote: Quote }>(DETAIL_QUOTE_QUERY, { id, p: pickupAt, r: returnAt }, FROM_BOOKING)
      : gql<{ vehicle: Vehicle | null; quote?: Quote }>(DETAIL_QUERY, { id }, FROM_BOOKING);
    request
      .then((d) => {
        if (!current) return;
        setVehicle(d.vehicle);
        setQuote(d.quote ?? null);
        setLoads((n) => n + 1);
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
        <p className="meta">★ <span data-testid="vehicle-rating">{formatRating(vehicle.rating, vehicle.reviewCount)}</span></p>
        <p className="meta" data-testid="detail-location">{formatLocation(vehicle.location)}</p>
        <p className="meta" data-testid="detail-address">{formatAddress(vehicle.location)}</p>
        {vehicle.location.openingHours && <p className="meta" data-testid="detail-hours">{`Open: ${vehicle.location.openingHours}`}</p>}
        <p className="rate">{formatRate(vehicle.dailyRateCents)}</p>
        {!hasDates ? (
          <p className="notice" data-testid="quote-hint">Choose pickup and return times to see the price.</p>
        ) : quote ? (
          <BookingBox
            key={loads}
            pickupAt={pickupAt!}
            returnAt={returnAt!}
            quote={quote}
            taken={{ VEHICLE_UNAVAILABLE: 'This vehicle was just booked for these dates.' }}
            oneWayTaken="This vehicle cannot be returned to another location: it is booked or needed here later. Choose another drop-off location."
            price={async (extras: Extras) => (await gql<{ quote: Quote }>(PRICE, { id, p: pickupAt, r: returnAt, ...extras })).quote}
            reserve={async (booking: Booking) => (await gql<{ createReservation: Reservation }>(RESERVE, { id, p: pickupAt, r: returnAt, ...booking })).createReservation}
          />
        ) : null}
        <ReviewList reviews={vehicle.reviews ?? []} />
      </section>
    </>
  );
}
