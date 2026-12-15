package com.sequoiadrive.user;

import java.time.DateTimeException;
import java.time.LocalDate;
import java.util.regex.Pattern;

/** The rules of `ProfileInput` (contracts/graphql/user.graphqls), as 2python's user_service/profile.py. Pure functions. */
final class ProfileRules {
    static final int NAME_MAX = 100;
    static final int PHONE_MAX = 32;
    static final int LICENSE_MAX = 32;
    private static final LocalDate OLDEST_DATE = LocalDate.of(1900, 1, 1);
    private static final Pattern DATE = Pattern.compile("[0-9]{4}-[0-9]{2}-[0-9]{2}");

    private ProfileRules() {}

    /** Trimmed (spaces only); IllegalArgumentException when empty, too long or with a character that is not allowed. */
    static String cleanText(String value, int maxLength) {
        int from = 0;
        int to = value.length();
        while (from < to && value.charAt(from) == ' ') {
            from++;
        }
        while (to > from && value.charAt(to - 1) == ' ') {
            to--;
        }
        String text = value.substring(from, to);
        int length = text.codePointCount(0, text.length());
        // control characters and unpaired surrogates (codePoints() returns a paired one as its single code point)
        if (length < 1 || length > maxLength
                || text.codePoints().anyMatch(c -> c < 0x20 || (c >= 0x7f && c <= 0x9f) || (c >= 0xd800 && c <= 0xdfff))) {
            throw new IllegalArgumentException("text");
        }
        return text;
    }

    /** Exactly YYYY-MM-DD, a real date, from 1900-01-01 on; the same text when it is. */
    static String checkDate(String value) {
        try {
            if (DATE.matcher(value).matches() && !LocalDate.parse(value).isBefore(OLDEST_DATE)) {
                return value;
            }
        } catch (DateTimeException e) {
            // 2031-02-29: not a real date
        }
        throw new IllegalArgumentException("date");
    }
}
