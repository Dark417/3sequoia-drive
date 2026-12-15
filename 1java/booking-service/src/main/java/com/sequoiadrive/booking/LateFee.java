package com.sequoiadrive.booking;

import java.time.Duration;
import java.time.Instant;

/** The late fee (card D1 = A; contract: Reservation.lateFeeCents), the same as 2python's sequoia_common/late_fee.py. Pure. */
final class LateFee {
    private static final Duration GRACE = Duration.ofMinutes(29);
    private static final Duration HOUR = Duration.ofHours(1);
    private static final int HOURS_PER_DAY_RATE = 6; // six started hours cost a whole day

    private LateFee() {}

    static long cents(Instant returnAt, Instant returnedAt, long dailyRateCents) {
        Duration late = Duration.between(returnAt, returnedAt);
        if (late.compareTo(GRACE) <= 0) {
            return 0;
        }
        long days = late.toDays();
        Duration rest = late.minusDays(days);
        long hours = rest.plus(HOUR).minusNanos(1).toHours(); // started hours
        return days * dailyRateCents + Math.min(dailyRateCents, Math.ceilDiv(dailyRateCents * hours, HOURS_PER_DAY_RATE));
    }
}
