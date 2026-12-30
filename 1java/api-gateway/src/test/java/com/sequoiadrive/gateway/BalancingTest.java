package com.sequoiadrive.gateway;

import static java.nio.charset.StandardCharsets.UTF_8;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTimeoutPreemptively;

import java.io.IOException;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.Set;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.springframework.boot.web.server.WebServer;

/** Routes, round robin, health checks and failover, against real fake replicas on port 0 (P4-F4-T3). */
class BalancingTest {
    private static final byte[] QUERY = "{\"query\":\"{ __typename }\"}".getBytes(UTF_8);

    private final List<AutoCloseable> open = new ArrayList<>();
    private final List<WebServer> gateways = new ArrayList<>();

    @AfterEach
    void stop() throws Exception {
        gateways.forEach(WebServer::stop);
        for (AutoCloseable c : open) {
            c.close();
        }
    }

    private EdgeTestSupport.Stub stub() throws IOException {
        EdgeTestSupport.Stub s = new EdgeTestSupport.Stub();
        s.status = 200;
        open.add(s);
        return s;
    }

    private int gateway(RouteMatcher router, UpstreamBalancer balancer) {
        WebServer g = EdgeTestSupport.startGateway(EdgeTestSupport.edge(router, balancer, Duration.ofSeconds(2)));
        gateways.add(g);
        return g.getPort();
    }

    private static NaiveRoundRobinBalancer roundRobin(String... upstreams) {
        return new NaiveRoundRobinBalancer(List.of(upstreams), NaiveRoundRobinBalancer.healthClient());
    }

    private static EdgeTestSupport.Response post(int port) throws IOException {
        return EdgeTestSupport.send(port, "POST", "/graphql", EdgeTestSupport.headers("content-type", "application/json"), QUERY);
    }

    private static List<String> servedBy(int port, int n) throws IOException {
        List<String> out = new ArrayList<>();
        for (int i = 0; i < n; i++) {
            EdgeTestSupport.Response r = post(port);
            assertEquals(200, r.status());
            out.add(r.headers().get("x-upstream"));
        }
        return out;
    }

    @Test
    void naivePrefixRouterServesOnlyItsTable() {
        NaivePrefixRouter router = new NaivePrefixRouter();
        assertEquals(RouteMatcher.Route.PROXY, router.match("POST", "/graphql"));
        assertEquals(RouteMatcher.Route.HEALTHZ, router.match("GET", "/healthz"));
        assertNull(router.match("GET", "/graphql"));
        assertNull(router.match("POST", "/healthz"));
        assertNull(router.match("POST", "/graphql/"));
        assertNull(router.match("GET", "/"));
    }

    @Test
    void awsPassthroughRouterForwardsEverything() throws IOException {
        AwsPassthroughRouter router = new AwsPassthroughRouter();
        assertEquals(RouteMatcher.Route.PROXY, router.match("GET", "/healthz"));
        assertEquals(RouteMatcher.Route.PROXY, router.match("DELETE", "/anything"));
        EdgeTestSupport.Stub a = stub();
        int port = gateway(router, new AwsAlbPassthroughBalancer(a.url()));
        EdgeTestSupport.Response r = EdgeTestSupport.send(port, "GET", "/somewhere?x=1", List.of(), null);
        assertEquals(200, r.status());
        assertEquals("GET", a.seen.get(0).method());
        assertEquals("/somewhere?x=1", a.seen.get(0).target());
    }

    @Test
    void roundRobinAlternatesOverHealthyReplicas() throws IOException {
        EdgeTestSupport.Stub a = stub();
        EdgeTestSupport.Stub b = stub();
        int port = gateway(new NaivePrefixRouter(), roundRobin(a.url(), b.url()));
        assertEquals(List.of(a.url(), b.url(), a.url(), b.url()), servedBy(port, 4));
    }

