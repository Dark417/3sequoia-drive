import { useEffect, useRef, useState } from 'react';
import PriceLines from './PriceLines';
import { dateErrorText, formatDays, formatInstant, formatLocation, formatMoney, formatRange, formatRate, formatStatus } from './format';
import { getToken, loginHash, useSession } from './auth';
import { ApiError, failureText, gql } from './graphql';
import { CARDS, LINE_ITEMS, RENTAL_OPTIONS, priceErrorText, type LineItem, type RentalOption } from './price';

export interface Quote {
  days: number;
  totalCents: number;
  lineItems: LineItem[];
  pickupLocation: { id: string };
}
export const QUOTE_FIELDS = `days totalCents ${LINE_ITEMS} pickupLocation { id }`;

export interface Reservation {
  confirmationCode: string;
  status: string;
  totalCents: number;
  expiresAt?: string | null; // P9: a request waits for the host until then
}
/** What the customer adds, as variables of a quote: `$o: [OptionInput!], $d: ID`. */
export interface Extras {
  o: { code: string; quantity: number }[];
  d: string | null;
}
/** And of a booking: `$m: PaymentMethod, $t: Int` too. */
export interface Booking extends Extras {
  m: string;
  t: number;
}
interface Props {
  pickupAt: string;
  returnAt: string;
  /** The price without extras. */
  quote: Quote;
  price: (extras: Extras) => Promise<Quote>;
  reserve: (booking: Booking) => Promise<Reservation>;
  /** What a lost race means here, by error code. */
  taken: Record<string, string>;
  /** The same when the vehicle comes back somewhere else. */
  oneWayTaken: string;
}
interface Offer {
  locations: { id: string; code: string; name: string }[];
  rentalOptions: RentalOption[];
}

