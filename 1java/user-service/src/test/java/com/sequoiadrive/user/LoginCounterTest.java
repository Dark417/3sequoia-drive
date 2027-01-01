package com.sequoiadrive.user;

import static java.nio.charset.StandardCharsets.UTF_8;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.sequoiadrive.common.LocalCacheClient;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.function.IntFunction;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;

/** The login counter: in-process rules, and the local-cache client's fail-open and cool-down (as 2python's store). */
class LoginCounterTest {
    private static final List<LoginCounter.Rule> LOGIN = List.of(new LoginCounter.Rule(10, 60_000), new LoginCounter.Rule(10, 1000));
    private final List<HttpServer> servers = new ArrayList<>();
    private final double[] now = {100.0};

    @AfterEach
    void stop() {
        servers.forEach(s -> s.stop(0));
    }

    /** A fake local-cache: request n gets reply.apply(n) (a status, or -1 to wait for `gate` then answer allowed). */
    private String fake(AtomicInteger requests, IntFunction<Integer> reply, CountDownLatch gate) throws IOException {
        HttpServer server = HttpServer.create(new InetSocketAddress(InetAddress.getLoopbackAddress(), 0), 0);
        server.setExecutor(Executors.newVirtualThreadPerTaskExecutor());
        server.createContext("/v1/record", (HttpExchange x) -> {
            x.getRequestBody().readAllBytes();
            int status = reply.apply(requests.getAndIncrement());
            if (status == -1) {
                try {
                    gate.await(5, TimeUnit.SECONDS);
                } catch (InterruptedException e) {
                    Thread.currentThread().interrupt();
                }
                status = 200;
            }
            byte[] body = "{\"allowed\": true, \"retry_after_ms\": 0}".getBytes(UTF_8);
            x.sendResponseHeaders(status, body.length);
            x.getResponseBody().write(body);
            x.close();
        });
        server.start();
        servers.add(server);
        return "http://127.0.0.1:" + server.getAddress().getPort();
    }

    private LoginCounter.LocalCache store(String url) {
        return new LoginCounter.LocalCache(new LocalCacheClient(url, LocalCacheClient.defaultClient(), () -> now[0]), LOGIN);
    }

    /** P8: against a real Redis, only when REDIS_URL is set. Every key has a random prefix of this test. */
    @Test
    @org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable(named = "REDIS_URL", matches = ".+")
    void redisRefusesThe11thAndDoesNotRecordRefusals() {
        long[] ms = {1_700_000_000_000L};
        String prefix = "test:" + java.util.UUID.randomUUID() + ":";
        try (RedisLoginCounter c = new RedisLoginCounter(System.getenv("REDIS_URL"), LOGIN, prefix, () -> ms[0], () -> 0.0)) {
            assertEquals("PONG", c.redis().execute((org.springframework.data.redis.core.RedisCallback<String>) r -> r.ping()));
            try {
                for (int i = 0; i < 10; i++) {
                    assertTrue(c.allow("k"), "attempt " + i);
                    ms[0] += 1000;
                }
                assertFalse(c.allow("k"));
                assertTrue(c.allow("other"));
                ms[0] = 1_700_000_060_000L;
                assertTrue(c.allow("k"));
                assertFalse(c.allow("k"));
            } finally {
                c.redis().delete(c.redis().keys(prefix + "*"));
            }
        }
    }

    @Test
    void redisThatDoesNotAnswerAllowsTheAttempt() throws IOException {
        int closed;
        try (java.net.ServerSocket s = new java.net.ServerSocket(0, 1, java.net.InetAddress.getLoopbackAddress())) {
            closed = s.getLocalPort();
        }
        try (RedisLoginCounter c = new RedisLoginCounter("redis://127.0.0.1:" + closed, LOGIN, "rl:", null, () -> 0.0)) {
            for (int i = 0; i < 20; i++) {
                assertTrue(c.allow("k"));
            }
        }
    }

    @Test
    void inProcessRefusesThe11thAndDoesNotRecordRefusals() {
        long[] ms = {0};
        LoginCounter.InProcess c = new LoginCounter.InProcess(LOGIN, () -> ms[0]);
        for (int i = 0; i < 10; i++) {
            assertTrue(c.allow("k"), "attempt " + i);
            ms[0] += 1000; // one per second: the burst rule never bites
        }
        assertFalse(c.allow("k"));
        assertTrue(c.allow("other"));
        ms[0] = 60_000; // the first attempt (t = 0) has left the window, refusals were never recorded
        assertTrue(c.allow("k"));
        assertFalse(c.allow("k"));
    }

    @Test
    void aFailureAllowsAndStartsACoolDownWithoutRequests() throws IOException {
        AtomicInteger requests = new AtomicInteger();
        LoginCounter.LocalCache c = store(fake(requests, n -> 500, null));
        for (int i = 0; i < 20; i++) {
            assertTrue(c.allow("k"));
            now[0] += 0.1;
        }
        assertEquals(1, requests.get());
        now[0] += LocalCacheClient.COOL_DOWN_S;
        assertTrue(c.allow("k"));
        assertEquals(2, requests.get());
    }

    @Test
    void anUnreachableServiceAllows() {
        assertTrue(store("http://127.0.0.1:9").allow("k"));
    }

    @Test
    void aSuccessSentBeforeAFailureKeepsTheCoolDown() throws Exception {
        AtomicInteger requests = new AtomicInteger();
        CountDownLatch gate = new CountDownLatch(1);
        LoginCounter.LocalCache c = store(fake(requests, n -> n == 0 ? -1 : n == 1 ? 500 : 200, gate));
        CompletableFuture<Boolean> first = CompletableFuture.supplyAsync(() -> c.allow("k"));
        while (requests.get() < 1) {
            Thread.sleep(5);
        }
        assertTrue(c.allow("k")); // request 1 fails: cool-down until t = 105
        gate.countDown();
        assertTrue(first.get(5, TimeUnit.SECONDS)); // request 0 succeeds after the failure
        assertTrue(c.allow("k"));
        assertEquals(2, requests.get()); // still cooling down: no new request
    }
}
