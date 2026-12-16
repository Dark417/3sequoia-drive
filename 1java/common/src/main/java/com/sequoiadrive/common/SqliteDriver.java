package com.sequoiadrive.common;

import java.sql.Connection;
import java.sql.SQLException;
import java.util.Properties;
import org.sqlite.JDBC;
import org.sqlite.jdbc4.JDBC4Connection;

/**
 * sqlite-jdbc, except for how a transaction ends. Used through spring.datasource.driver-class-name.
 *
 * <ul>
 *   <li>A COMMIT that SQLite refuses (SQLITE_BUSY: another connection is in the middle of a read) is rolled back. Otherwise the transaction
 *       stays open on the pooled connection, and the next COMMIT on it writes what was refused (review PR #12, round 5; 2python:
 *       sequoia_common/sqlite_commit.py).
 *   <li>commit() and rollback() only end the transaction. The original begins the next one at once, and with transaction_mode=IMMEDIATE
 *       that waits for the write lock: a commit that was written could fail with SQLITE_BUSY, and the pooled connection then was outside a
 *       transaction without knowing it, so every later use of it failed (found with the ledger tests of P7).
 * </ul>
 *
 * So after commit() and rollback() the connection is in auto-commit mode: call setAutoCommit(false) for the next transaction, as Spring does.
 */
public final class SqliteDriver extends JDBC {
    @Override
    public Connection connect(String url, Properties info) throws SQLException {
        if (!acceptsURL(url)) {
            return null; // as java.sql.Driver asks for
        }
        return new JDBC4Connection(url, url.substring(PREFIX.length()), info) {
            @Override
            public void setAutoCommit(boolean autoCommit) throws SQLException {
                boolean before = getAutoCommit();
                try {
                    super.setAutoCommit(autoCommit);
                } catch (SQLException e) { // e.g. no write lock for BEGIN IMMEDIATE: the original has noted the new mode already
                    getConnectionConfig().setAutoCommit(before);
                    throw e;
                }
            }

            @Override
            public void commit() throws SQLException {
                if (getAutoCommit()) {
                    throw new SQLException("database in auto-commit mode");
                }
                try {
                    getDatabase().exec("commit;", false);
                    getConnectionConfig().setAutoCommit(true);
                } catch (SQLException e) {
                    try {
                        rollback();
                    } catch (SQLException again) {
                        e.addSuppressed(again);
                    }
                    throw e;
                }
            }

            @Override
            public void rollback() throws SQLException {
                if (getAutoCommit()) {
                    throw new SQLException("database in auto-commit mode");
                }
                try {
                    getDatabase().exec("rollback;", false);
                } finally { // it only fails when SQLite has ended the transaction by itself
                    getConnectionConfig().setAutoCommit(true);
                }
            }
        };
    }
}
