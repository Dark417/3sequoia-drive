import { useEffect, useState } from 'react';
import BookingBox, { QUOTE_FIELDS, type Booking, type Extras, type Quote, type Reservation } from './BookingBox';
import { CLASSES, dateErrorText, formatAddress, formatClass, formatLocation, formatRate, isInstant } from './format';
import { ApiError, failureText, gql } from './graphql';

interface ClassQuote extends Quote {
  dailyRateCents: number;
  vehicle: { make: string; model: string; location: { code: string; name: string; city: string; state: string; openingHours: string | null } };
}

const ARGS = '$l: ID!, $c: VehicleClass!, $p: DateTime!, $r: DateTime!, $o: [OptionInput!], $d: ID';
const PASS = 'locationId: $l, vehicleClass: $c, pickupAt: $p, returnAt: $r, options: $o, dropoffLocationId: $d';
const QUOTE = `query ClassQuote(${ARGS}) { quoteClass(${PASS}) {
  ${QUOTE_FIELDS} dailyRateCents vehicle { make model location { code name city state openingHours } } } }`;
const PRICE = `query ClassPrice(${ARGS}) { quoteClass(${PASS}) { ${QUOTE_FIELDS} } }`;
const RESERVE = `mutation ReserveClass(${ARGS}, $m: PaymentMethod, $t: Int) { createClassReservation(${PASS}, paymentMethod: $m, expectedTotalCents: $t) {
  confirmationCode status totalCents } }`;
const TAKEN = { CLASS_UNAVAILABLE: 'The last vehicle of this class was just booked for these dates.' };

/** Book "a Midsize at DFW": `#/classes/<location id>/<class>?pickupAt&returnAt`. Which vehicle it is, Staff decide at pick-up. */
export default function ClassPage({ locationId, vehicleClass, pickupAt, returnAt }: { locationId: string; vehicleClass: string; pickupAt: string | null; returnAt: string | null }) {
  const valid = isInstant(pickupAt) && isInstant(returnAt) && (CLASSES as readonly string[]).includes(vehicleClass);
  const [quote, setQuote] = useState<ClassQuote | null>(null);
  const [loads, setLoads] = useState(0); // other dates or another class: the booking starts again
  const [problem, setProblem] = useState(valid ? '' : 'This page needs a class and valid dates. Go back and choose them again.');
  const variables = { l: locationId, c: vehicleClass, p: pickupAt, r: returnAt };

  useEffect(() => {
    if (!valid) return;
    let current = true;
    gql<{ quoteClass: ClassQuote }>(QUOTE, variables)
      .then((d) => {
        if (!current) return;
        setQuote(d.quoteClass);
        setLoads((n) => n + 1);
      })
      .catch((e: ApiError) => {
        if (!current) return;
        setProblem(
          failureText(e, '') ||
            (e.code === 'CLASS_UNAVAILABLE' && 'No vehicle of this class is free here for these dates.') ||
            dateErrorText(e.code, pickupAt!, returnAt!) ||
            'Could not load this class. Please try again.',
        );
      });
    return () => {
      current = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [valid, locationId, vehicleClass, pickupAt, returnAt]);

  const back = <a href="#/" className="back">Back to all vehicles</a>;
  if (problem)
    return (
      <>
        {back}
        <p className="notice error" data-testid="detail-error" role="alert">{problem}</p>
      </>
    );
  if (!quote) return <p className="notice">Loading…</p>;
  const { vehicle } = quote;
  return (
    <>
      {back}
      <section className="detail">
        <h2 data-testid="class-name">{formatClass(vehicleClass)}</h2>
        <p className="meta" data-testid="class-example">{`${vehicle.make} ${vehicle.model} or similar`}</p>
        <p className="meta" data-testid="detail-location">{formatLocation(vehicle.location)}</p>
        <p className="meta" data-testid="detail-address">{formatAddress(vehicle.location)}</p>
        {vehicle.location.openingHours && <p className="meta" data-testid="detail-hours">{`Open: ${vehicle.location.openingHours}`}</p>}
        <p className="rate">{formatRate(quote.dailyRateCents)}</p>
        <BookingBox
          key={loads}
          pickupAt={pickupAt!}
          returnAt={returnAt!}
          quote={quote}
          taken={TAKEN}
          oneWayTaken="No vehicle of this class can be returned to another location for these dates. Choose another drop-off location."
          price={async (extras: Extras) => (await gql<{ quoteClass: Quote }>(PRICE, { ...variables, ...extras })).quoteClass}
          reserve={async (booking: Booking) => (await gql<{ createClassReservation: Reservation }>(RESERVE, { ...variables, ...booking })).createClassReservation}
        />
      </section>
    </>
  );
}
