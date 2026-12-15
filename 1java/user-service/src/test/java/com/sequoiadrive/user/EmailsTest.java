package com.sequoiadrive.user;

import static org.junit.jupiter.api.Assertions.assertEquals;

import com.sequoiadrive.common.Emails;
import org.junit.jupiter.api.Test;

/** The same answers as 2python's sequoia_common.auth.normalize_email (cases checked there on 2026-12-13). */
class EmailsTest {
    @Test
    void sameAnswersAsPython() {
        String[][] cases = {
            {"  Ann@Example.COM ", "ann@example.com"},
            {" ann@example.com　", "ann@example.com"}, // Python strips these, Java's strip() keeps  
            {"Kate@example.com", null}, // Kelvin sign: non-ASCII before lowercasing
            {"a.b+c%d_e-f@sub.example.org", "a.b+c%d_e-f@sub.example.org"},
            {".a@example.com", null}, {"a.@example.com", null}, {"a..b@example.com", null},
            {"a@example", null}, {"a@example.c", null}, {"a@example.c0m", null}, {"a@-x.com", null}, {"a@x-.com", null},
            {"a@@example.com", null}, {"", null}, {"x".repeat(65) + "@example.com", null},
            {"x".repeat(64) + "@example.com", "x".repeat(64) + "@example.com"},
            {"a@" + "b".repeat(63) + ".com", "a@" + "b".repeat(63) + ".com"}, {"a@" + "b".repeat(64) + ".com", null},
            {"aaa@" + ("b".repeat(61) + ".").repeat(4) + "com", null}, // 255 characters
            {"aa@" + ("b".repeat(61) + ".").repeat(4) + "com", "aa@" + ("b".repeat(61) + ".").repeat(4) + "com"}, // 254
        };
        for (String[] c : cases) {
            assertEquals(c[1], Emails.normalize(c[0]), c[0]);
        }
    }

    /** Codex Review P3 finding 1: the login counter key of the longest valid email fits local-cache's 256 characters. */
    @Test
    void theLongestEmailMakesAShortLoginKey() {
        String longest = Emails.normalize("x".repeat(63) + "@" + ("b".repeat(61) + ".").repeat(3) + "b".repeat(1) + "c".repeat(1) + "om");
        assertEquals(254, longest == null ? -1 : longest.length());
        assertEquals(70, UserFetchers.loginKey(longest).length());
    }
}
