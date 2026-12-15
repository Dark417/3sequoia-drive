package com.sequoiadrive.user;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.InputStream;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.function.BooleanSupplier;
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
        String stored = PasswordHashing.hash("correct horse battery"); // a real hash, so verify runs Argon2
        int free = PasswordHashing.freeSlots();
        var release = new CountDownLatch(1);
        try (var pool = Executors.newVirtualThreadPerTaskExecutor()) {
            try {
                for (int i = 0; i < free; i++) { // every slot is taken (review PR #2 round 5)
                    pool.submit(() -> PasswordHashing.limited(() -> hold(release)));
                }
                await(() -> PasswordHashing.freeSlots() == 0);
                var register = pool.submit(() -> PasswordHashing.hash("correct horse battery"));
                var login = pool.submit(() -> PasswordHashing.verify(stored, "correct horse battery"));
                await(() -> PasswordHashing.waiting() == 2); // both kinds queue for the same slots
                assertFalse(register.isDone() || login.isDone());
                release.countDown();
                assertTrue(PasswordHashing.verify(register.get(), "correct horse battery"));
                assertTrue(login.get());
            } finally {
                release.countDown();
            }
        }
        PasswordHashing.verify("not-a-hash", "x");
        assertEquals(free, PasswordHashing.freeSlots()); // every slot came back, also after a failed verify
    }

    private static boolean hold(CountDownLatch until) {
        try {
            return until.await(60, TimeUnit.SECONDS);
        } catch (InterruptedException e) {
            throw new IllegalStateException(e);
        }
    }

    private static void await(BooleanSupplier condition) throws InterruptedException {
        long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(20);
        while (!condition.getAsBoolean()) {
            assertTrue(System.nanoTime() < deadline, "waited 20 s; a call that skips the limit never queues");
            Thread.sleep(5);
        }
    }

    @Test
    void garbageHashIsFalse() {
        assertFalse(PasswordHashing.verify("not-a-hash", "x"));
        assertFalse(PasswordHashing.verify("", "x"));
    }
}
