package com.sequoiadrive.user;

import java.util.concurrent.Semaphore;
import java.util.function.Supplier;
import org.springframework.security.crypto.argon2.Argon2PasswordEncoder;

/**
 * Argon2id hashing with argon2-cffi's defaults (2python `PasswordHasher()`): PHC string, salt 16, hash 32, m=65536, t=3, p=4.
 * Each hash or verify holds about 64 MiB, so register and login share one limit sized by a memory budget: half the heap
 * (review PR #2 round 3: about 8 at once exhausted a 512 MiB heap). Calls over the limit wait their turn.
 */
public final class PasswordHashing {

    static final long MEMORY_PER_CALL = 64L * 1024 * 1024; // m=65536 KiB
    private static final Argon2PasswordEncoder ENCODER = new Argon2PasswordEncoder(16, 32, 4, 65536, 3);
    private static final Semaphore SLOTS = new Semaphore(slotsFor(Runtime.getRuntime().maxMemory()), true);

    private PasswordHashing() {
    }

    /** How many Argon2 calls may run at once with `maxHeap` bytes: half the heap, at least one. */
    static int slotsFor(long maxHeap) {
        return (int) Math.max(1, Math.min(Integer.MAX_VALUE, maxHeap / 2 / MEMORY_PER_CALL));
    }

    static int freeSlots() {
        return SLOTS.availablePermits();
    }

    /** Calls queued for a slot (for the test). */
    static int waiting() {
        return SLOTS.getQueueLength();
    }

    public static String hash(String password) {
        return limited(() -> ENCODER.encode(password));
    }

    /** False for a wrong password and for a string that is not an Argon2 hash, as 2python's verify_password. */
    public static boolean verify(String hash, String password) {
        try {
            return limited(() -> ENCODER.matches(password, hash));
        } catch (RuntimeException e) {
            return false;
        }
    }

    static <T> T limited(Supplier<T> argon2) {
        SLOTS.acquireUninterruptibly();
        try {
            return argon2.get();
        } finally {
            SLOTS.release();
        }
    }
}
