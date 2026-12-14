package com.sequoiadrive.fleet;

/** Every test context gets its own SQLite file under build/ (an in-memory database is one per pooled connection). */
final class FleetTestDb {
    static final String URL = "spring.datasource.url=jdbc:sqlite:build/test-db/${random.uuid}.db";

    private FleetTestDb() {}
}
