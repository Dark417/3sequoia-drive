package com.sequoiadrive.gateway;

import static java.nio.charset.StandardCharsets.UTF_8;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.util.ArrayList;
import java.util.List;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;

/**
 * What every RateLimitCounterStore must do (2python: tests/unit/ratelimit_contract.py), run against the in-process
 * store and against LocalCacheCounterStore talking HTTP to a fake local-cache on the same clock. A Redis store (P8)
 * gets its own nested class here.
 */
class CounterStoreContractTest {
    abstract static class Contract {
        long now;
        RateLimitCounterStore store;

        abstract RateLimitCounterStore newStore();

        @BeforeEach
        void fresh() throws Exception {
            now = 0;
            store = newStore();
        }

        void advance(long ms) {
            now += ms;
        }

        Decision call(String key, Rule... rules) {
            return store.recordAndAllow(key, List.of(rules));
        }

        @Test
        void allowsUpToTheLimitThenRefusesUntilTheOldestLeaves() {
            for (int i = 0; i < 3; i++) {
                assertEquals(Decision.ALLOWED, call("k", new Rule(3, 1000)));
                advance(100);
            }
            assertEquals(new Decision(false, 700), call("k", new Rule(3, 1000)));
        }

        @Test
        void recoversExactlyWhenTheWindowSlidesPast() {
            Rule r = new Rule(2, 1000);
            assertTrue(call("k", r).allowed());
            advance(400);
            assertTrue(call("k", r).allowed());
            advance(599);
            assertEquals(new Decision(false, 1), call("k", r));
            advance(1);
            assertTrue(call("k", r).allowed());
            assertEquals(new Decision(false, 400), call("k", r));
        }

        @Test
        void theWindowBoundaryDoesNotLetTwiceTheLimitThrough() {
            Rule r = new Rule(5, 1000);
            advance(900);
            for (int i = 0; i < 5; i++) {
                assertTrue(call("k", r).allowed());
            }
            advance(200);
            assertEquals(new Decision(false, 800), call("k", r));
            advance(799);
            assertFalse(call("k", r).allowed());
            advance(1);
            for (int i = 0; i < 5; i++) {
                assertTrue(call("k", r).allowed());
            }
            assertFalse(call("k", r).allowed());
        }

        @Test
        void refusedRequestsAreNotRecorded() {
            Rule r = new Rule(3, 1000);
            for (int i = 0; i < 3; i++) {
                assertTrue(call("k", r).allowed());
            }
            for (int i = 0; i < 100; i++) {
                advance(5);
                assertFalse(call("k", r).allowed());
            }
            advance(500);
            for (int i = 0; i < 3; i++) {
                assertTrue(call("k", r).allowed());
            }
        }

        @Test
        void keysAndBothRulesAreSeparate() {
            Rule sustained = new Rule(4, 60_000);
            Rule burst = new Rule(2, 1000);
            assertTrue(call("a", sustained, burst).allowed());
            assertTrue(call("a", sustained, burst).allowed());
            assertEquals(new Decision(false, 1000), call("a", sustained, burst));
            assertTrue(call("b", sustained, burst).allowed());
            advance(1000);
            assertTrue(call("a", sustained, burst).allowed());
            assertTrue(call("a", sustained, burst).allowed());
            assertEquals(new Decision(false, 59_000), call("a", sustained, burst));
        }
    }

    @Nested
    class InProcess extends Contract {
        @Override
        RateLimitCounterStore newStore() {
            return new RateLimitCounterStore.InProcess(() -> now);
        }
    }

    @Nested
    class LocalCache extends Contract {
        private final List<HttpServer> servers = new ArrayList<>();

        @Override
        RateLimitCounterStore newStore() {
            return new LocalCacheCounterStore(new LocalCacheClient(FakeLocalCache.start(servers, () -> now),
                    LocalCacheClient.defaultClient(), () -> 0.0));
        }

        @AfterEach
        void stop() {
            servers.forEach(s -> s.stop(0));
        }
    }

    /** P8: against a real Redis, only when REDIS_URL is set (`REDIS_URL=redis://localhost:6379/15 ./gradlew
     * :api-gateway:test`). Every key has a random prefix of this test; only those are deleted. */
    @Nested
    @org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable(named = "REDIS_URL", matches = ".+")
    class Redis extends Contract {
        private final String prefix = "test:" + java.util.UUID.randomUUID() + ":";
        private final List<RedisCounterStore> stores = new ArrayList<>();

