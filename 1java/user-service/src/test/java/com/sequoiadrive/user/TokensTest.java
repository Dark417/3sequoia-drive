package com.sequoiadrive.user;

import com.sequoiadrive.common.Tokens;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertThrows;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.time.OffsetDateTime;
import org.junit.jupiter.api.Test;

class TokensTest {
    private static final ObjectMapper JSON = new ObjectMapper();

    private static JsonNode vectors() throws Exception {
        try (InputStream in = TokensTest.class.getResourceAsStream("/vectors/tokens_python.json")) {
            return JSON.readTree(in);
        }
    }

    @Test
    void pythonTokensGetPythonsAnswer() throws Exception {
        JsonNode v = vectors();
        Tokens tokens = new Tokens(v.get("secret").asText());
        assertEquals(11, v.get("cases").size());
        for (JsonNode c : v.get("cases")) {
            Instant now = OffsetDateTime.parse(c.get("now").asText()).toInstant();
            String expected = c.get("sub").isNull() ? null : c.get("sub").asText();
            assertEquals(expected, tokens.verify(c.get("token").asText(), now), c.get("name").asText());
        }
    }

    @Test
    void javaTokenRoundTripsAndExpires() {
        Tokens tokens = new Tokens("test-secret-for-vectors-0123456789abcdef");
        Instant now = Instant.parse("2026-12-10T12:00:00Z");
        String t = tokens.issue("42", now);
        assertEquals("42", tokens.verify(t, now));
        assertEquals("42", tokens.verify(t, now.plusSeconds(86_399)));
        assertNull(tokens.verify(t, now.plusSeconds(86_400)));
        assertNull(tokens.verify(null, now));
        assertNull(tokens.verify("", now));
    }

    /** Review PR #2 round 2: only HS256, even when the secret is long enough for HS384 or HS512 (as in 2python and the edge). */
    @Test
    void otherHmacAlgorithmsAreRefused() {
        String secret = "s".repeat(64);
        Tokens tokens = new Tokens(secret);
        javax.crypto.SecretKey key = io.jsonwebtoken.security.Keys.hmacShaKeyFor(secret.getBytes(java.nio.charset.StandardCharsets.UTF_8));
        Instant now = Instant.parse("2026-12-10T12:00:00Z");
        for (io.jsonwebtoken.security.MacAlgorithm alg : java.util.List.of(io.jsonwebtoken.Jwts.SIG.HS384, io.jsonwebtoken.Jwts.SIG.HS512)) {
            String t = io.jsonwebtoken.Jwts.builder().subject("42").issuedAt(java.util.Date.from(now))
                    .expiration(java.util.Date.from(now.plusSeconds(3600))).signWith(key, alg).compact();
            assertNull(tokens.verify(t, now), alg.getId());
        }
        assertEquals("42", tokens.verify(tokens.issue("42", now), now));
    }

    @Test
    void shortOrMissingSecretIsRefused() {
        assertThrows(IllegalArgumentException.class, () -> new Tokens(null));
        assertThrows(IllegalArgumentException.class, () -> new Tokens("x".repeat(31)));
    }

    /** Writes a Java-issued token and hash for scripts/probes/verify_java_vectors.py, which checks them with 2python's code. */
    @Test
    void writeJavaVectorsForPythonProbe() throws Exception {
        String secret = "test-secret-for-vectors-0123456789abcdef";
        Instant now = Instant.parse("2026-12-10T12:00:00Z");
        ObjectNode out = JSON.createObjectNode();
        out.put("secret", secret);
        out.put("now", now.toString());
        out.put("sub", "42");
        out.put("token", new Tokens(secret).issue("42", now));
        out.put("password", "correct horse battery");
        out.put("hash", PasswordHashing.hash("correct horse battery"));
        Path file = Path.of("build", "probe", "java_vectors.json");
        Files.createDirectories(file.getParent());
        JSON.writerWithDefaultPrettyPrinter().writeValue(file.toFile(), out);
    }
}
