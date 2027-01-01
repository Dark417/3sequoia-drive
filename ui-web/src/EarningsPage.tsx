import { useEffect, useState } from 'react';
import { formatInstant, formatMoney, monthOf, monthSums } from './format';
import { failureText, gql } from './graphql';

interface Earning {
  reservation: { confirmationCode: string };
  returnedAt: string;
  baseCents: number;
  platformFeeCents: number;
  earningCents: number;
}

const EARNINGS = '{ hostEarnings { reservation { confirmationCode } returnedAt baseCents platformFeeCents earningCents } }';

/** P10: a host's earnings as the ledger fixed them at each return (cards D2, D3): one row per trip, newest first, the sum per month. */
export default function EarningsPage() {
  const [rows, setRows] = useState<Earning[] | null>(null);
  const [error, setError] = useState('');

  useEffect(() => {
    let current = true;
    gql<{ hostEarnings: Earning[] }>(EARNINGS)
      .then((d) => current && setRows(d.hostEarnings))
      .catch((e) => current && setError(failureText(e, 'Could not load your earnings. Please try again.')));
    return () => {
      current = false;
    };
  }, []);

  if (error) return <p className="notice error" role="alert">{error}</p>;
  if (!rows) return <p className="notice">Loading earnings…</p>;
  const total = rows.reduce((sum, r) => sum + r.earningCents, 0);
  return (
    <>
      <h2>Earnings</h2>
      <p>Total <strong data-testid="earning-total">{formatMoney(total)}</strong></p>
      {rows.length === 0 && <p className="notice" data-testid="earnings-empty">No returned trips on your vehicles yet.</p>}
      {monthSums(rows.map((r) => ({ at: r.returnedAt, cents: r.earningCents }))).map((m) => (
        <section key={m.month}>
          <h3>{`${m.month}: ${formatMoney(m.cents)}`}</h3>
          <ul className="trips">
            {rows.filter((r) => monthOf(r.returnedAt) === m.month).map((r) => (
              <li key={r.reservation.confirmationCode} className="trip" data-testid="earning-row">
                <div>
                  <strong>{r.reservation.confirmationCode}</strong>
                  <p className="meta">{`Returned ${formatInstant(r.returnedAt)}`}</p>
                </div>
                <div className="trip-side">
                  <span>Rent <span data-testid="earning-base">{formatMoney(r.baseCents)}</span></span>
                  <span className="meta">Fee <span data-testid="earning-fee">{formatMoney(r.platformFeeCents)}</span></span>
                  <strong>You earn <span data-testid="earning-net">{formatMoney(r.earningCents)}</span></strong>
                </div>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </>
  );
}
