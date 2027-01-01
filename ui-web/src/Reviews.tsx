import { useState } from 'react';
import { canReview, reviewTextFits, reviewWaits } from './format';
import { ApiError, failureText, gql } from './graphql';

/** P10: a public review, as the contract gives it. */
export interface ReviewShown {
  id: string;
  authorRole: string;
  author: { displayName: string | null };
  stars: number;
  text: string | null;
  createdAt: string;
}

export const REVIEW_FIELDS = 'id authorRole author { displayName } stars text createdAt';
/** What a trip or a host's reservation reads for its reviews. */
export const TRIP_REVIEW_FIELDS = `returnedAt myReview { id public } reviews { ${REVIEW_FIELDS} }`;

const SUBMIT = 'mutation Review($c: String!, $s: Int!, $t: String) { submitReview(confirmationCode: $c, stars: $s, text: $t) { id public } }';

const ERROR_TEXT: Record<string, string> = {
  INVALID_REVIEW: 'Choose 1 to 5 stars; the text can have up to 1000 characters.',
  CANNOT_REVIEW: 'This trip can no longer be reviewed.',
  ALREADY_REVIEWED: 'You have already reviewed this trip.',
};

export function ReviewList({ reviews }: { reviews: ReviewShown[] }) {
  if (reviews.length === 0) return null;
  return (
    <ul className="reviews">
      {reviews.map((r) => (
        <li key={r.id} className="review" data-testid="review">
          <span className="stars" data-testid="review-stars-shown">{`★ ${r.stars}`}</span>{' '}
          <span className="meta" data-testid="review-author">{r.author.displayName ?? 'Someone'}</span>
          {r.text && <p data-testid="review-text-shown">{r.text}</p>}
        </li>
      ))}
    </ul>
  );
}

interface Props {
  code: string;
  status: string;
  returnedAt: string | null;
  mine: { id: string; public: boolean } | null;
  reviews: ReviewShown[];
  now: Date;
  /** After a review is saved: read the reservation again (the other side's review may be public now). */
  onSaved: () => void;
}

/** P10, on a trip (the customer) or a host's reservation: the form, the waiting text, and the public reviews of both sides. */
export default function TripReviews({ code, status, returnedAt, mine, reviews, now, onSaved }: Props) {
  const [stars, setStars] = useState('');
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<{ id: string; public: boolean } | null>(null);
  const written = mine ?? saved;

  async function submit() {
    if (!stars) {
      setError('Choose 1 to 5 stars.');
      return;
    }
    if (!reviewTextFits(text)) { // the contract counts code points; a native maxLength would count UTF-16 units (PR #16 finding 1)
      setError(ERROR_TEXT.INVALID_REVIEW);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const d = await gql<{ submitReview: { id: string; public: boolean } }>(SUBMIT, { c: code, s: Number(stars), t: text.trim() ? text : null });
      setSaved(d.submitReview);
      onSaved();
    } catch (e) {
      setError(failureText(e, ERROR_TEXT[(e as ApiError).code ?? ''] ?? 'Could not save the review. Please try again.'));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="trip-reviews">
      {canReview(status, returnedAt, written !== null, now) && (
        <div className="review-form">
          <label>
            Stars
            <select data-testid="review-stars" value={stars} onChange={(e) => setStars(e.target.value)}>
              <option value="">Choose</option>
              {[5, 4, 3, 2, 1].map((n) => (
                <option key={n} value={String(n)}>{`${n} ★`}</option>
              ))}
            </select>
          </label>
          <label>
            Review
            <textarea data-testid="review-text" rows={2} value={text} onChange={(e) => setText(e.target.value)} />
          </label>
          <button type="button" className="primary" data-testid="review-submit" disabled={busy} onClick={submit}>Submit review</button>
        </div>
      )}
      {written && !written.public && !reviews.some((r) => r.id === written.id) && (reviewWaits(returnedAt, reviews.length > 0, now)
        ? <p className="meta" data-testid="review-waiting">Your review is shown once the other side writes theirs.</p>
        : <p className="meta" data-testid="review-not-shown">Your review is not shown.</p>
      )}
      {error && <p className="trip-error" role="alert">{error}</p>}
      <ReviewList reviews={reviews} />
    </div>
  );
}
