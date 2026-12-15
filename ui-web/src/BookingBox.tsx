import { useState } from 'react';
import { dateErrorText, formatDays, formatMoney, formatRange, formatStatus } from './format';
import { getToken, loginHash, useSession } from './auth';
import { ApiError, failureText } from './graphql';

export interface Quote {
  days: number;
  subtotalCents: number;
  taxCents: number;
  totalCents: number;
}
export interface Reservation {
  confirmationCode: string;
  status: string;
  totalCents: number;
}
interface Props {
  pickupAt: string;
  returnAt: string;
  quote: Quote;
  reserve: () => Promise<Reservation>;
  /** What a lost race means here, by error code. */
  taken: Record<string, string>;
}

/** The price, the Reserve button and the confirmation: the same for one vehicle and for a class. */
export default function BookingBox({ pickupAt, returnAt, quote, reserve, taken }: Props) {
  const { token, email } = useSession();
  const identityUnknown = !!token && !email; // a token whose owner the server has not confirmed yet
  const [reserving, setReserving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [licenseExpired, setLicenseExpired] = useState(false);
  const [done, setDone] = useState<Reservation | null>(null);
  const range = formatRange(pickupAt, returnAt);

  async function go() {
    if (!getToken()) {
      window.location.replace(loginHash(window.location.hash)); // sign in first; signing in does not book. Replace, so one Back after signing in leaves the vehicle
      return;
    }
    setReserving(true);
    setError(null);
    setLicenseExpired(false);
    try {
      setDone(await reserve());
    } catch (e) {
      const code = (e as ApiError).code;
      setLicenseExpired(code === 'LICENSE_EXPIRED');
      setError(
        failureText(e, '') ||
          (code && taken[code]) ||
          (code === 'LICENSE_EXPIRED'
            ? 'Your driving license expires before the pickup date.'
            : dateErrorText(code, pickupAt, returnAt) ?? 'Could not complete the reservation. Please try again.'),
      );
    } finally {
      setReserving(false);
    }
  }

  if (done)
    return (
      <div className="confirmation">
        <h3>Reservation confirmed</h3>
        <p>
          Confirmation code: <strong data-testid="confirmation-code">{done.confirmationCode}</strong>
        </p>
        <p data-testid="confirmation-dates">{range}</p>
        <p>
          Status: <span data-testid="confirmation-status">{formatStatus(done.status)}</span>
        </p>
        <p>
          Total: <strong data-testid="confirmation-total">{formatMoney(done.totalCents)}</strong>
        </p>
        <a href="#/trips">See my trips</a>
      </div>
    );
  return (
    <>
      <p className="meta" data-testid="detail-dates">{range}</p>
      <div className="quote">
        <dl>
          <dt>Rental length</dt>
          <dd data-testid="quote-days">{formatDays(quote.days)}</dd>
          <dt>Subtotal</dt>
          <dd data-testid="quote-subtotal">{formatMoney(quote.subtotalCents)}</dd>
          <dt>Tax</dt>
          <dd data-testid="quote-tax">{formatMoney(quote.taxCents)}</dd>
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
        <button type="button" className="primary" data-testid="reserve-button" disabled={reserving || identityUnknown} onClick={go}>
          Reserve
        </button>
      </div>
    </>
  );
}
