package com.sequoiadrive.gateway;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.List;
import java.util.Set;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;

/** local: strict rotation over the healthy replicas; GET /healthz on each every 2 s, with its own client (P3 eval E1). */
final class NaiveRoundRobinBalancer implements UpstreamBalancer {
    static final Duration HEALTH_INTERVAL = Duration.ofSeconds(2);
    static final Duration HEALTH_TIMEOUT = Duration.ofSeconds(1);

    private final List<String> upstreams;
    private final Set<String> healthy = ConcurrentHashMap.newKeySet();
    private final HttpClient health;
    private int next;
    private ScheduledExecutorService timer;

    NaiveRoundRobinBalancer(List<String> upstreams, HttpClient health) {
        if (upstreams.isEmpty()) {
            throw new IllegalStateException("naive_round_robin needs GATEWAY_UPSTREAMS");
        }
        this.upstreams = List.copyOf(upstreams);
        this.healthy.addAll(upstreams);
        this.health = health;
    }

    /** The health-check client: separate from the forward client's pool, HTTP/1.1, no proxy. */
    static HttpClient healthClient() {
        return HttpClient.newBuilder()
                .version(HttpClient.Version.HTTP_1_1)
                .connectTimeout(HEALTH_TIMEOUT)
                .proxy(HttpClient.Builder.NO_PROXY)
                .build();
    }

    @Override
    public synchronized String pick(String exclude) {
        int n = upstreams.size();
        for (int i = 0; i < n; i++) {
            int idx = (next + i) % n;
            String upstream = upstreams.get(idx);
            if (healthy.contains(upstream) && !upstream.equals(exclude)) {
                next = idx + 1;
                return upstream;
            }
        }
        return null;
    }

    @Override
    public void markDown(String upstream) {
        healthy.remove(upstream);
    }

    /** One active check of every replica: one failure marks it down, one success brings it back; the rotation does not move. */
    void checkOnce() {
        List<CompletableFuture<Boolean>> results = upstreams.stream().map(this::probe).toList();
        for (int i = 0; i < upstreams.size(); i++) {
            if (results.get(i).join()) {
                healthy.add(upstreams.get(i));
            } else {
                healthy.remove(upstreams.get(i));
            }
        }
    }

    private CompletableFuture<Boolean> probe(String upstream) {
        HttpRequest request;
        try {
            request = HttpRequest.newBuilder(URI.create(upstream + "/healthz")).timeout(HEALTH_TIMEOUT).GET().build();
        } catch (RuntimeException e) { // a bad upstream URL is a failed check, not the end of the scheduled checks
            return CompletableFuture.completedFuture(false);
        }
        // The request timeout stops at the response headers; the whole answer, body included, gets the same 1 s.
        CompletableFuture<HttpResponse<Void>> sent = health.sendAsync(request, HttpResponse.BodyHandlers.discarding());
        return sent.thenApply(r -> r.statusCode() == 200)
                .completeOnTimeout(false, HEALTH_TIMEOUT.toMillis(), TimeUnit.MILLISECONDS)
                .exceptionally(e -> false)
                .whenComplete((ok, e) -> sent.cancel(true));  // a late answer is dropped; cancel frees the connection
    }

    @Override
    public synchronized void start() {
        timer = Executors.newSingleThreadScheduledExecutor(Thread.ofPlatform().daemon().name("health-check").factory());
        long every = HEALTH_INTERVAL.toMillis();
        timer.scheduleWithFixedDelay(this::checkOnce, every, every, TimeUnit.MILLISECONDS);
    }

    @Override
    public synchronized void stop() {
        if (timer != null) {
            timer.shutdownNow();
        }
    }
}
