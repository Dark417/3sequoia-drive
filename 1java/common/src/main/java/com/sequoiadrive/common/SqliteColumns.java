package com.sequoiadrive.common;

import java.sql.Connection;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.sql.Statement;
import java.util.HashSet;
import java.util.Map;
import java.util.Set;
import javax.sql.DataSource;

/**
 * Adds the columns a newer version declares to a table an older version created (2python: sequoia_common/db_columns.py);
 * `CREATE TABLE IF NOT EXISTS` in schema.sql never changes an existing table. Columns are only ever added.
 */
public final class SqliteColumns {
    private SqliteColumns() {}

    /** False on Postgres (P8), where a service never creates or changes a table or an index. */
    public static boolean isSqlite(DataSource dataSource) {
        try (Connection c = dataSource.getConnection()) {
            return isSqlite(c);
        } catch (SQLException e) {
            throw new IllegalStateException("cannot ask the database what it is", e);
        }
    }

    private static boolean isSqlite(Connection c) throws SQLException {
        return "SQLite".equals(c.getMetaData().getDatabaseProductName());
    }

    /** @param columns name to definition, in the order of schema.sql; a NOT NULL column needs a DEFAULT */
    public static void addMissing(DataSource dataSource, String table, Map<String, String> columns) {
        try (Connection c = dataSource.getConnection(); Statement s = c.createStatement()) {
            if (!isSqlite(c)) {
                return; // Postgres (P8): the tables are Flyway's, infra/db/migrations
            }
            Set<String> have = new HashSet<>();
            try (ResultSet rs = s.executeQuery("PRAGMA table_info(" + table + ")")) {
                while (rs.next()) {
                    have.add(rs.getString("name"));
                }
            }
            for (Map.Entry<String, String> column : columns.entrySet()) {
                if (!have.contains(column.getKey())) {
                    s.executeUpdate("ALTER TABLE " + table + " ADD COLUMN " + column.getKey() + " " + column.getValue());
                }
            }
        } catch (SQLException e) {
            throw new IllegalStateException("cannot add the new columns of " + table, e);
        }
    }
}
