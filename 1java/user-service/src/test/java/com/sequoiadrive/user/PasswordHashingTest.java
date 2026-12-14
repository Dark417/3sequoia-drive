package com.sequoiadrive.user;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.InputStream;
import org.junit.jupiter.api.Test;

class PasswordHashingTest {

    private static JsonNode vectors() throws Exception {
        try (InputStream in = PasswordHashingTest.class.getResourceAsStream("/vectors/argon2_python.json")) {
            return new ObjectMapper().readTree(in);
        }
    }

    @Test
    void pythonHashesVerifyInJava() throws Exception {
        JsonNode v = vectors();
        assertEquals(2, v.size());
        for (JsonNode n : v) {
            assertTrue(PasswordHashing.verify(n.get("hash").asText(), n.get("password").asText()));
            assertFalse(PasswordHashing.verify(n.get("hash").asText(), n.get("password").asText() + "x"));
        }
    }

    @Test
    void javaHashUsesPythonParametersAndVerifies() {
        String h = PasswordHashing.hash("correct horse battery");
        assertTrue(h.startsWith("$argon2id$v=19$m=65536,t=3,p=4$"), h);
        assertTrue(PasswordHashing.verify(h, "correct horse battery"));
        assertFalse(PasswordHashing.verify(h, "wrong"));
    }

    @Test
    void garbageHashIsFalse() {
        assertFalse(PasswordHashing.verify("not-a-hash", "x"));
        assertFalse(PasswordHashing.verify("", "x"));
    }
}
