package com.sequoiadrive.booking;

import java.time.Duration;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.Optional;

/** Quote and time rules (Design Doc 4.5), the same as 2python's pricing.py. Pure: the caller passes {@code now}. */
public final class Pricing {
    private static final long MICROS_PER_DAY = Duration.ofDays(1).toNanos() / 1000;
    private static final Duration MAX_RENTAL = Duration.ofDays(30);

    public record Price(int days, long dailyRateCents, long subtotalCents, long taxCents, long totalCents) {}

    private Pricing() {}

    /** The API speaks in whole seconds; drop fractions so the hold, the row and the output agree. */
    public static Instant wholeSeconds(Instant t) {
        return t.truncatedTo(ChronoUnit.SECONDS);
    }

    /** The error code of the first broken rule, in the contract's order; empty when the times are fine. */
    public static Optional<String> validateTimes(Instant pickupAt, Instant returnAt, Instant now) {
        if (!returnAt.isAfter(pickupAt)) {
            return Optional.of("INVALID_DATES");
        }
        if (pickupAt.isBefore(now)) {
            return Optional.of("PICKUP_IN_PAST");
        }
        if (Duration.between(pickupAt, returnAt).compareTo(MAX_RENTAL) > 0) {
            return Optional.of("RENTAL_TOO_LONG");
        }
        return Optional.empty();
    }

    /** Days are real hours / 24 rounded up, at least 1 (73 h is 4 days, also across a daylight-saving change). */
    public static Price quote(long dailyRateCents, Instant pickupAt, Instant returnAt) {
        long micros = ChronoUnit.MICROS.between(pickupAt, returnAt);
        int days = (int) Math.max(1, -Math.floorDiv(-micros, MICROS_PER_DAY));
        long subtotal = days * dailyRateCents;
        long tax = Math.floorDiv(subtotal * 825 + 5000, 10000); // 8.25 %, half up, integers only
        return new Price(days, dailyRateCents, subtotal, tax, subtotal + tax);
    }
}
