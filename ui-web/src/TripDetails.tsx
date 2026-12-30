import { useEffect, useState } from 'react';
import PriceLines from './PriceLines';
import { formatInstant, formatMoney } from './format';
import { failureText, gql } from './graphql';
import { paymentName, type LineItem, type RentalOption } from './price';

interface Ledger {
  paymentPending: boolean;
  payments: { kind: string; amountCents: number; at: string }[] | null; // null: payment-service does not answer
}
const PAYMENTS = `query Payments($c: String!) { reservation(confirmationCode: $c) { paymentPending payments { kind amountCents at } } }`;

/** Every line of a trip's price, and every step of its payment. The steps are asked for only when this is open. */
export default function TripDetails({ code, items, options }: { code: string; items: LineItem[]; options: RentalOption[] }) {
  const [ledger, setLedger] = useState<Ledger | null>(null);
  const [problem, setProblem] = useState('');

  useEffect(() => {
    let current = true;
    gql<{ reservation: Ledger }>(PAYMENTS, { c: code })
      .then((d) => current && setLedger(d.reservation))
      .catch((e) => current && setProblem(failureText(e, 'Could not load the payment.')));
    return () => {
      current = false;
    };
  }, [code]);

  return (
    <div className="trip-price quote">
      <dl><PriceLines items={items} options={options} testid="trip-item" /></dl>
      <strong>Payment</strong>
      {problem && <p className="trip-error" role="alert">{problem}</p>}
      {ledger && !ledger.payments && <p className="meta">The payment steps cannot be shown right now.</p>}
      {ledger?.payments?.length === 0 && <p className="meta">No payment yet.</p>}
      <ul>
        {ledger?.payments?.map((p, i) => (
          <li key={i}>
            <span data-testid="trip-payment-name">{paymentName(p.kind)}</span> <strong data-testid="trip-payment-amount">{formatMoney(p.amountCents)}</strong>{' '}
            <span className="meta" data-testid="trip-payment-time">{formatInstant(p.at)}</span>
          </li>
        ))}
      </ul>
      {ledger?.paymentPending && <p className="meta">The last step is on its way to the bank.</p>}
    </div>
  );
}
