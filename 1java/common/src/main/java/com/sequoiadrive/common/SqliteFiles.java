package com.sequoiadrive.common;

import java.io.File;
import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.List;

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
        String path = pathOf(url, File.separatorChar == '\\');
        return path == null ? null : Path.of(path);
    }

    /** As text, so one machine can test both systems (review PR #2 round 5). */
    static String pathOf(String url, boolean windows) {
        if (url == null || !url.startsWith(PREFIX)) {
            return null;
        }
        String rest = url.substring(PREFIX.length());
        if (!rest.startsWith("file:")) { // a plain path; SQLite reads mode=memory in URIs only
            String path = rest.split("\\?", 2)[0]; // sqlite-jdbc reads '?' as its options here too
            return path.equals(":memory:") ? null : path;
        }
        String[] parts = rest.substring("file:".length()).split("#", 2)[0].split("\\?", 2);
        if (parts.length == 2 && List.of(parts[1].split("&")).contains("mode=memory")) {
            return null; // the query only: data/mode=memory/user.db is a file (review PR #2 round 5)
        }
        String path = parts[0];
        if (path.startsWith("//")) { // file://host/path: only the empty host (file:///path) is a local file
            int slash = path.indexOf('/', 2);
            path = slash < 0 ? "" : path.substring(slash);
        }
        path = URLDecoder.decode(path.replace("+", "%2B"), StandardCharsets.UTF_8);
        if (windows && path.matches("/[A-Za-z]:.*")) { // file:///C:/data/user.db; on Linux /C:/ is a real folder
            path = path.substring(1);
        }
        return path.isEmpty() || path.equals(":memory:") ? null : path;
    }
}
