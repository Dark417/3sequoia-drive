package com.sequoiadrive.gateway;

import static java.nio.charset.StandardCharsets.UTF_8;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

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

/** The edge's local-cache client when the service misbehaves (Codex Review P3 finding 4, review PR #2 round 2). */
class LocalCacheCounterStoreTest {
    private static final List<Rule> RULES = List.of(new Rule(1, 1000));
    private final List<HttpServer> servers = new ArrayList<>();
    private final double[] now = {100.0};

    @AfterEach
    void stop() {
        servers.forEach(s -> s.stop(0));
    }

    /** A fake local-cache: request n waits `delayMs.apply(n)` ms (-1: until `gate` opens) and answers `status.apply(n)`. */
    private String fake(AtomicInteger requests, IntFunction<Integer> status, IntFunction<Integer> delayMs, CountDownLatch gate)
            throws IOException {
        HttpServer server = HttpServer.create(new InetSocketAddress(InetAddress.getLoopbackAddress(), 0), 100);
        server.setExecutor(Executors.newVirtualThreadPerTaskExecutor());
        server.createContext("/v1/record", x -> {
            x.getRequestBody().readAllBytes();
            int n = requests.getAndIncrement();
            try {
                int delay = delayMs.apply(n);
                if (delay < 0) {
                    gate.await(10, TimeUnit.SECONDS);
                } else {
                    Thread.sleep(delay);
                }
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
            }
            byte[] body = "{\"allowed\": true, \"retry_after_ms\": 0}".getBytes(UTF_8);
            try {
                x.sendResponseHeaders(status.apply(n), body.length);
                x.getResponseBody().write(body);
            } catch (IOException gone) {
                // the client gave up
            }
            x.close();
        });
        server.start();
        servers.add(server);
        return "http://127.0.0.1:" + server.getAddress().getPort();
    }

    private LocalCacheCounterStore store(String url) {
        return new LocalCacheCounterStore(new LocalCacheClient(url, LocalCacheClient.defaultClient(), () -> now[0]));
    }

    private static List<CompletableFuture<Decision>> concurrently(LocalCacheCounterStore store, int n) {
        List<CompletableFuture<Decision>> calls = new ArrayList<>();
        var pool = Executors.newVirtualThreadPerTaskExecutor();
        for (int i = 0; i < n; i++) {
            calls.add(CompletableFuture.supplyAsync(() -> store.recordAndAllow("k", RULES), pool));
        }
        return calls;
    }

    @Test
    void aFailureAllowsAndCoolsDownFor5SecondsThenOneTryRecovers() throws IOException {
        AtomicInteger requests = new AtomicInteger();
        LocalCacheCounterStore s = store(fake(requests, n -> n == 0 ? 500 : 200, n -> 0, null));
        for (int i = 0; i < 20; i++) {
            assertTrue(s.recordAndAllow("k", RULES).allowed());
            now[0] += 0.1;
        }
        assertEquals(1, requests.get());
        now[0] += LocalCacheClient.COOL_DOWN_S;
        s.recordAndAllow("k", RULES);
        s.recordAndAllow("k", RULES);
        assertEquals(3, requests.get()); // the probe succeeded: every call asks again
    }

    @Test
    void callsQueuedBeforeAFailureSendNoRequest() throws Exception {
        AtomicInteger requests = new AtomicInteger();
        CountDownLatch never = new CountDownLatch(1);
        LocalCacheCounterStore s = store(fake(requests, n -> 200, n -> -1, never)); // no answer: every call times out
        List<CompletableFuture<Decision>> calls = concurrently(s, 30);
        for (CompletableFuture<Decision> c : calls) {
            assertTrue(c.get(10, TimeUnit.SECONDS).allowed());
        }
        assertEquals(LocalCacheClient.MAX_CONCURRENT, requests.get()); // the other 20 waited here and saw the cool-down
        never.countDown();
    }