/** The extras, the price, the Reserve button and the confirmation: the same for one vehicle and for a class. */
export default function BookingBox({ pickupAt, returnAt, quote: plain, price, reserve, taken, oneWayTaken }: Props) {
  const { token, email } = useSession();
  const identityUnknown = !!token && !email; // a token whose owner the server has not confirmed yet
  const [offer, setOffer] = useState<Offer>({ locations: [], rentalOptions: [] });
  const [quote, setQuote] = useState(plain);
  const [quotedFor, setQuotedFor] = useState(JSON.stringify({ o: [], d: null })); // the extras `quote` is the price of (PR #14 round 2, finding 2)
  const [chosen, setChosen] = useState<Record<string, number>>({}); // option code to quantity
  const [dropoff, setDropoff] = useState(''); // '' = where it is picked up
  const [card, setCard] = useState(CARDS[0].method);
  const [pricing, setPricing] = useState(false);
  const [reserving, setReserving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [licenseExpired, setLicenseExpired] = useState(false);
  const [done, setDone] = useState<Reservation | null>(null);
  const asked = useRef(0); // only the answer to the latest question counts
  const range = formatRange(pickupAt, returnAt);

  useEffect(() => {
    let current = true;
    gql<Offer>(`query Extras { locations { id code name } ${RENTAL_OPTIONS} }`)
      .then((d) => current && setOffer(d))
      .catch((e) => current && setError(failureText(e, 'Could not load the options. Reload the page to add some.')));
    return () => {
      current = false;
    };
  }, []);

  const extras = (options: Record<string, number>, to: string): Extras => ({
    o: Object.entries(options).filter(([, quantity]) => quantity > 0).map(([code, quantity]) => ({ code, quantity })),
    d: to || null,
  });

  function errorText(e: unknown, to: string, fallback: string): string {
    const { code, extensions } = e as ApiError;
    return (
      failureText(e, '') ||
      (code && taken[code] && (to ? oneWayTaken : taken[code])) ||
      priceErrorText(code, extensions?.totalCents) ||
      (code === 'LICENSE_EXPIRED' && 'Your driving license expires before the pickup date.') ||
      dateErrorText(code, pickupAt, returnAt) ||
      fallback
    );
  }

  async function ask(options: Record<string, number>, to: string) {
    const question = ++asked.current;
    setPricing(true);
    setError(null);
    setLicenseExpired(false);
    try {
      const wanted = extras(options, to);
      const answer = await price(wanted);
      if (question === asked.current) {
        setQuote(answer);
        setQuotedFor(JSON.stringify(wanted));
      }
    } catch (e) {
      if (question === asked.current) setError(errorText(e, to, 'Could not load the price. Please try again.'));
    } finally {
      if (question === asked.current) setPricing(false);
    }
  }

  function choose(code: string, quantity: number) {
    const next = { ...chosen, [code]: quantity };
    setChosen(next);
    void ask(next, dropoff);
  }

  async function go() {
    if (!getToken()) {
      window.location.replace(loginHash(window.location.hash)); // sign in first; signing in does not book. Replace, so one Back after signing in leaves the vehicle
      return;
    }
    setReserving(true);
    setError(null);
    setLicenseExpired(false);
    try {
      setDone(await reserve({ ...extras(chosen, dropoff), m: card, t: quote.totalCents }));
    } catch (e) {
      const code = (e as ApiError).code;
      if (code === 'PRICE_CHANGED') await ask(chosen, dropoff); // show the new price; the next click accepts it
      setLicenseExpired(code === 'LICENSE_EXPIRED');
      setError(errorText(e, dropoff, 'Could not complete the reservation. Please try again.'));
    } finally {
      setReserving(false);
    }
  }

  if (done)
    return (
      <div className="confirmation">
        <h3>{done.status === 'PENDING' ? 'Request sent' : 'Reservation confirmed'}</h3>
        <p>
          Confirmation code: <strong data-testid="confirmation-code">{done.confirmationCode}</strong>
        </p>
        <p data-testid="confirmation-dates">{range}</p>
        <p>
          Status: <span data-testid="confirmation-status">{done.status === 'PENDING' ? 'Waiting for the host' : formatStatus(done.status)}</span>
        </p>
        {done.status === 'PENDING' && done.expiresAt && (
          <p>
            The host answers by <span data-testid="confirmation-expires">{formatInstant(done.expiresAt)}</span>
          </p>
        )}
        <p>
          Total: <strong data-testid="confirmation-total">{formatMoney(done.totalCents)}</strong>
        </p>
        <a href="#/trips">See my trips</a>
      </div>
    );
  return (
    <>
      <p className="meta" data-testid="detail-dates">{range}</p>
      <div className="extras">
        {offer.rentalOptions.map((o) => (
          <label key={o.code}>
            {`${o.name}, ${formatRate(o.dailyPriceCents)}`}
            <select data-testid={`option-${o.code}`} value={chosen[o.code] ?? 0} disabled={reserving} onChange={(e) => choose(o.code, Number(e.target.value))}>
              {Array.from({ length: o.maxQuantity + 1 }, (_, n) => <option key={n} value={n}>{n || 'None'}</option>)}
            </select>
          </label>
        ))}
        <label>
          Drop-off location
          <select data-testid="dropoff-select" value={dropoff} disabled={reserving} onChange={(e) => { setDropoff(e.target.value); void ask(chosen, e.target.value); }}>
            <option value="">Same as pickup</option>
            {offer.locations.filter((l) => l.id !== quote.pickupLocation.id).map((l) => <option key={l.id} value={l.id}>{formatLocation(l)}</option>)}
          </select>
        </label>
        <label>
          Payment
          <select data-testid="payment-method" value={card} disabled={reserving} onChange={(e) => { setCard(e.target.value); setError(null); }}>
            {CARDS.map((c) => <option key={c.method} value={c.method}>{c.name}</option>)}
          </select>
        </label>
      </div>
      <div className="quote">
        <dl aria-busy={pricing}>
          <dt>Rental length</dt>
          <dd data-testid="quote-days">{formatDays(quote.days)}</dd>
          <PriceLines items={quote.lineItems} options={offer.rentalOptions} testid="quote-item"
            amount={({ kind }, text) => (kind === 'RENTAL' ? <span data-testid="quote-subtotal">{text}</span> : kind === 'TAX' ? <span data-testid="quote-tax">{text}</span> : text)} />
          <dt>Total</dt>
          <dd data-testid="quote-total">{formatMoney(quote.totalCents)}</dd>
        </dl>
        {error && (
          <p className="notice error" data-testid="reserve-error" role="alert">
            {error}
            {licenseExpired && (
              <> <a href="#/account" data-testid="reserve-license-link">Update your license</a></>
            )}
          </p>
        )}
        <button type="button" className="primary" data-testid="reserve-button" disabled={reserving || pricing || identityUnknown || quotedFor !== JSON.stringify(extras(chosen, dropoff))} onClick={go}>
          Reserve
        </button>
      </div>
    </>
  );
}
