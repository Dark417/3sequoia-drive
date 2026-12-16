import { useState } from 'react';
import { changeErrorText, formatMoney, localToUtcIso, utcIsoToLocal } from './format';
import { ApiError, failureText, gql } from './graphql';
import { LINE_ITEMS, type LineItem } from './price';

export interface Dates {
  pickupAt: string;
  returnAt: string;
  totalCents: number;
  lineItems: LineItem[];
}

const ARGS = '$c: String!, $p: DateTime!, $r: DateTime!';
const QUOTE = `query QuoteChange(${ARGS}) { quoteChange(confirmationCode: $c, pickupAt: $p, returnAt: $r) { totalCents } }`;
const CHANGE = `mutation ChangeDates(${ARGS}, $t: Int) { changeReservationDates(confirmationCode: $c, pickupAt: $p, returnAt: $r, expectedTotalCents: $t) {
  pickupAt returnAt totalCents ${LINE_ITEMS} } }`;

/**
 * What a field stands for. One that still shows the trip's own time is that very instant: the text has no seconds, and an hour that
 * the clock change repeats has two.
 */
function toInstant(text: string, own: string): string | null {
  return text === utcIsoToLocal(own) ? own : localToUtcIso(text);
}

/** Other dates for a trip: choose them, see the old and the new price, then confirm. Until then nothing changes. */
export default function ChangeDates({ code, trip, onChanged }: { code: string; trip: Dates; onChanged: (dates: Dates) => void }) {
  const [pickup, setPickup] = useState(utcIsoToLocal(trip.pickupAt));
  const [ret, setRet] = useState(utcIsoToLocal(trip.returnAt));
  const [newTotal, setNewTotal] = useState<number | null>(null); // of exactly the dates in the two fields
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const p = toInstant(pickup, trip.pickupAt);
  const r = toInstant(ret, trip.returnAt);

  function edit(set: (value: string) => void, value: string) {
    set(value);
    setNewTotal(null);
    setError(null);
  }

  async function attempt(work: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await work();
    } catch (e) {
      const { code: problem, extensions } = e as ApiError;
      if (problem === 'PRICE_CHANGED') setNewTotal(extensions?.totalCents as number); // the next click accepts it
      setError(failureText(e, changeErrorText((e as ApiError).code, p!, r!)));
    } finally {
      setBusy(false);
    }
  }

  const check = () =>
    attempt(async () => setNewTotal((await gql<{ quoteChange: { totalCents: number } }>(QUOTE, { c: code, p, r })).quoteChange.totalCents));
  const confirm = () =>
    attempt(async () => onChanged((await gql<{ changeReservationDates: Dates }>(CHANGE, { c: code, p, r, t: newTotal })).changeReservationDates));

  return (
    <div className="change">
      <label>
        Pickup
        <input type="datetime-local" data-testid="change-pickup" value={pickup} disabled={busy} onChange={(e) => edit(setPickup, e.target.value)} />
      </label>
      <label>
        Return
        <input type="datetime-local" data-testid="change-return" value={ret} disabled={busy} onChange={(e) => edit(setRet, e.target.value)} />
      </label>
      <button type="button" className="secondary" data-testid="change-check" disabled={busy || !p || !r} onClick={check}>See new price</button>
      {newTotal !== null && (
        <>
          <p className="meta">
            Now <span data-testid="change-old-total">{formatMoney(trip.totalCents)}</span>, new total <strong data-testid="change-new-total">{formatMoney(newTotal)}</strong>
          </p>
          <button type="button" className="primary" data-testid="change-confirm" disabled={busy} onClick={confirm}>Confirm new dates</button>
        </>
      )}
      {error && <p className="trip-error" data-testid="change-error" role="alert">{error}</p>}
    </div>
  );
}
