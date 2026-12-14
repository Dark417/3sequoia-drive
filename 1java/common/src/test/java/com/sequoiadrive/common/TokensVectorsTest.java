package com.sequoiadrive.common;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.stream.Stream;
import org.junit.jupiter.api.DynamicTest;
import org.junit.jupiter.api.TestFactory;

/** Card P4-F4-T6 (A): `Tokens` answers like 2python's verify_token on every one of the edge's token vectors (api-gateway's tokens.json). */
class TokensVectorsTest {
    /** EdgeTestSupport.SECRET and TOKEN_NOW in api-gateway's tests (make_vectors.py). */
    private static final String SECRET = "edge-test-secret-" + "x".repeat(32);
    private static final Instant NOW = Instant.parse("2040-01-01T00:00:00.500Z");

    @TestFactory
    Stream<DynamicTest> edgeTokenVectors() throws IOException {
        JsonNode cases = new ObjectMapper().readTree(Files.readString(Path.of("../api-gateway/src/test/resources/vectors/tokens.json")));
        assertTrue(cases.size() >= 130, "cases: " + cases.size());
        Tokens tokens = new Tokens(SECRET);
        List<DynamicTest> tests = new ArrayList<>();
        for (JsonNode c : cases) {
            tests.add(DynamicTest.dynamicTest(c.get("name").asText(), () -> {
                String header = c.get("authorization").asText();
                String sub = header.isEmpty() ? null : tokens.verify(Bearer.token(header), NOW);
                assertEquals(c.get("sub").isNull() ? null : c.get("sub").asText(), sub, header);
            }));
        }
        return tests.stream();
    }
}
