package com.sequoiadrive.user;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.ArrayDeque;
import java.util.HashMap;
import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.Semaphore;
import java.util.concurrent.TimeUnit;
import java.util.function.DoubleSupplier;
import java.util.function.LongSupplier;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/** Counts login attempts per key; one atomic check-and-record. A refused attempt is not recorded. */
interface LoginCounter {
    boolean allow(String key);

    /** One sliding-window rule: at most `limit` attempts within `windowMs`. */
    record Rule(int limit, long windowMs) {}

    /**
     * 2python's LocalCacheCounterStore: POST {LOCAL_CACHE_URL}/v1/record. Any failure allows the attempt (fail open), logs
     * an ERROR at most every 10 s and starts a 5 s cool-down without requests; after it one call probes and the others are
     * allowed until it has answered. A success ends a cool-down only if no failure happened after its request left.
     */
    final class LocalCache implements LoginCounter {
        static final double LOG_EVERY_S = 10.0;
        static final double COOL_DOWN_S = 5.0;
        static final int MAX_CONCURRENT = 10;
        static final Duration CALL_TIMEOUT = Duration.ofSeconds(1);
        private static final Logger log = LoggerFactory.getLogger(LocalCache.class);
        private static final ObjectMapper JSON = new ObjectMapper();

        private final URI url;
        private final List<Rule> rules;
        private final HttpClient client;
        private final DoubleSupplier clockSeconds;
        private final Semaphore slots = new Semaphore(MAX_CONCURRENT);
        private Double lastLogged;
        private Double retryAt; // set by a failure: no request before this time; null again after a success
        private boolean probing;
        private long failures;

        LocalCache(String baseUrl, List<Rule> rules, HttpClient client, DoubleSupplier clockSeconds) {
            this.url = URI.create(baseUrl.replaceAll("/+$", "") + "/v1/record");
            this.rules = List.copyOf(rules);
            this.client = client;
            this.clockSeconds = clockSeconds;
        }

        /** Its own client: HTTP/1.1, no proxy, 1 s to connect. */
        static HttpClient defaultClient() {
            return HttpClient.newBuilder().version(HttpClient.Version.HTTP_1_1).connectTimeout(CALL_TIMEOUT)
                    .proxy(HttpClient.Builder.NO_PROXY).build();
        }

        @Override
        public boolean allow(String key) {
            if (cooling()) {
                return true;
            }
            slots.acquireUninterruptibly();
            boolean probe;
            try {
                synchronized (this) {
                    if (cooling()) { // a call ahead of this one failed while it waited
                        return true;
                    }
                    probe = retryAt != null; // the cool-down is over and nothing has succeeded since
                    if (probe && probing) {
                        return true;
                    }
                    probing = probe;
                }
                try {
                    return call(key);
                } finally {
                    if (probe) {
                        synchronized (this) {
                            probing = false;
                        }
                    }
                }
            } finally {
                slots.release();
            }
        }

        private synchronized boolean cooling() {
            return retryAt != null && clockSeconds.getAsDouble() < retryAt;
        }

        private boolean call(String key) {
            long failuresBefore;
            synchronized (this) {
                failuresBefore = failures;
            }
            Map<String, Object> body = new LinkedHashMap<>();
            body.put("key", key);
            body.put("rules", rules.stream().map(r -> Map.of("limit", r.limit(), "window_ms", r.windowMs())).toList());
            CompletableFuture<HttpResponse<String>> sent = null;
            boolean allowed;
            try {
                HttpRequest request = HttpRequest.newBuilder(url).timeout(CALL_TIMEOUT)
                        .header("content-type", "application/json")
                        .POST(HttpRequest.BodyPublishers.ofString(JSON.writeValueAsString(body))).build();
                sent = client.sendAsync(request, HttpResponse.BodyHandlers.ofString());
                HttpResponse<String> r = sent.get(CALL_TIMEOUT.toMillis(), TimeUnit.MILLISECONDS); // body included
                if (r.statusCode() != 200) {
                    throw new IllegalStateException("local-cache answered " + r.statusCode());
                }
                JsonNode data = JSON.readTree(r.body());
                if (!data.path("allowed").isBoolean() || !data.path("retry_after_ms").canConvertToLong()) {
                    throw new IllegalStateException("local-cache answered an unexpected body");
                }
                allowed = data.get("allowed").booleanValue();
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                return failed(e);
            } catch (Exception e) { // connect error, time-out, bad status, bad body
                if (sent != null) {
                    sent.cancel(true);
                }
                return failed(e);
            }
            synchronized (this) {
                if (failures == failuresBefore) { // an older call's late success must not end a newer cool-down
                    retryAt = null;
                }
            }
            return allowed;
        }

        private synchronized boolean failed(Exception e) {
            double now = clockSeconds.getAsDouble();
            failures++;
            retryAt = now + COOL_DOWN_S;
            if (lastLogged == null || now - lastLogged >= LOG_EVERY_S) {
                lastLogged = now;
                Throwable cause = e instanceof java.util.concurrent.ExecutionException && e.getCause() != null ? e.getCause() : e;
                log.error("local-cache unavailable, allowing the request: {}: {}", cause.getClass().getSimpleName(), cause.getMessage());
            }
            return true;
        }
    }

    /** Counters in this process, when LOCAL_CACHE_URL is unset (2python: InProcessCounterStore). `clockMs` is monotonic. */
    final class InProcess implements LoginCounter {
        private final List<Rule> rules;
        private final LongSupplier clockMs;
        private final long longestWindow;
        private final Map<String, ArrayDeque<Long>> log = new HashMap<>();
        private int sweepAt = 1024;

        InProcess(List<Rule> rules, LongSupplier clockMs) {
            this.rules = List.copyOf(rules);
            this.clockMs = clockMs;
            this.longestWindow = rules.stream().mapToLong(Rule::windowMs).max().orElse(0);
        }

        @Override
        public synchronized boolean allow(String key) {
            long now = clockMs.getAsLong();
            ArrayDeque<Long> hits = log.computeIfAbsent(key, k -> new ArrayDeque<>());
            while (!hits.isEmpty() && hits.peekFirst() <= now - longestWindow) {
                hits.pollFirst();
            }
            for (Rule r : rules) {
                long inWindow = hits.stream().filter(t -> t > now - r.windowMs()).count();
                if (inWindow >= r.limit()) {
                    return false;
                }
            }
            hits.addLast(now);
            if (log.size() >= sweepAt) { // keys nobody asks for again are dropped once their window has passed
                for (Iterator<ArrayDeque<Long>> it = log.values().iterator(); it.hasNext(); ) {
                    ArrayDeque<Long> h = it.next();
                    if (h.isEmpty() || h.peekLast() <= now - longestWindow) {
                        it.remove();
                    }
                }
                sweepAt = Math.max(1024, log.size() * 2);
            }
            return true;
        }
    }
}
