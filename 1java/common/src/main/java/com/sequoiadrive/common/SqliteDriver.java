package com.sequoiadrive.common;

import java.sql.Connection;
import java.sql.SQLException;
import java.util.Properties;
import org.sqlite.JDBC;
import org.sqlite.jdbc4.JDBC4Connection;

/**
 * sqlite-jdbc, except that a COMMIT that SQLite refuses (SQLITE_BUSY: another connection is in the middle of a read) is rolled back.
 * Otherwise the transaction stays open on the pooled connection, and the next COMMIT on it writes what was refused (review PR #12,
 * round 5; 2python: sequoia_common/sqlite_commit.py). Used through spring.datasource.driver-class-name.
 */
public final class SqliteDriver extends JDBC {
    @Override
    public Connection connect(String url, Properties info) throws SQLException {
        if (!acceptsURL(url)) {
            return null; // as java.sql.Driver asks for
        }
        return new JDBC4Connection(url, url.substring(PREFIX.length()), info) {
            @Override
            public void commit() throws SQLException {
                try {
                    super.commit();
                } catch (SQLException e) {
                    try {
                        // not rollback(): it begins the next IMMEDIATE transaction, which keeps the write lock
                        getDatabase().exec("rollback;", true);
                        getConnectionConfig().setAutoCommit(true);
                    } catch (SQLException again) {
                        e.addSuppressed(again);
                    }
                    throw e;
                }
            }
        };
    }
}
