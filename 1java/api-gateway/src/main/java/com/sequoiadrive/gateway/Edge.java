package com.sequoiadrive.gateway;

import java.net.http.HttpClient;
import java.time.Duration;

/**
 * What a request needs at the edge, bound once at start-up ({@link GatewayConfig}); tests build their own.
 *
 * @param router step 1: which method and path are served
 * @param balancer step 5: which graphql-gateway replica answers
 * @param forwards the HTTP client for forwards only; health checks and counter calls get their own (P3 eval E1)
 * @param tokens who a request is from
 * @param upstreamTimeout how long an upstream may take to answer (10 s; tests shorten it)
 * @param counters step 4: where the rate-limit counters live
 * @param policies step 4: the rate-limit policies in use
 */
record Edge(RouteMatcher router, UpstreamBalancer balancer, HttpClient forwards, TokenVerifier tokens, Duration upstreamTimeout,
            RateLimitCounterStore counters, PolicyProvider policies) {
    static final Duration UPSTREAM_TIMEOUT = Duration.ofSeconds(10);
    static final Duration CONNECT_TIMEOUT = Duration.ofSeconds(2);

    /**
     * Java/Spring-specific: the JDK client keeps an idle connection for 30 s and ignores the server's `Keep-Alive: timeout`;
     * graphql-gateway (Node) closes one after 5 s. A request sent into that close fails after it was sent, so it is a 502 that
     * may not be retried. 1 s, because JDK 21 closes late: its clean-up may run up to 3 s after the time is over (measured with
     * 4 s: 42 % closed after more than 5 s, at most 6.9 s; with 1 s: at most 3.9 s). The property is read once, when the JVM creates its first client: every client starts from here or
     * from LocalCacheClient, which sets it too.
     */
    static final String KEEP_ALIVE_SECONDS = "1";

    static {
        System.setProperty("jdk.httpclient.keepalive.timeout", KEEP_ALIVE_SECONDS);
    }

    static HttpClient.Builder clientBuilder() {
        return HttpClient.newBuilder().version(HttpClient.Version.HTTP_1_1).proxy(HttpClient.Builder.NO_PROXY);
    }

    /** The forward client: HTTP/1.1 (no h2c upgrade), 2 s to connect, no proxy, virtual threads. */
    static HttpClient forwardClient() {
        return clientBuilder()
                .connectTimeout(CONNECT_TIMEOUT)
                .executor(java.util.concurrent.Executors.newVirtualThreadPerTaskExecutor())
                .build();
    }
}