    @Test
    void onlyOneCallProbesAfterTheCoolDown() throws Exception {
        AtomicInteger requests = new AtomicInteger();
        CountDownLatch gate = new CountDownLatch(1);
        LocalCacheCounterStore s = store(fake(requests, n -> n == 0 ? 500 : 200, n -> n == 1 ? -1 : 0, gate));
        s.recordAndAllow("k", RULES); // fails: cool-down until t = 105
        now[0] += LocalCacheClient.COOL_DOWN_S;
        List<CompletableFuture<Decision>> calls = concurrently(s, 20);
        while (requests.get() < 2) {
            Thread.sleep(5);
        }
        Thread.sleep(200);
        assertEquals(2, requests.get()); // the failed call and one probe
        assertEquals(19, calls.stream().filter(CompletableFuture::isDone).count()); // the others were allowed at once
        gate.countDown();
        CompletableFuture.allOf(calls.toArray(CompletableFuture[]::new)).get(5, TimeUnit.SECONDS);
        s.recordAndAllow("k", RULES);
        assertEquals(3, requests.get()); // the probe succeeded: normal counting again
    }

    @Test
    void waitingForASlotIsNotAFailure() throws Exception {
        AtomicInteger requests = new AtomicInteger();
        LocalCacheCounterStore s = store(fake(requests, n -> 200, n -> 600, null)); // each answer takes 0.6 s
        List<CompletableFuture<Decision>> calls = concurrently(s, 20); // the second ten wait 0.6 s, then take 0.6 s
        for (CompletableFuture<Decision> c : calls) {
            c.get(10, TimeUnit.SECONDS);
        }
        assertEquals(20, requests.get());
        s.recordAndAllow("k", RULES);
        assertEquals(21, requests.get()); // no cool-down was started
    }

    @Test
    void aSuccessSentBeforeAFailureKeepsTheCoolDown() throws Exception {
        AtomicInteger requests = new AtomicInteger();
        CountDownLatch gate = new CountDownLatch(1);
        LocalCacheCounterStore s = store(fake(requests, n -> n == 1 ? 500 : 200, n -> n == 0 ? -1 : 0, gate));
        CompletableFuture<Decision> first = CompletableFuture.supplyAsync(() -> s.recordAndAllow("k", RULES));
        while (requests.get() < 1) {
            Thread.sleep(5);
        }
        s.recordAndAllow("k", RULES); // request 1 fails
        gate.countDown();
        first.get(5, TimeUnit.SECONDS); // request 0 succeeds after the failure
        s.recordAndAllow("k", RULES);
        assertEquals(2, requests.get());
    }

    @Test
    void aRefusalCarriesRetryAfter() throws IOException {
        HttpServer server = HttpServer.create(new InetSocketAddress(InetAddress.getLoopbackAddress(), 0), 0);
        server.createContext("/v1/record", x -> {
            byte[] body = "{\"allowed\": false, \"retry_after_ms\": 1500}".getBytes(UTF_8);
            x.sendResponseHeaders(200, body.length);
            x.getResponseBody().write(body);
            x.close();
        });
        server.start();
        servers.add(server);
        assertEquals(new Decision(false, 1500), store("http://127.0.0.1:" + server.getAddress().getPort()).recordAndAllow("k", RULES));
    }

    @Test
    void oneOffKeysAreSweptWhileAnotherKeyStaysAlive() {
        // Codex Review P3 finding 3, for this module's copy of SlidingWindowLog (the in_process store).
        SlidingWindowLog log = new SlidingWindowLog();
        log.recordAndAllow("alive", List.of(new Rule(10, 60_000)), 0);
        for (int t = 1; t < 5000; t++) {
            log.recordAndAllow("once-" + t, List.of(new Rule(10, 1000)), t);
        }
        assertTrue(log.keyCount() < 2500, "keys kept: " + log.keyCount());
    }

    /** P4 eval finding 6: this module's LocalCacheClient is a copy of common's; their code must stay the same. */
    @Test
    void theCopyMatchesCommon() throws IOException {
        java.nio.file.Path here = java.nio.file.Path.of("src/main/java/com/sequoiadrive/gateway/LocalCacheClient.java");
        java.nio.file.Path common = java.nio.file.Path.of("../common/src/main/java/com/sequoiadrive/common/LocalCacheClient.java");
        assertEquals(code(java.nio.file.Files.readString(common)), code(java.nio.file.Files.readString(here)));
    }

    /** The class body without comments, package and visibility of the class itself. */
    private static String code(String source) {
        String body = source.substring(source.indexOf("final class LocalCacheClient"));
        return body.replaceAll("(?s)/\\*.*?\\*/", "").replaceAll("//[^\\n]*", "").replaceAll("\\s+", " ");
    }
}
