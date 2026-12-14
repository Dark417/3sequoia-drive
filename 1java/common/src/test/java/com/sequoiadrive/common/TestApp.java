package com.sequoiadrive.common;

import com.netflix.graphql.dgs.DgsComponent;
import com.netflix.graphql.dgs.DgsEntityFetcher;
import com.netflix.graphql.dgs.DgsMutation;
import com.netflix.graphql.dgs.DgsQuery;
import com.netflix.graphql.dgs.InputArgument;
import java.time.Instant;
import java.util.Map;
import org.springframework.boot.autoconfigure.SpringBootApplication;

/** A subgraph with a test schema (src/test/resources/schema/test.graphqls) for the GraphQL tests of common. */
@SpringBootApplication
public class TestApp {
    @DgsComponent
    public static class Fetchers {
        @DgsQuery
        Instant echo(@InputArgument Instant at) {
            return at;
        }

        @DgsQuery
        String fail(@InputArgument String code) {
            throw new BusinessException(code, "failed with " + code);
        }

        @DgsQuery
        String boom() {
            throw new IllegalStateException("unexpected");
        }

        @DgsMutation
        String touch() {
            return "touched";
        }

        /** Every Thing is unknown: _entities must answer null for it, not an error. */
        @DgsEntityFetcher(name = "Thing")
        public Object thing(Map<String, Object> values) {
            return null;
        }
    }
}
