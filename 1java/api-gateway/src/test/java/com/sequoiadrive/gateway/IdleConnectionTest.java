package com.sequoiadrive.gateway;

import static java.nio.charset.StandardCharsets.ISO_8859_1;
import static java.nio.charset.StandardCharsets.UTF_8;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.io.BufferedInputStream;
import java.io.IOException;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.Test;
import org.springframework.boot.web.server.WebServer;

/**
 * graphql-gateway (Node) closes a connection idle for 5 s. The edge must stop reusing it earlier: a mutation sent into that
 * close is a 502 that may not be retried (the bystander's 502 in tests/e2e/test_many_connections.py, inbox 2026-12-15).
 */
class IdleConnectionTest {
    @Test
    void aConnectionIdleForAlmostFiveSecondsIsNotReusedAndABusyOneIs() throws Exception {
        AtomicInteger connections = new AtomicInteger();
        try (ServerSocket upstream = new ServerSocket(0, 50, InetAddress.getLoopbackAddress())) {
            Thread.ofVirtual().start(() -> accept(upstream, connections));
            WebServer gateway = EdgeTestSupport.startGateway(
                    EdgeTestSupport.edge("http://localhost:" + upstream.getLocalPort(), Duration.ofSeconds(2)));
            try {
                for (int i = 0; i < 20; i++) {
                    assertEquals(200, post(gateway));
                }
                int busy = connections.get();
                assertTrue(busy < 20, "busy connections are reused: " + busy + " for 20 requests");
                // Each edge has its own client and clean-up timer, so several idle ones show a late clean-up that one may miss.
                List<WebServer> idle = new ArrayList<>();
                for (int i = 0; i < 20; i++) {
                    idle.add(EdgeTestSupport.startGateway(
                            EdgeTestSupport.edge("http://localhost:" + upstream.getLocalPort(), Duration.ofSeconds(2))));
                    assertEquals(200, post(idle.get(i)));
                }
                Thread.sleep(4_800);
                int before = connections.get();
                for (WebServer g : idle) {
                    assertEquals(200, post(g));
                    g.stop();
                }
                assertEquals(before + 20, connections.get(), "no idle connection is used again");
            } finally {
                gateway.stop();
            }
        }
    }

    private static int post(WebServer gateway) throws IOException {
        return EdgeTestSupport.send(gateway.getPort(), "POST", "/graphql", EdgeTestSupport.headers(), "{}".getBytes(UTF_8)).status();
    }

    private static void accept(ServerSocket upstream, AtomicInteger connections) {
        try {
            while (true) {
                Socket s = upstream.accept();
                connections.incrementAndGet();
                Thread.ofVirtual().start(() -> keepAlive(s));
            }
        } catch (IOException e) {
            // the test is over
        }
    }

    /** Answers every request on the connection and never closes it first. */
    private static void keepAlive(Socket s) {
        try (s) {
            BufferedInputStream in = new BufferedInputStream(s.getInputStream());
            while (true) {
                int length = 0;
                for (String h = EdgeTestSupport.line(in); !h.isEmpty(); h = EdgeTestSupport.line(in)) {
                    if (h.toLowerCase(java.util.Locale.ROOT).startsWith("content-length:")) {
                        length = Integer.parseInt(h.substring(15).strip());
                    }
                }
                in.readNBytes(length);
                s.getOutputStream().write("HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\n{}".getBytes(ISO_8859_1));
                s.getOutputStream().flush();
            }
        } catch (IOException e) {
            // the edge closed it
        }
    }
}
