package com.sequoiadrive.localcache;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.List;
import org.junit.jupiter.api.Test;

/** Hand-written cases ported from 2python's test_ratelimit_log.py and the store contract; VectorsTest has the machine-made ones. */
class SlidingWindowLogTest {
    private static final Decision OK = Decision.ALLOWED;

    private static List<Rule> rules(long... pairs) {
        return java.util.stream.IntStream.range(0, pairs.length / 2).mapToObj(i -> new Rule(pairs[2 * i], pairs[2 * i + 1])).toList();
    }

    @Test
    void aStampExactlyWindowMsOldIsOutsideOneMsNewerIsInside() {
        SlidingWindowLog log = new SlidingWindowLog();
        assertEquals(OK, log.recordAndAllow("k", rules(1, 1000), 5000));
        assertEquals(new Decision(false, 1), log.recordAndAllow("k", rules(1, 1000), 5999));
        assertEquals(OK, log.recordAndAllow("k", rules(1, 1000), 6000));
    }

    @Test
    void retryAfterIsTheLatestOfTheViolatedRules() {
        SlidingWindowLog log = new SlidingWindowLog();
        List<Rule> r = rules(2, 10_000, 1, 1000);
        assertTrue(log.recordAndAllow("k", r, 0).allowed());
        assertTrue(log.recordAndAllow("k", r, 1000).allowed());
        assertEquals(new Decision(false, 8500), log.recordAndAllow("k", r, 1500)); // burst frees at 2000, sustained at 10000
    }

    @Test
    void refusedRequestsAreNotRecorded() {
        SlidingWindowLog log = new SlidingWindowLog();
        List<Rule> r = rules(3, 1000);
        for (int i = 0; i < 3; i++) {
            assertTrue(log.recordAndAllow("k", r, 0).allowed());
        }
        for (int t = 5; t < 500; t += 5) {
            assertTrue(!log.recordAndAllow("k", r, t).allowed());
        }
        for (int i = 0; i < 3; i++) { // only the three allowed requests ever counted
            assertTrue(log.recordAndAllow("k", r, 1000).allowed());
        }
    }

    @Test
    void noRulesAllowsAndKeepsNothing() {
        SlidingWindowLog log = new SlidingWindowLog();
        assertEquals(OK, log.recordAndAllow("k", List.of(), 0));
        assertEquals(0, log.keyCount());
    }

    @Test
    void idleKeysAreDeletedOnceTheirStampsExpire() {
        SlidingWindowLog log = new SlidingWindowLog();
        for (int i = 0; i < 200; i++) {
            log.recordAndAllow("idle" + i, rules(1, 1000), 0);
        }
        for (int i = 0; i < 300; i++) {
            log.recordAndAllow("busy", rules(1000, 1000), 5000);
        }
        assertEquals(1, log.keyCount());
    }

    @Test
    void oneOffKeysAreSweptWhileAnotherKeyStaysAlive() {
        // Review PR #2 finding 3: with a live key and a new key on every call, the sweep threshold was never reached.
        SlidingWindowLog log = new SlidingWindowLog();
        log.recordAndAllow("alive", rules(10, 60_000), 0);
        for (int now = 1; now < 5000; now++) {
            log.recordAndAllow("once-" + now, rules(10, 1000), now);
        }
        assertTrue(log.keyCount() < 2500, "keys kept: " + log.keyCount()); // before the fix all 5000 stayed
    }

    @Test
    void rulesMustBePositive() {
        assertThrows(IllegalArgumentException.class, () -> new Rule(0, 1000));
        assertThrows(IllegalArgumentException.class, () -> new Rule(1, 0));
    }
}
