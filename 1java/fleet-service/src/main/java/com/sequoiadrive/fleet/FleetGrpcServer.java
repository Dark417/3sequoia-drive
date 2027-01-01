package com.sequoiadrive.fleet;

import com.sequoiadrive.common.LoopbackGrpcServer;
import com.sequoiadrive.common.SqliteColumns;
import java.sql.Connection;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.sql.Statement;
import javax.sql.DataSource;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.sqlite.SQLiteConnection;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

/** fleet's gRPC server on {@code FLEET_GRPC_PORT} (default 50053). */
@Component
class FleetGrpcServer extends LoopbackGrpcServer {
    private static final Logger log = LoggerFactory.getLogger(FleetGrpcServer.class);

    private final DataSource dataSource;

    FleetGrpcServer(FleetGrpcService service, DataSource dataSource, @Value("${fleet.grpc.port}") int configuredPort) {
        super("fleet", service, configuredPort);
        this.dataSource = dataSource;
    }

    @Override
    public void start() {
        logSqliteSettings();
        super.start();
    }

    /** The settings the connections really have, read back from one of them (Tasks.md P4-F2-T1). */
    private void logSqliteSettings() {
        if (!SqliteColumns.isSqlite(dataSource)) {
            return;
        }
        try (Connection c = dataSource.getConnection(); Statement s = c.createStatement();
                ResultSet rs = s.executeQuery("PRAGMA busy_timeout")) {
            rs.next();
            log.info("SQLite transaction_mode={} busy_timeout={}",
                    c.unwrap(SQLiteConnection.class).getConnectionConfig().getTransactionMode(), rs.getInt(1));
        } catch (SQLException e) {
            throw new IllegalStateException("cannot read the SQLite settings", e);
        }
    }
}
