package com.sequoiadrive.common;

/**
 * A business error: thrown from a data fetcher, it becomes one GraphQL error whose {@code extensions} is exactly
 * {@code {"code": code}} (see {@link GraphQlErrors}). The codes are listed in the header of
 * {@code contracts/graphql/booking.graphqls} and {@code user.graphqls}; clients switch on the code, never the message.
 */
public class BusinessException extends RuntimeException {
    private final String code;

    public BusinessException(String code, String message) {
        super(message);
        this.code = code;
    }

    public String getCode() {
        return code;
    }
}
