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
