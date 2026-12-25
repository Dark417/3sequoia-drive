package com.sequoiadrive.booking;

/**
 * CONFIRMED to ACTIVE to COMPLETED ({@link Counter}), CONFIRMED to CANCELLED before pickup ({@link Reservation#canCancel}),
 * CONFIRMED to NO_SHOW. P9: PENDING (a request to a host) to CANCELLED by the customer. Nothing else.
 */
public enum ReservationStatus {
    CONFIRMED,
    CANCELLED,
    ACTIVE,
    COMPLETED,
    NO_SHOW,
    /** P9: waits for the host (acceptReservation). */
    PENDING,
    /** P9: the host said no. */
    DECLINED,
    /** P9: the host did not answer by expiresAt. */
    EXPIRED
}
