package com.sequoiadrive.common;

/**
 * An error that is not a business error but whose message the client may see as is, without any extensions (no
 * code, no errorType), as 2python raises a plain {@code GraphQLError(message)}; e.g. "fleet-service is not reachable".
 */
public class UncodedException extends RuntimeException {
    public UncodedException(String message, Throwable cause) {
        super(message, cause);
    }
}
