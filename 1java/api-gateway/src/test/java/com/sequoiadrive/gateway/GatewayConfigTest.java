package com.sequoiadrive.gateway;

import static java.nio.charset.StandardCharsets.UTF_8;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertInstanceOf;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertThrows;

import java.io.IOException;
import java.time.Clock;
import java.util.List;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;

/** The application as `java -jar` starts it: environment to edge, the servlet on "/*", Tomcat allowing TRACE through. */
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
class GatewayConfigTest {
    private static final EdgeTestSupport.Stub stub;

    static {
        try {
            stub = new EdgeTestSupport.Stub();
            stub.status = 200; // it answers /healthz too: anything else and the health check takes it out of rotation
        } catch (IOException e) {
            throw new IllegalStateException(e);
        }
    }

    @DynamicPropertySource
    static void environment(DynamicPropertyRegistry registry) {
        registry.add("JWT_SECRET", () -> EdgeTestSupport.SECRET);
        registry.add("GATEWAY_UPSTREAMS", () -> " " + stub.url() + "/ , http://localhost:1");
        registry.add("LOCAL_CACHE_URL", () -> "http://localhost:1"); // the default store; nothing answers, so it fails open
    }

    @AfterAll
    static void stopStub() throws IOException {
        stub.close();
    }

    @LocalServerPort
    int port;

    @Autowired
    Edge edge;

    @Test
    void healthzAndForwardingOnTheRealPort() throws IOException {
        EdgeTestSupport.Response health = EdgeTestSupport.send(port, "GET", "/healthz", List.of(), null);
        assertEquals(200, health.status());
        assertEquals("{\"status\":\"ok\"}", health.text());
        assertEquals("application/json", health.headers().get("content-type"));
        EdgeTestSupport.Response r = EdgeTestSupport.send(port, "POST", "/graphql",
                EdgeTestSupport.headers("content-type", "application/json"), "{}".getBytes(UTF_8));
        assertEquals(200, r.status());
        assertEquals(stub.url(), r.headers().get("x-upstream"));
        assertInstanceOf(HmacTokenVerifier.class, edge.tokens());
        assertInstanceOf(LocalCacheCounterStore.class, edge.counters());
        assertEquals(Edge.UPSTREAM_TIMEOUT, edge.upstreamTimeout());
    }

    @Test
    void traceAndUnknownMethodsReachTheEdge() throws IOException {
        for (String method : List.of("TRACE", "FOO", "OPTIONS")) {
            EdgeTestSupport.Response r = EdgeTestSupport.send(port, method, "/graphql", List.of(), null);
            assertEquals(404, r.status(), method);
            assertEquals("{\"errors\":[{\"message\":\"Not found.\",\"extensions\":{\"code\":\"NOT_FOUND\"}}]}", r.text(), method);
        }
    }

    @Test
    void upstreamsComeFromTheListElseTheSingleUrl() {
        assertEquals(List.of("http://a", "http://b"), GatewayConfig.upstreams(" http://a/ ,http://b", "http://c"));
        assertEquals(List.of("http://b"), GatewayConfig.upstreams(" , http://b//", null));
        assertEquals(List.of("http://c"), GatewayConfig.upstreams("", " http://c/ "));
        assertEquals(List.of("http://c"), GatewayConfig.upstreams(null, "http://c"));
        assertEquals(List.of(), GatewayConfig.upstreams(" , ", " "));
        assertEquals(List.of(), GatewayConfig.upstreams(null, null));
    }

    @Test
    void strategiesAreChosenByName() {
        assertInstanceOf(NaivePrefixRouter.class, GatewayConfig.router("naive_prefix"));
        assertInstanceOf(AwsPassthroughRouter.class, GatewayConfig.router("aws_passthrough"));
        assertThrows(IllegalStateException.class, () -> GatewayConfig.router("other"));
        assertInstanceOf(NaiveRoundRobinBalancer.class, GatewayConfig.balancer("naive_round_robin", "http://a", null));
        assertInstanceOf(AwsAlbPassthroughBalancer.class, GatewayConfig.balancer("aws_alb_passthrough", null, "http://alb"));
        assertThrows(IllegalStateException.class, () -> GatewayConfig.balancer("naive_round_robin", null, null));
        assertThrows(IllegalStateException.class, () -> GatewayConfig.balancer("aws_alb_passthrough", "http://a", null));
        assertThrows(IllegalStateException.class, () -> GatewayConfig.balancer("other", "http://a", null));
    }

    @Test
    void jwtSecretRules() {
        assertThrows(IllegalStateException.class, () -> GatewayConfig.tokenVerifier("", Clock.systemUTC()));
        assertThrows(IllegalStateException.class, () -> GatewayConfig.tokenVerifier("x".repeat(31), Clock.systemUTC()));
        // 31 characters even though it is 62 bytes: 2python counts characters
        assertThrows(IllegalStateException.class, () -> GatewayConfig.tokenVerifier("é".repeat(31), Clock.systemUTC()));
        assertInstanceOf(HmacTokenVerifier.class, GatewayConfig.tokenVerifier("x".repeat(32), Clock.systemUTC()));
        assertThrows(IllegalStateException.class, () -> GatewayConfig.tokenVerifier(null, Clock.systemUTC()));
    }
}
