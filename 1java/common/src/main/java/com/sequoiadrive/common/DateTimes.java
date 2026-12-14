package com.sequoiadrive.common;

import java.time.DateTimeException;
import java.time.Instant;
import java.time.LocalDateTime;
import java.time.ZoneOffset;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * The text form of the {@code DateTime} scalar and of the gRPC time fields. Same accept/reject set and the same
 * output as {@code parse_datetime} and {@code format_datetime} in {@code 2python/sequoia_common/scalars.py}
 * (vectors: {@code src/test/resources/vectors/datetime.json}).
 */
public final class DateTimes {
    public static final String INVALID_MESSAGE = "Invalid DateTime: expected RFC 3339 with an offset";

    private static final Pattern RFC3339 =
            Pattern.compile("(\\d{4})-(\\d{2})-(\\d{2})T(\\d{2}):(\\d{2}):(\\d{2})(?:\\.(\\d{1,9}))?(Z|[+-]\\d{2}:\\d{2})");
    private static final int MAX_OFFSET_MINUTES = 18 * 60;

    private DateTimes() {}

    /**
     * RFC 3339 ({@code ...T..:..:..[.f]Z} or an offset like {@code +05:30}, at most 18:00) to an instant.
     * Fraction digits beyond microseconds are dropped. Anything else: {@link IllegalArgumentException}.
     */
    public static Instant parse(String value) {
        Matcher m = value == null ? null : RFC3339.matcher(value);
        if (m == null || !m.matches()) {
            throw invalid();
        }
        int offsetSeconds = 0;
        String zone = m.group(8);
        if (!zone.equals("Z")) {
            int hours = Integer.parseInt(zone.substring(1, 3));
            int minutes = Integer.parseInt(zone.substring(4, 6));
            if (minutes > 59 || hours * 60 + minutes > MAX_OFFSET_MINUTES) {
                throw invalid();
            }
            offsetSeconds = (zone.charAt(0) == '-' ? -1 : 1) * (hours * 3600 + minutes * 60);
        }
        int year = Integer.parseInt(m.group(1));
        String fraction = m.group(7) == null ? "" : m.group(7);
        int micros = fraction.isEmpty() ? 0 : Integer.parseInt((fraction + "00000").substring(0, 6));
        LocalDateTime local;
        try {
            local = LocalDateTime.of(year, Integer.parseInt(m.group(2)), Integer.parseInt(m.group(3)),
                    Integer.parseInt(m.group(4)), Integer.parseInt(m.group(5)), Integer.parseInt(m.group(6)),
                    micros * 1000);
        } catch (DateTimeException e) {
            throw invalid();
        }
        LocalDateTime utc = local.minusSeconds(offsetSeconds);
        // Python's datetime holds years 1..9999 only, also after moving to UTC.
        if (year < 1 || utc.getYear() < 1 || utc.getYear() > 9999) {
            throw invalid();
        }
        return utc.toInstant(ZoneOffset.UTC);
    }

    /**
     * {@code YYYY-MM-DDTHH:MM:SSZ}: UTC, whole seconds (the fraction is cut), literal Z. Years below 1000 have no
     * leading zeros, as Python's {@code strftime("%Y")} prints them on Linux.
     */
    public static String format(Instant value) {
        LocalDateTime t = LocalDateTime.ofInstant(value, ZoneOffset.UTC);
        return String.format(Locale.ROOT, "%d-%02d-%02dT%02d:%02d:%02dZ", t.getYear(), t.getMonthValue(), t.getDayOfMonth(),
                t.getHour(), t.getMinute(), t.getSecond());
    }

    private static IllegalArgumentException invalid() {
        return new IllegalArgumentException(INVALID_MESSAGE);
    }
}
