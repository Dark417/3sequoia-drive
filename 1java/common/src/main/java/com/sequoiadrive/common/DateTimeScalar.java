package com.sequoiadrive.common;

import com.netflix.graphql.dgs.DgsScalar;
import graphql.GraphQLContext;
import graphql.execution.CoercedVariables;
import graphql.language.StringValue;
import graphql.language.Value;
import graphql.schema.Coercing;
import graphql.schema.CoercingParseLiteralException;
import graphql.schema.CoercingParseValueException;
import graphql.schema.CoercingSerializeException;
import java.time.Instant;
import java.util.Locale;
import java.util.Map;

/**
 * The {@code DateTime} scalar of every subgraph. Its description comes from the contract file, not from here.
 * Input that is not RFC 3339 (see {@link DateTimes#parse}) is a GraphQL error with {@code extensions.code}
 * {@code INVALID_DATES}, raised before any data fetcher runs.
 */
// Java/Spring-specific: DGS registers every bean annotated with @DgsScalar under that name.
@DgsScalar(name = "DateTime")
public class DateTimeScalar implements Coercing<Instant, String> {
    static final Map<String, Object> INVALID_DATES = Map.of("code", "INVALID_DATES");

    @Override
    public String serialize(Object value, GraphQLContext context, Locale locale) {
        if (value instanceof Instant instant) {
            return DateTimes.format(instant);
        }
        throw new CoercingSerializeException("DateTime fields must resolve to a java.time.Instant");
    }

    @Override
    public Instant parseValue(Object input, GraphQLContext context, Locale locale) {
        try {
            return DateTimes.parse(input instanceof String s ? s : null);
        } catch (IllegalArgumentException e) {
            throw CoercingParseValueException.newCoercingParseValueException()
                    .message(DateTimes.INVALID_MESSAGE).extensions(INVALID_DATES).build();
        }
    }

    @Override
    public Instant parseLiteral(Value<?> input, CoercedVariables variables, GraphQLContext context, Locale locale) {
        try {
            return DateTimes.parse(input instanceof StringValue s ? s.getValue() : null);
        } catch (IllegalArgumentException e) {
            throw CoercingParseLiteralException.newCoercingParseLiteralException()
                    .message(DateTimes.INVALID_MESSAGE).extensions(INVALID_DATES).build();
        }
    }

    @Override
    public Value<?> valueToLiteral(Object input, GraphQLContext context, Locale locale) {
        return StringValue.of(serialize(input, context, locale));
    }
}
