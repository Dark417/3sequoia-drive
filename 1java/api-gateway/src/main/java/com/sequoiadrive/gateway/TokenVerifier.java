package com.sequoiadrive.gateway;

/**
 * Who a request is from, at the edge (Design Doc 4.9 step 3): the `sub` of a valid token, else nobody.
 * The implementation is {@link HmacTokenVerifier} (JDK {@code Mac}, Tasks 6.2 D1); a library can replace it behind this interface.
 */
interface TokenVerifier {
    /** The subject of a valid token, else null; never throws for a bad token. */
    String subject(String token);

    /** The token of {@code Bearer <token>} (scheme in any case, one space, no white space in the token), else null. */
    static String bearer(String header) {
        // 2python: re.fullmatch(r"(?i:bearer) (\S+)", header); \S is Python's str.isspace, which is wider than Java's \s.
        if (header == null || header.length() < 8 || !header.regionMatches(true, 0, "bearer ", 0, 7)) {
            return null;
        }
        String token = header.substring(7);
        for (int i = 0; i < token.length(); i++) {
            if (isPythonSpace(token.charAt(i))) {
                return null;
            }
        }
        return token;
    }

    /** Python's {@code str.isspace} for one UTF-16 unit (header values are Latin-1, so the BMP is enough). */
    private static boolean isPythonSpace(char c) {
        if (c < 256) {
            return (c >= '\t' && c <= '\r') || (c >= 0x1c && c <= 0x20) || c == 0x85 || c == 0xa0;
        }
        return Character.isWhitespace(c) || Character.isSpaceChar(c);
    }
}
