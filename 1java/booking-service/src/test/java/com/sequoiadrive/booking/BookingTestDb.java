package com.sequoiadrive.booking;

/** Every test context gets its own SQLite file under build/ (an in-memory database is one per pooled connection), and a secret. */
final class BookingTestDb {
    static final String URL = "spring.datasource.url=jdbc:sqlite:build/test-db/${random.uuid}.db";
    /** booking-service refuses to start without a JWT secret, as 2python's does. */
    static final String SECRET = "JWT_SECRET=test-secret-for-booking-service-0123456789";

    private BookingTestDb() {}
}
