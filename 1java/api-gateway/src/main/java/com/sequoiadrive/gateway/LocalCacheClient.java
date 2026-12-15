package com.sequoiadrive.gateway;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.Semaphore;
import java.util.concurrent.TimeUnit;
import java.util.function.DoubleSupplier;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * The counter calls to the `local-cache` service, as 2python's LocalCacheCounterStore: POST {base}/v1/record. Any
 * failure allows the request (fail open), logs an ERROR at most every 10 s and starts a 5 s cool-down without
 * requests; after it one call probes and the others are allowed until it has answered. At most 10 calls are in
 * flight; the rest wait here (not for a connection), so they see a cool-down that opened meanwhile, and the 1 s
 * budget starts only when a call is sent. A success ends a cool-down only if no failure happened after its request
 * was admitted (review PR #2 rounds 2 and 3). A copy of common's LocalCacheClient (user-service uses that one): api-gateway does
 * not depend on `common`, whose DGS starter would serve GraphQL inside the edge. Change both together.
 */
final class LocalCacheClient {
    public static final double LOG_EVERY_S = 10.0;
    public static final double COOL_DOWN_S = 5.0;
    public static final int MAX_CONCURRENT = 10;
    public static final Duration CALL_TIMEOUT = Duration.ofSeconds(1);
    private static final Logger log = LoggerFactory.getLogger(LocalCacheClient.class);
    private static final ObjectMapper JSON = new ObjectMapper();

    static { // the JDK client would reuse a connection idle for 30 s, longer than servers keep it; read when the first client is created
        System.setProperty("jdk.httpclient.keepalive.timeout", "1");
    }

    /** At most `limit` requests within `windowMs`. */
    public record Rule(long limit, long windowMs) {}

    /** local-cache's answer; a failure is {@link #FAIL_OPEN}. */
    public record Result(boolean allowed, long retryAfterMs) {}

    public static final Result FAIL_OPEN = new Result(true, 0);

    private final URI url;
    private final HttpClient client;
    private final DoubleSupplier clockSeconds;
    private final Semaphore slots = new Semaphore(MAX_CONCURRENT);
    private Double lastLogged;
    private Double retryAt; // set by a failure: no request before this time; null again after a success
    private boolean probing;
    private long failures;

    public LocalCacheClient(String baseUrl, HttpClient client, DoubleSupplier clockSeconds) {
        this.url = URI.create(baseUrl.replaceAll("/+$", "") + "/v1/record");
        this.client = client;
        this.clockSeconds = clockSeconds;
    }

    /** With its own client (HTTP/1.1, no proxy, 1 s to connect) and the monotonic clock. */
    public LocalCacheClient(String baseUrl) {
        this(baseUrl, defaultClient(), () -> System.nanoTime() / 1e9);
    }

    public static HttpClient defaultClient() {
        return HttpClient.newBuilder().version(HttpClient.Version.HTTP_1_1).connectTimeout(CALL_TIMEOUT)
                .proxy(HttpClient.Builder.NO_PROXY).build();
    }

    /** Check and record `key` against `rules` in one step. */
    public Result record(String key, List<Rule> rules) {
        if (cooling()) {
            return FAIL_OPEN;
        }
        slots.acquireUninterruptibly();
        try {
            boolean probe;
            long failuresBefore;
            synchronized (this) { // admission and the failure snapshot in one step (review PR #2 round 3)
                if (cooling()) { // a call ahead of this one failed while it waited
                    return FAIL_OPEN;
                }
                probe = retryAt != null; // the cool-down is over and nothing has succeeded since
                if (probe && probing) {
                    return FAIL_OPEN;
                }
                probing = probe;
                failuresBefore = failures;
            }
            try {
                return call(key, rules, failuresBefore);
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

    private Result call(String key, List<Rule> rules, long failuresBefore) {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("key", key);
        body.put("rules", rules.stream().map(r -> Map.of("limit", r.limit(), "window_ms", r.windowMs())).toList());
        CompletableFuture<HttpResponse<String>> sent = null;
        Result result;
        try {
            HttpRequest request = HttpRequest.newBuilder(url).timeout(CALL_TIMEOUT)
                    .header("content-type", "application/json")
                    .POST(HttpRequest.BodyPublishers.ofString(JSON.writeValueAsString(body))).build();
            sent = client.sendAsync(request, HttpResponse.BodyHandlers.ofString());
            HttpResponse<String> r = sent.get(CALL_TIMEOUT.toMillis(), TimeUnit.MILLISECONDS); // the body included
            if (r.statusCode() != 200) {
                throw new IllegalStateException("local-cache answered " + r.statusCode());
            }
            JsonNode data = JSON.readTree(r.body());
            if (data == null || !data.path("allowed").isBoolean() || !data.path("retry_after_ms").canConvertToLong()) {
                throw new IllegalStateException("local-cache answered an unexpected body");
            }
            result = new Result(data.get("allowed").booleanValue(), data.get("retry_after_ms").longValue());
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            return failed(e);
        } catch (Exception e) { // connect error, time-out, bad status, bad body
            if (sent != null) {
                sent.cancel(true);
            }
            return failed(e instanceof ExecutionException && e.getCause() != null ? e.getCause() : e);
        }
        synchronized (this) {
            if (failures == failuresBefore) { // an older call's late success must not end a newer cool-down
                retryAt = null;
            }
        }
        return result;
    }

    private synchronized Result failed(Throwable e) {
        double now = clockSeconds.getAsDouble();
        failures++;
        retryAt = now + COOL_DOWN_S;
        if (lastLogged == null || now - lastLogged >= LOG_EVERY_S) {
            lastLogged = now;
            log.error("local-cache unavailable, allowing the request: {}: {}", e.getClass().getSimpleName(), e.getMessage());
        }
        return FAIL_OPEN;
    }
}
