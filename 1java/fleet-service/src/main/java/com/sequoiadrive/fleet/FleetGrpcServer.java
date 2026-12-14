package com.sequoiadrive.fleet;

import io.grpc.Server;
import io.grpc.netty.shaded.io.grpc.netty.NettyServerBuilder;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.ServerSocket;
import java.sql.Connection;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.sql.Statement;
import java.util.concurrent.TimeUnit;
import javax.sql.DataSource;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.sqlite.SQLiteConnection;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.SmartLifecycle;
import org.springframework.stereotype.Component;

/**
 * The plain grpc-java server (D0 = B), started and stopped with the Spring context. Listens on 127.0.0.1 and ::1
 * (like 2python: on Windows "localhost" resolves to ::1 first); without an IPv6 loopback on 127.0.0.1 only.
 * Port {@code FLEET_GRPC_PORT} (default 50053); 0 picks a free one (tests).
 */
@Component
class FleetGrpcServer implements SmartLifecycle {
    private static final Logger log = LoggerFactory.getLogger(FleetGrpcServer.class);

    private final FleetGrpcService service;
    private final DataSource dataSource;
    private final int configuredPort;
    private volatile Server server;

    FleetGrpcServer(FleetGrpcService service, DataSource dataSource, @Value("${fleet.grpc.port}") int configuredPort) {
        this.service = service;
        this.dataSource = dataSource;
        this.configuredPort = configuredPort;
    }

    @Override
    public void start() {
        logSqliteSettings();
        try {
            int port = configuredPort == 0 ? freePort() : configuredPort;
            try {
                server = build(port, true).start();
            } catch (IOException e) {
                log.info("no IPv6 loopback for gRPC ({}); listening on 127.0.0.1 only", e.getMessage());
                server = build(port, false).start();
            }
            log.info("fleet gRPC listening on localhost:{}", server.getPort());
        } catch (IOException e) {
            throw new UncheckedIOException("cannot start the fleet gRPC server", e);
        }
    }

    private Server build(int port, boolean withIpv6) {
        NettyServerBuilder builder = NettyServerBuilder.forAddress(new InetSocketAddress("127.0.0.1", port));
        if (withIpv6) {
            builder.addListenAddress(new InetSocketAddress("::1", port));
        }
        return builder.addService(service).build();
    }

    private static int freePort() throws IOException {
        try (ServerSocket socket = new ServerSocket(0, 0, InetAddress.getByName("127.0.0.1"))) {
            return socket.getLocalPort();
        }
    }

    /** The settings the connections really have, read back from one of them (Tasks.md P4-F2-T1). */
    private void logSqliteSettings() {
        try (Connection c = dataSource.getConnection(); Statement s = c.createStatement();
                ResultSet rs = s.executeQuery("PRAGMA busy_timeout")) {
            rs.next();
            log.info("SQLite transaction_mode={} busy_timeout={}",
                    c.unwrap(SQLiteConnection.class).getConnectionConfig().getTransactionMode(), rs.getInt(1));
        } catch (SQLException e) {
            throw new IllegalStateException("cannot read the SQLite settings", e);
        }
    }

    @Override
    public void stop() {
        Server s = server;
        if (s == null) {
            return;
        }
        s.shutdown();
        try {
            if (!s.awaitTermination(1, TimeUnit.SECONDS)) {
                s.shutdownNow().awaitTermination(5, TimeUnit.SECONDS);
            }
        } catch (InterruptedException e) {
            s.shutdownNow();
            Thread.currentThread().interrupt();
        }
        server = null;
    }

    @Override
    public boolean isRunning() {
        return server != null;
    }

    /** The port in use (after start). */
    int port() {
        return server.getPort();
    }
}
