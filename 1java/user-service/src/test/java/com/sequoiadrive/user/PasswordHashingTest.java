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
    void registerAndLoginShareOneLimitOfHalfTheHeap() throws Exception {
        assertEquals(4, PasswordHashing.slotsFor(512L * 1024 * 1024)); // review PR #2 round 3: 8 at once broke 512 MiB
        assertEquals(1, PasswordHashing.slotsFor(64L * 1024 * 1024));
        int free = PasswordHashing.freeSlots();
        var pool = java.util.concurrent.Executors.newVirtualThreadPerTaskExecutor();
        var calls = new java.util.ArrayList<java.util.concurrent.Future<?>>();
        for (int i = 0; i < 6; i++) {
            calls.add(pool.submit(() -> PasswordHashing.hash("correct horse battery")));
            calls.add(pool.submit(() -> PasswordHashing.verify("not-a-hash", "x")));
        }
        for (var c : calls) {
            c.get();
        }
        assertEquals(free, PasswordHashing.freeSlots()); // every slot came back, also after a failed verify
    }

    @Test
    void garbageHashIsFalse() {
        assertFalse(PasswordHashing.verify("not-a-hash", "x"));
        assertFalse(PasswordHashing.verify("", "x"));
    }
}
