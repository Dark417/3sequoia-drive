package com.sequoiadrive.common;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertThrows;

import java.nio.file.Path;
import java.sql.Connection;
import java.sql.DriverManager;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.Properties;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

/** Review PR #12, round 5: a commit that failed must not be written by the next user of the same pooled connection. */
class SqliteDriverTest {
    @Test
    void aCommitThatWasRefusedIsNeverWritten(@TempDir Path dir) throws Exception {
        String url = "jdbc:sqlite:" + dir.resolve("x.db");
        Properties info = new Properties();
        info.setProperty("busy_timeout", "50");
        info.setProperty("transaction_mode", "IMMEDIATE");
        try (Connection pooled = new SqliteDriver().connect(url, info); Connection reader = DriverManager.getConnection(url)) {
            pooled.createStatement().execute("create table t (x)");
            reader.setAutoCommit(false);
            ResultSet rows = reader.createStatement().executeQuery("select count(*) from t");
            rows.next();
            pooled.setAutoCommit(false);
            pooled.createStatement().execute("insert into t values ('refused')");
            assertThrows(SQLException.class, pooled::commit);
            pooled.setAutoCommit(true); // what Hibernate does next, with the reader still there; sqlite-jdbc sends a COMMIT for it
            rows.close();
            reader.rollback();
            pooled.setAutoCommit(false);
            pooled.createStatement().execute("insert into t values ('later')");
            pooled.commit();
            pooled.setAutoCommit(true);
            try (ResultSet left = pooled.createStatement().executeQuery("select group_concat(x) from t")) {
                assertEquals("later", left.getString(1));
            }
        }
    }

    @Test
    void leavesOtherUrlsToTheirDrivers() throws Exception {
        assertNull(new SqliteDriver().connect("jdbc:postgresql://localhost/x", new Properties()));
    }
}
