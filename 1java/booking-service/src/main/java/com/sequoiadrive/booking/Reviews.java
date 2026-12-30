package com.sequoiadrive.booking;

import com.sequoiadrive.common.BusinessException;
import com.sequoiadrive.common.Ids;
import jakarta.persistence.EntityManager;
import java.time.Duration;
import java.time.Instant;
import java.util.Collection;
import java.util.List;
import java.util.stream.Collectors;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

/**
 * P10 reviews: the only reader and writer of the reviews table, the rules of writing one and the one rule of "public"
 * (contracts/graphql/booking.graphqls, cards D1, D4, D5). Same rules as 2python's reviews.py and submit_review / hide_review.
 */
@Service
public class Reviews {
    /** Cards D1 and D5: a lone review is public, and no more can be written, 14 days after the return. */
    static final Duration WINDOW = Duration.ofDays(14);
    static final int MAX_TEXT = 1000; // Unicode code points

    private final EntityManager em;
    private final TransactionTemplate tx;

    Reviews(EntityManager em, TransactionTemplate tx) {
        this.em = em;
        this.tx = tx;
    }

    /** The text as it is saved (null: no text); IllegalArgumentException when the stars or the text break the rule. */
    static String cleanText(int stars, String text) {
        if (stars < 1 || stars > 5) {
            throw new IllegalArgumentException("stars");
        }
        if (text == null) {
            return null;
        }
        // control characters and unpaired surrogates (codePoints() returns a paired one as its single code point), before the trim
        if (text.codePoints().anyMatch(c -> c < 0x20 || (c >= 0x7f && c <= 0x9f) || (c >= 0xd800 && c <= 0xdfff))) {
            throw new IllegalArgumentException("text");
        }
        int from = 0;
        int to = text.length();
        while (from < to && text.charAt(from) == ' ') {
            from++;
        }
        while (to > from && text.charAt(to - 1) == ' ') {
            to--;
        }
        String trimmed = text.substring(from, to);
        if (trimmed.codePointCount(0, trimmed.length()) > MAX_TEXT) {
            throw new IllegalArgumentException("text");
        }
        return trimmed.isEmpty() ? null : trimmed;
    }

    static boolean windowClosed(Instant returnedAt, Instant now) {
        return returnedAt == null || !now.isBefore(returnedAt.plus(WINDOW));
    }

    /** Card D1: both sides wrote, or 14 days after the return; a company vehicle has no host side. Hidden: never (card D4). */
    static boolean isPublic(ReviewRow review, Collection<ReviewRow> ofReservation, String hostId, Instant returnedAt, Instant now) {
        if (review.isHidden()) {
            return false;
        }
        if (hostId == null || windowClosed(returnedAt, now)) {
            return true;
        }
        return ofReservation.stream().map(ReviewRow::getAuthorRole).collect(Collectors.toSet()).size() == 2;
    }

    /** Both sides' reviews, hidden ones too, oldest first (by createdAt, then id). */
    public List<ReviewRow> ofReservation(String reservationId) {
        return em.createQuery("select r from ReviewRow r where r.reservationId = :id order by r.createdAt, r.id", ReviewRow.class)
                .setParameter("id", reservationId).getResultList();
    }

    /** The reservation with this code of which `who` is the customer or the host; else RESERVATION_NOT_FOUND (it looks like none). */
    public Reservation reviewable(String confirmationCode, String who) {
        return em.createQuery("select r from Reservation r where r.confirmationCode = :c and (r.customerId = :w or r.hostId = :w)", Reservation.class)
                .setParameter("c", confirmationCode).setParameter("w", who).getResultList().stream().findFirst().orElseThrow(
                        () -> new BusinessException("RESERVATION_NOT_FOUND", "no reservation '" + confirmationCode + "'"));
    }

    /** Saves it; ALREADY_REVIEWED when this side has one: of two at once the unique constraint keeps one. */
    public ReviewRow add(ReviewRow review) {
        try {
            tx.executeWithoutResult(status -> {
                em.persist(review);
                em.flush();
            });
        } catch (RuntimeException e) {
            if (Reservations.isConstraintViolation(e)) {
                throw new BusinessException("ALREADY_REVIEWED", "this side has reviewed this reservation already");
            }
            throw e;
        }
        return review;
    }

    /** Card D4: hidden for good; hiding it again changes nothing. REVIEW_NOT_FOUND for an unknown or non-canonical id. */
    public ReviewRow hide(String reviewId) {
        var id = Ids.parse(reviewId);
        ReviewRow hidden = id.isEmpty() ? null : tx.execute(status -> {
            ReviewRow row = em.find(ReviewRow.class, id.getAsLong());
            if (row != null) {
                row.hide();
            }
            return row;
        });
        if (hidden == null) {
            throw new BusinessException("REVIEW_NOT_FOUND", "no such review");
        }
        return hidden;
    }
}
