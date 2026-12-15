package com.sequoiadrive.common;

import java.util.LinkedHashMap;
import java.util.Map;

/**
 * A business error: thrown from a data fetcher, it becomes one GraphQL error whose {@code extensions} is exactly
 * {@code {"code": code}}, plus what the contract adds to a few codes (see {@link GraphQlErrors}). The codes are listed in the header of
 * {@code contracts/graphql/booking.graphqls} and {@code user.graphqls}; clients switch on the code, never the message.
 */
public class BusinessException extends RuntimeException {
    private final String code;
    private final Map<String, Object> extensions;

    public BusinessException(String code, String message) {
        this(code, message, Map.of());
    }

    /** @param more further extensions, e.g. confirmationCodes of MAINTENANCE_CONFLICT (P6) */
    public BusinessException(String code, String message, Map<String, Object> more) {
        super(message);
        this.code = code;
        this.extensions = new LinkedHashMap<>(Map.of("code", code));
        this.extensions.putAll(more);
    }

    public Map<String, Object> getExtensions() {
        return extensions;
    }

    public String getCode() {
        return code;
    }
}
