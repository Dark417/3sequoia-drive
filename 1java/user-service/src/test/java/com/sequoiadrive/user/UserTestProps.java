package com.sequoiadrive.user;

/** Every test context gets its own SQLite file under build/ and a JWT secret (the service refuses to start without one). */
final class UserTestProps {
    static final String DB = "spring.datasource.url=jdbc:sqlite:build/test-db/${random.uuid}.db";
    static final String SECRET = "JWT_SECRET=test-secret-for-user-service-0123456789";

    static final String GRPC_PORT = "user.grpc.port=0";

    private UserTestProps() {}
}
