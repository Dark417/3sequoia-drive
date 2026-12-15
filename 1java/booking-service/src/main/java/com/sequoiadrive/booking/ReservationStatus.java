package com.sequoiadrive.booking;

/** The only transition is CONFIRMED to CANCELLED, and only before pickup (see {@link Reservation#canCancel}). */
public enum ReservationStatus {
    CONFIRMED,
    CANCELLED
}
