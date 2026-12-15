package com.sequoiadrive.common;

import graphql.ExecutionResult;
import graphql.GraphQLError;
import graphql.execution.instrumentation.InstrumentationState;
import graphql.execution.instrumentation.SimplePerformantInstrumentation;
import graphql.execution.instrumentation.parameters.InstrumentationExecutionParameters;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CompletableFuture;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * A `DateTime` variable that is not RFC 3339 fails before any data fetcher, in graphql-java's variable coercion, which
 * words the message differently from graphql-core and adds {@code classification: ValidationError}. This rewrites only
 * those errors (extensions.code INVALID_DATES) to 2python's form: {@code Variable '$x' has invalid value: ...} and
 * extensions = {@code {"code": "INVALID_DATES"}} (found by scripts/probes/parity.py, P4-F5-T1).
 */
// Java/Spring-specific: DGS adds every Instrumentation bean to its GraphQL instance.
public class InvalidDatesErrors extends SimplePerformantInstrumentation {
    private static final Pattern GRAPHQL_JAVA = Pattern.compile("Variable '([^']*)' has an invalid value: (.*)", Pattern.DOTALL);

    @Override
    public CompletableFuture<ExecutionResult> instrumentExecutionResult(ExecutionResult result,
            InstrumentationExecutionParameters parameters, InstrumentationState state) {
        if (result.getErrors().stream().noneMatch(InvalidDatesErrors::isCoercionError)) {
            return CompletableFuture.completedFuture(result);
        }
        List<GraphQLError> errors = result.getErrors().stream().map(e -> isCoercionError(e) ? rewrite(e) : e).toList();
        return CompletableFuture.completedFuture(result.transform(b -> b.errors(errors)));
    }

    private static boolean isCoercionError(GraphQLError e) {
        return e.getErrorType() != null && e.getExtensions() != null && "INVALID_DATES".equals(e.getExtensions().get("code"));
    }

    private static GraphQLError rewrite(GraphQLError e) {
        Matcher m = GRAPHQL_JAVA.matcher(e.getMessage());
        String message = m.matches() ? "Variable '$" + m.group(1) + "' has invalid value: " + m.group(2) : e.getMessage();
        return new GraphQlErrors.CodedError(message, e.getLocations(), e.getPath(), Map.of("code", "INVALID_DATES"));
    }
}
