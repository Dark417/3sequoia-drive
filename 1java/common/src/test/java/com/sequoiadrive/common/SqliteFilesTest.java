package com.sequoiadrive.common;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;

import java.nio.file.Path;
import org.junit.jupiter.api.Test;

/** Review PR #2 round 3: a SQLite URI must not reach Path.of whole (its colon breaks on Windows). */
class SqliteFilesTest {

    @Test
    void plainPathsAndUrisGiveTheFile() {
        assertEquals(Path.of("data/user.db"), SqliteFiles.fileOf("jdbc:sqlite:data/user.db"));
        assertEquals(Path.of("data/user.db"), SqliteFiles.fileOf("jdbc:sqlite:data/user.db?journal_mode=WAL"));
        assertEquals(Path.of("user.db"), SqliteFiles.fileOf("jdbc:sqlite:file:user.db?mode=rwc"));
        assertEquals(Path.of("/srv/a b/user.db"), SqliteFiles.fileOf("jdbc:sqlite:file:///srv/a%20b/user.db"));
        assertEquals(Path.of("/srv/user.db"), SqliteFiles.fileOf("jdbc:sqlite:file:/srv/user.db"));
        assertEquals("C:/data/user.db", SqliteFiles.fileOf("jdbc:sqlite:file:///C:/data/user.db").toString().replace('\\', '/'));
    }

    @Test
    void notAFileIsNull() {
        assertNull(SqliteFiles.fileOf("jdbc:sqlite::memory:"));
        assertNull(SqliteFiles.fileOf("jdbc:sqlite:file::memory:?cache=shared"));
        assertNull(SqliteFiles.fileOf("jdbc:sqlite:file:x?mode=memory"));
        assertNull(SqliteFiles.fileOf("jdbc:postgresql://db/user"));
    }
}
