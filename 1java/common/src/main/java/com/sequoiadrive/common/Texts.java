package com.sequoiadrive.common;

/** The rule for text fields in the contracts (ProfileInput in user.graphqls; P6: VehicleInput, LocationInput), as 2python's text.py. */
public final class Texts {
    private Texts() {}

    /** Trimmed (spaces only); IllegalArgumentException when empty, too long or with a character that is not allowed. */
    public static String clean(String value, int maxLength) {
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
}
