package com.sequoiadrive.common;

import java.sql.Connection;
import java.sql.SQLException;
import org.sqlite.SQLiteConnection;
import org.sqlite.SQLiteErrorCode;
import org.sqlite.SQLiteException;

/**
 * [SWITCH: DATABASE] What the two databases say in their own words. Hibernate's SQLite dialect does not translate a
 * constraint violation, so look for SQLite's result code; on Postgres (P8) for the SQLSTATE.
 */
public final class SqlErrors {
    private SqlErrors() {}

    /** A unique key refused the row. */
    public static boolean isUniqueViolation(Throwable e) {
        for (; e != null; e = e.getCause()) {
            if (e instanceof SQLiteException s ? s.getResultCode() == SQLiteErrorCode.SQLITE_CONSTRAINT_UNIQUE
                    : e instanceof SQLException q && "23505".equals(q.getSQLState())) {
                return true;
            }
        }
        return false;
    }

    /** Any constraint refused the row. */
    public static boolean isConstraintViolation(Throwable e) {
        for (; e != null; e = e.getCause()) {
            if (e instanceof SQLiteException s ? s.getResultCode().name().startsWith("SQLITE_CONSTRAINT")
                    : e instanceof SQLException q && q.getSQLState() != null && q.getSQLState().startsWith("23")) {
                return true;
            }
        }
        return false;
    }

    /**
     * Run this SELECT when the connection is Postgres (P8), and nothing on SQLite, where BEGIN IMMEDIATE has queued the writers
     * already. For the locks a service takes at the start of a write transaction: {@code ... FOR UPDATE}, {@code pg_advisory_xact_lock}.
     */
    public static void onPostgres(Connection connection, String select, Object... parameters) throws SQLException {
        if (!"PostgreSQL".equals(connection.getMetaData().getDatabaseProductName())) {
            return;
        }
        try (java.sql.PreparedStatement statement = connection.prepareStatement(select)) {
            for (int i = 0; i < parameters.length; i++) {
                statement.setObject(i + 1, parameters[i]);
            }
            statement.executeQuery().close();
        }
    }

    /** The wait for SQLite's lock of this connection, in ms; -1 on Postgres, where a service sets none per statement. */
    public static int busyTimeout(Connection connection) throws SQLException {
        return connection.isWrapperFor(SQLiteConnection.class) ? connection.unwrap(SQLiteConnection.class).getBusyTimeout() : -1;
    }

    /** Nothing on Postgres. */
    public static void setBusyTimeout(Connection connection, int millis) throws SQLException {
        if (connection.isWrapperFor(SQLiteConnection.class)) {
            connection.unwrap(SQLiteConnection.class).setBusyTimeout(millis);
        }
    }
}
