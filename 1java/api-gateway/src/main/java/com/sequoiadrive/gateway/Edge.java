package com.sequoiadrive.gateway;

import java.net.http.HttpClient;
import java.time.Duration;

/**
 * What a request needs at the edge, bound once at start-up ({@link GatewayConfig}); tests build their own.
 *
 * @param upstream the graphql-gateway address (no trailing slash), or null when none is configured (every forward is 503).
 *     P4-F4-T3 replaces it with the UpstreamBalancer.
 * @param forwards the HTTP client for forwards only; health checks and counter calls get their own (P3 eval E1)
 * @param tokens who a request is from
 * @param upstreamTimeout how long an upstream may take to answer (10 s; tests shorten it)
 */
record Edge(String upstream, HttpClient forwards, TokenVerifier tokens, Duration upstreamTimeout) {
    static final Duration UPSTREAM_TIMEOUT = Duration.ofSeconds(10);
    static final Duration CONNECT_TIMEOUT = Duration.ofSeconds(2);

    /** The forward client: HTTP/1.1 (no h2c upgrade), 2 s to connect, no proxy, virtual threads. */
    static HttpClient forwardClient() {
        return HttpClient.newBuilder()
                .version(HttpClient.Version.HTTP_1_1)
                .connectTimeout(CONNECT_TIMEOUT)
                .proxy(HttpClient.Builder.NO_PROXY)
                .executor(java.util.concurrent.Executors.newVirtualThreadPerTaskExecutor())
                .build();
    }
}
