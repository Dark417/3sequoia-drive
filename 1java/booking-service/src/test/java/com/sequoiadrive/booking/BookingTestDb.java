package com.sequoiadrive.booking;

/** Every test context gets its own SQLite file under build/ (an in-memory database is one per pooled connection). */
final class BookingTestDb {
    static final String URL = "spring.datasource.url=jdbc:sqlite:build/test-db/${random.uuid}.db";

    private BookingTestDb() {}
}
