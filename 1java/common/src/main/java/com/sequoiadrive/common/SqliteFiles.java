package com.sequoiadrive.common;

import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;

/**
 * The file of a SQLite JDBC url, plain path or `file:` URI (review PR #2 round 3: `jdbc:sqlite:file:user.db?mode=rwc`
 * went into Path.of whole, and on Windows its colon threw InvalidPathException).
 */
public final class SqliteFiles {
    private static final String PREFIX = "jdbc:sqlite:";

    private SqliteFiles() {
    }

    /** The database file, or null for a url that is not a SQLite file (another database, in memory). */
    public static Path fileOf(String url) {
        if (url == null || !url.startsWith(PREFIX) || url.contains(":memory:") || url.contains("mode=memory")) {
            return null;
        }
        String rest = url.substring(PREFIX.length());
        if (!rest.startsWith("file:")) {
            return Path.of(rest.split("\\?")[0]); // a plain path; sqlite-jdbc reads '?' as its options here too
        }
        String path = rest.substring("file:".length()).split("[?#]")[0];
        if (path.startsWith("//")) { // file://host/path: only the empty host (file:///path) is a local file
            int slash = path.indexOf('/', 2);
            path = slash < 0 ? "" : path.substring(slash);
        }
        path = URLDecoder.decode(path.replace("+", "%2B"), StandardCharsets.UTF_8);
        if (path.matches("/[A-Za-z]:.*")) { // file:///C:/data/user.db
            path = path.substring(1);
        }
        return path.isEmpty() ? null : Path.of(path);
    }
}
