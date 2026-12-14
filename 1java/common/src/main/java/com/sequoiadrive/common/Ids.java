package com.sequoiadrive.common;

import java.util.OptionalLong;
import java.util.regex.Pattern;

/**
 * Canonical decimal string ids: {@code 0} or digits without a leading zero, up to the signed 64-bit maximum.
 * Anything else ({@code 007}, {@code +7}, {@code " 7"}, {@code 7.0}, too big) is "not found", never an error.
 * Same accept/reject set as {@code 2python/sequoia_common/ids.py} (vectors: {@code vectors/ids.json}).
 */
public final class Ids {
    private static final Pattern CANONICAL = Pattern.compile("0|[1-9][0-9]*");

    private Ids() {}

    public static OptionalLong parse(String value) {
        if (value == null || value.length() > 19 || !CANONICAL.matcher(value).matches()) {
            return OptionalLong.empty();
        }
        try {
            return OptionalLong.of(Long.parseLong(value));
        } catch (NumberFormatException e) { // 19 digits above Long.MAX_VALUE
            return OptionalLong.empty();
        }
    }

    public static String format(long id) {
        return Long.toString(id);
    }
}
