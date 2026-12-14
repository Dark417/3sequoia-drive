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