    @Test
    void anUnhealthyReplicaIsSkippedAndComesBack() throws Exception {
        EdgeTestSupport.Stub a = stub();
        EdgeTestSupport.Stub b = stub();
        int bPort = b.server.getLocalPort();
        NaiveRoundRobinBalancer balancer = roundRobin(a.url(), b.url());
        int port = gateway(new NaivePrefixRouter(), balancer);
        b.close();
        balancer.checkOnce();
        assertEquals(List.of(a.url(), a.url(), a.url()), servedBy(port, 3));
        EdgeTestSupport.Stub back = new EdgeTestSupport.Stub(bPort);
        back.status = 200;
        open.add(back);
        balancer.start(); // the timer checks every 2 s
        try {
            long deadline = System.nanoTime() + Duration.ofSeconds(6).toNanos();
            List<String> seen = List.of();
            while (System.nanoTime() < deadline && !seen.contains(back.url())) {
                Thread.sleep(250);
                seen = servedBy(port, 2);
            }
            assertEquals(Set.of(a.url(), back.url()), Set.copyOf(seen)); // both serve again
        } finally {
            balancer.stop();
        }
    }

    @Test
    void aReplicaThatCannotBeReachedIsRetriedOnceOnAnother() throws IOException {
        EdgeTestSupport.Stub a = stub();
        String closed = "http://localhost:" + EdgeTestSupport.closedPort();
        NaiveRoundRobinBalancer balancer = roundRobin(closed, a.url());
        int port = gateway(new NaivePrefixRouter(), balancer);
        EdgeTestSupport.Response r = post(port);
        assertEquals(200, r.status());
        assertEquals(a.url(), r.headers().get("x-upstream"));
        assertEquals(1, a.seen.size());
        assertEquals(List.of(a.url(), a.url()), servedBy(port, 2)); // marked down until a health check brings it back
    }

    @Test
    void noReachableReplicaIs503AfterOneRetry() throws IOException {
        String one = "http://localhost:" + EdgeTestSupport.closedPort();
        String two = "http://localhost:" + EdgeTestSupport.closedPort();
        int port = gateway(new NaivePrefixRouter(), roundRobin(one, two));
        EdgeTestSupport.Response r = post(port);
        assertEquals(503, r.status());
        assertEquals("{\"errors\":[{\"message\":\"No healthy upstream is available.\",\"extensions\":{\"code\":\"UPSTREAM_UNAVAILABLE\"}}]}", r.text());
    }

    @Test
    void aRequestAlreadySentIsNeverRetried() throws IOException {
        EdgeTestSupport.Stub a = stub();
        EdgeTestSupport.Stub b = stub();
        a.mode = EdgeTestSupport.Stub.Mode.DROP;
        int port = gateway(new NaivePrefixRouter(), roundRobin(a.url(), b.url()));
        assertEquals(502, post(port).status());
        assertEquals(1, a.seen.size());
        assertEquals(0, b.seen.size());
    }

    /** Review PR #2 round 2: a replica that sends the headers of a 200 and then stalls is down within the 1 s budget. */
    @Test
    void aReplicaThatStallsAfterTheHeadersIsDown() throws Exception {
        ServerSocket server = new ServerSocket(0, 50, InetAddress.getLoopbackAddress());
        open.add(server);
        List<Socket> held = new ArrayList<>();
        Thread accept = Thread.ofVirtual().start(() -> {
            try {
                while (true) {
                    Socket s = server.accept();
                    held.add(s);
                    s.getOutputStream().write("HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\nok".getBytes(UTF_8));
                    s.getOutputStream().flush();  // then never the other 98 bytes
                }
            } catch (IOException closed) {
                // the test is over
            }
        });
        NaiveRoundRobinBalancer balancer = roundRobin("http://127.0.0.1:" + server.getLocalPort());
        assertTimeoutPreemptively(Duration.ofSeconds(3), balancer::checkOnce);
        assertNull(balancer.pick(null));
        accept.interrupt();
        for (Socket s : held) {
            s.close();
        }
    }

    /** P4 eval finding 3: an upstream URL the client cannot use is down, and the check itself keeps working. */
    @Test
    void aBadUpstreamUrlFailsItsCheckWithoutThrowing() throws IOException {
        EdgeTestSupport.Stub a = stub();
        NaiveRoundRobinBalancer balancer = roundRobin(a.url(), "localhost:9");
        balancer.checkOnce(); // a cold client's first call can outlast HEALTH_TIMEOUT on a loaded CI runner
        balancer.checkOnce(); // so the stub's verdict is taken from a warm second check
        assertEquals(a.url(), balancer.pick(null));
        assertEquals(a.url(), balancer.pick(null)); // the bad one is never picked
    }
}
