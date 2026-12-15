package com.sequoiadrive.booking;

/**
 * CONFIRMED to ACTIVE to COMPLETED ({@link Counter}), CONFIRMED to CANCELLED before pickup ({@link Reservation#canCancel}),
 * CONFIRMED to NO_SHOW. Nothing else.
 */
public enum ReservationStatus {
    CONFIRMED,
    CANCELLED,
    ACTIVE,
    COMPLETED,
    NO_SHOW
}
