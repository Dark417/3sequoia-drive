package com.sequoiadrive.common;

import graphql.ErrorClassification;
import graphql.GraphQLError;
import graphql.execution.DataFetcherExceptionHandler;
import graphql.execution.DataFetcherExceptionHandlerParameters;
import graphql.execution.DataFetcherExceptionHandlerResult;
import graphql.language.SourceLocation;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CompletableFuture;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * The one place that turns a {@link BusinessException} into a GraphQL error: message, locations, path and
 * {@code extensions} = {@code {"code": ...}} (P6: plus the exception's own) and nothing else (no {@code classification}, no {@code errorType}),
 * like {@code 2python}. A business error is logged as one INFO line; anything else goes to DGS's default handler.
 */
public class GraphQlErrors implements DataFetcherExceptionHandler {
    private static final Logger log = LoggerFactory.getLogger("sequoia.graphql");

    private final DataFetcherExceptionHandler fallback;

    public GraphQlErrors(DataFetcherExceptionHandler fallback) {
        this.fallback = fallback;
    }

    @Override
    public CompletableFuture<DataFetcherExceptionHandlerResult> handleException(DataFetcherExceptionHandlerParameters p) {
        for (Throwable c = p.getException(); c != null; c = c.getCause()) {
            if (c instanceof UncodedException uncoded) { // 2python: GraphQLError(message), no extensions
                log.warn("uncoded error on {}: {}", p.getPath(), uncoded.getMessage());
                return CompletableFuture.completedFuture(DataFetcherExceptionHandlerResult.newResult(
                        new CodedError(uncoded.getMessage(), List.of(p.getSourceLocation()), p.getPath().toList(), null)).build());
            }
        }
        Throwable cause = p.getException();
        while (cause != null && !(cause instanceof BusinessException)) {
            cause = cause.getCause();
        }
        if (!(cause instanceof BusinessException business)) {
            return fallback.handleException(p);
        }
        List<Object> path = p.getPath().toList();
        log.info("business error {} on {}", business.getCode(), path.isEmpty() ? "?" : path.get(0));
        GraphQLError error = new CodedError(business.getMessage(), List.of(p.getSourceLocation()), path,
                business.getExtensions());
        return CompletableFuture.completedFuture(DataFetcherExceptionHandlerResult.newResult(error).build());
    }

    /** A GraphQL error without an error type, so the response carries only {@code extensions.code}. */
    record CodedError(String message, List<SourceLocation> locations, List<Object> path, Map<String, Object> extensions)
            implements GraphQLError {
        @Override
        public String getMessage() {
            return message;
        }

        @Override
        public List<SourceLocation> getLocations() {
            return locations;
        }

        @Override
        public List<Object> getPath() {
            return path;
        }

        @Override
        public Map<String, Object> getExtensions() {
            return extensions;
        }

        @Override
        public ErrorClassification getErrorType() {
            return null;
        }
    }
}