        @Override
        RateLimitCounterStore newStore() {
            RedisCounterStore s = new RedisCounterStore(System.getenv("REDIS_URL"), prefix, () -> 1_700_000_000_000L + now, () -> 0.0);
            stores.add(s);
            // An unreachable Redis fails the test here: the store itself would allow.
            assertEquals("PONG", s.redis().execute((org.springframework.data.redis.core.RedisCallback<String>) c -> c.ping()));
            return s;
        }

        @AfterEach
        void clean() {
            RedisCounterStore s = stores.get(0);
            s.redis().delete(s.redis().keys(prefix + "*"));
            stores.forEach(RedisCounterStore::close);
        }

        @Test
        void twoStoresCountTogetherOnTheClockOfRedisAndTheKeyExpires() {
            RedisCounterStore a = new RedisCounterStore(System.getenv("REDIS_URL"), prefix, null, () -> 0.0);
            RedisCounterStore b = new RedisCounterStore(System.getenv("REDIS_URL"), prefix, null, () -> 0.0);
            stores.add(a);
            stores.add(b);
            List<Rule> rules = List.of(new Rule(4, 60_000), new Rule(10, 1000));
            List<Boolean> allowed = new ArrayList<>();
            for (RedisCounterStore s : List.of(a, b, a, b, a, b)) {
                allowed.add(s.recordAndAllow("k", rules).allowed());
            }
            assertEquals(List.of(true, true, true, true, false, false), allowed);
            Long ttl = a.redis().getExpire(prefix + "k", java.util.concurrent.TimeUnit.MILLISECONDS);
            assertTrue(ttl > 0 && ttl <= 60_000, "ttl " + ttl);
        }
    }

    @Test
    void redisThatDoesNotAnswerAllowsTheRequestAndIsNotAskedAgainDuringTheCoolDown() throws IOException {
        int closed;
        try (java.net.ServerSocket s = new java.net.ServerSocket(0, 1, InetAddress.getLoopbackAddress())) {
            closed = s.getLocalPort();
        }
        double[] clock = {0.0};
        try (RedisCounterStore store = new RedisCounterStore("redis://127.0.0.1:" + closed, "rl:", null, () -> clock[0])) {
            assertEquals(Decision.ALLOWED, store.recordAndAllow("k", List.of(new Rule(1, 1000))));
            long before = System.nanoTime();
            for (int i = 0; i < 1000; i++) {
                assertEquals(Decision.ALLOWED, store.recordAndAllow("k", List.of(new Rule(1, 1000))));
            }
            assertTrue(System.nanoTime() - before < 500_000_000L, "1000 calls during the cool-down asked Redis");
        }
    }

    /** local-cache's /v1/record over HTTP, counting with this module's SlidingWindowLog on the test's clock. */
    static final class FakeLocalCache {
        private static final ObjectMapper JSON = new ObjectMapper();

        static String start(List<HttpServer> servers, java.util.function.LongSupplier clockMs) {
            SlidingWindowLog log = new SlidingWindowLog();
            try {
                HttpServer server = HttpServer.create(new InetSocketAddress(InetAddress.getLoopbackAddress(), 0), 0);
                server.createContext("/v1/record", x -> {
                    JsonNode body = JSON.readTree(x.getRequestBody());
                    List<Rule> rules = new ArrayList<>();
                    body.get("rules").forEach(r -> rules.add(new Rule(r.get("limit").asLong(), r.get("window_ms").asLong())));
                    Decision d;
                    synchronized (log) {
                        d = log.recordAndAllow(body.get("key").asText(), rules, clockMs.getAsLong());
                    }
                    byte[] out = ("{\"allowed\": " + d.allowed() + ", \"retry_after_ms\": " + d.retryAfterMs() + "}").getBytes(UTF_8);
                    x.getResponseHeaders().add("content-type", "application/json");
                    x.sendResponseHeaders(200, out.length);
                    x.getResponseBody().write(out);
                    x.close();
                });
                server.start();
                servers.add(server);
                return "http://127.0.0.1:" + server.getAddress().getPort();
            } catch (IOException e) {
                throw new IllegalStateException(e);
            }
        }
    }
}
