package com.sequoiadrive.common;

import com.netflix.graphql.dgs.exceptions.DefaultDataFetcherExceptionHandler;
import com.netflix.graphql.dgs.springgraphql.autoconfig.DgsSpringGraphQLAutoConfiguration;
import graphql.execution.DataFetcherExceptionHandler;
import org.springframework.boot.autoconfigure.AutoConfiguration;
import org.springframework.boot.web.servlet.FilterRegistrationBean;
import org.springframework.context.annotation.Bean;
import org.springframework.core.Ordered;

/**
 * Wires the shared GraphQL pieces into every service that depends on {@code common}: the {@code DateTime} scalar,
 * the business-error mapping and the bad-request filter on {@code /graphql}.
 */
// Java/Spring-specific: registered in META-INF/spring/...AutoConfiguration.imports; runs before DGS so DGS keeps
// this exception handler instead of creating its own.
@AutoConfiguration(before = DgsSpringGraphQLAutoConfiguration.class)
public class CommonGraphQlAutoConfiguration {
    @Bean
    public DateTimeScalar dateTimeScalar() {
        return new DateTimeScalar();
    }

    @Bean
    public InvalidDatesErrors invalidDatesErrors() {
        return new InvalidDatesErrors();
    }

    @Bean
    public DataFetcherExceptionHandler dataFetcherExceptionHandler() {
        return new GraphQlErrors(new DefaultDataFetcherExceptionHandler());
    }

    @Bean
    public FilterRegistrationBean<GraphQlRequestFilter> graphQlRequestFilter() {
        FilterRegistrationBean<GraphQlRequestFilter> registration = new FilterRegistrationBean<>(new GraphQlRequestFilter());
        registration.addUrlPatterns("/graphql");
        registration.setOrder(Ordered.HIGHEST_PRECEDENCE);
        return registration;
    }
}
