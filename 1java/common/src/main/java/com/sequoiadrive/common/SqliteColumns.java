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

    /** @param columns name to definition, in the order of schema.sql; a NOT NULL column needs a DEFAULT */
    public static void addMissing(DataSource dataSource, String table, Map<String, String> columns) {
        try (Connection c = dataSource.getConnection(); Statement s = c.createStatement()) {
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
