package com.sequoiadrive.common;

import java.util.Locale;
import java.util.regex.Pattern;

/** 2python's sequoia_common.auth.normalize_email: trim, ASCII only, lowercase, at most 254, the rules of user.graphqls. */
public final class Emails {
    private static final String LABEL = "[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?";
    private static final Pattern EMAIL = Pattern.compile(
            "(?!\\.)(?!.*\\.\\.)(?!.*\\.@)[a-z0-9._%+-]{1,64}@" + "(?:" + LABEL + "\\.)+[a-z]{2,}");

    private Emails() {}

    /** The stored form of an email, or null when it is not a valid address. */
    public static String normalize(String raw) {
        if (raw == null) {
            return null;
        }
        String email = pythonStrip(raw);
        for (int i = 0; i < email.length(); i++) {
            if (email.charAt(i) > 127) { // before lowercasing: the Kelvin sign would fold to "k"
                return null;
            }
        }
        email = email.toLowerCase(Locale.ROOT);
        return email.length() <= 254 && EMAIL.matcher(email).matches() ? email : null;
    }

    /** Python's str.strip(): removes what str.isspace() calls white space, which is wider than Java's strip(). */
    private static String pythonStrip(String s) {
        int from = 0;
        int to = s.length();
        while (from < to && isPythonSpace(s.charAt(from))) {
            from++;
        }
        while (to > from && isPythonSpace(s.charAt(to - 1))) {
            to--;
        }
        return s.substring(from, to);
    }

    private static boolean isPythonSpace(char c) {
        if (c < 256) {
            return (c >= '\t' && c <= '\r') || (c >= 0x1c && c <= 0x20) || c == 0x85 || c == 0xa0;
        }
        return Character.isWhitespace(c) || Character.isSpaceChar(c);
    }
}
