package com.sequoiadrive.fleet;

/** Every test context gets its own SQLite file under build/ (an in-memory database is one per pooled connection). */
final class FleetTestDb {
    static final String URL = "spring.datasource.url=jdbc:sqlite:build/test-db/${random.uuid}.db";
    /** A free gRPC port per test context, so cached contexts do not fight over 50053. */
    static final String GRPC_PORT = "fleet.grpc.port=0";

    /** fleet-service refuses to start without a JWT secret, as 2python's does (P6). */
    static final String SECRET = "JWT_SECRET=test-secret-for-fleet-service-0123456789";

    private FleetTestDb() {}
}
