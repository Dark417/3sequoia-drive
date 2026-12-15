package com.sequoiadrive.localcache;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.Semaphore;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalServerPort;

/** Parallel hits on one key: exactly `limit` are allowed, in the store and over real HTTP. */
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
class ConcurrencyTest {
    private static final int LIMIT = 50;
    private static final int HITS = 400;
    private static final int IN_FLIGHT = 64;
    private static final int STORE_LIMIT = 2000;
    private static final int STORE_HITS = 40_000;

    @LocalServerPort
    int port;

    @Autowired
    CounterStore realStore;

    @Test
    void parallelHitsOnTheStoreAllowExactlyTheLimit() throws Exception {
        // A stopped clock, so no stamp can leave the window during the run.
        CounterStore store = new CounterStore(() -> 1000);
        int allowed = 0;
        try (ExecutorService pool = Executors.newFixedThreadPool(16)) {
            CountDownLatch start = new CountDownLatch(1);
            List<Future<Boolean>> results = new ArrayList<>();
            for (int i = 0; i < STORE_HITS; i++) {
                results.add(pool.submit(() -> {
                    start.await();
                    return store.recordAndAllow("k", List.of(new Rule(STORE_LIMIT, 60_000))).allowed();
                }));
            }
            start.countDown();
            for (Future<Boolean> f : results) {
                allowed += f.get() ? 1 : 0;
            }
        }
        assertEquals(STORE_LIMIT, allowed);
    }

    @Test
    void parallelRequestsOverHttpAllowExactlyTheLimit() throws Exception {
        HttpClient client = HttpClient.newHttpClient();
        String body = "{\"key\":\"http-parallel\",\"rules\":[{\"limit\":" + LIMIT + ",\"window_ms\":600000}]}";
        HttpRequest req = HttpRequest.newBuilder(URI.create("http://localhost:" + port + "/v1/record"))
                .header("content-type", "application/json").POST(HttpRequest.BodyPublishers.ofString(body)).build();
        // More in flight than LIMIT (so the limit boundary is raced), fewer than Tomcat's accept backlog (100):
        // Windows refuses connects past a full backlog, where Linux queues them.
        Semaphore inFlight = new Semaphore(IN_FLIGHT);
        int allowed = 0;
        try (ExecutorService pool = Executors.newVirtualThreadPerTaskExecutor()) {
            List<Future<String>> results = new ArrayList<>();
            for (int i = 0; i < HITS; i++) {
                results.add(pool.submit(() -> {
                    inFlight.acquire();
                    try {
                        HttpResponse<String> r = client.send(req, HttpResponse.BodyHandlers.ofString());
                        assertEquals(200, r.statusCode());
                        return r.body();
                    } finally {
                        inFlight.release();
                    }
                }));
            }
            for (Future<String> f : results) {
                allowed += f.get().startsWith("{\"allowed\":true") ? 1 : 0;
            }
        }
        assertEquals(LIMIT, allowed);
    }
}
