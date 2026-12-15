package com.sequoiadrive.gateway;

import static java.nio.charset.StandardCharsets.ISO_8859_1;
import static java.nio.charset.StandardCharsets.UTF_8;
import static org.junit.jupiter.api.Assertions.assertArrayEquals;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.io.InputStream;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.EnumMap;
import java.util.List;
import java.util.Map;
import java.util.stream.Stream;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.DynamicTest;
import org.junit.jupiter.api.TestFactory;
import org.springframework.boot.web.server.WebServer;

/**
 * Every token and edge-HTTP vector written by 1java/tools/make_vectors.py from 2python's `verify_token`, `bearer` and the
 * api_gateway app; the HTTP ones run against the edge on real Tomcat and a fake replica on real sockets.
 */
class VectorsTest {
    private static final ObjectMapper JSON = new ObjectMapper();
    /** TOKEN_NOW in make_vectors.py: 2040-01-01T00:00:00.5Z. */
    private static final Clock TOKEN_NOW = Clock.fixed(Instant.parse("2040-01-01T00:00:00.500Z"), ZoneOffset.UTC);

    enum Upstream { OK, DOWN, DROP, SLOW }

    private static final Map<Upstream, EdgeTestSupport.Stub> stubs = new EnumMap<>(Upstream.class);
    private static final Map<Upstream, WebServer> gateways = new EnumMap<>(Upstream.class);
    private static final Map<Upstream, String> upstreams = new EnumMap<>(Upstream.class);

    static JsonNode load(String name) throws IOException {
        try (InputStream in = VectorsTest.class.getResourceAsStream("/vectors/" + name)) {
            return JSON.readTree(in);
        }
    }

    @BeforeAll
    static void start() throws IOException {
        for (Upstream u : Upstream.values()) {
            String url;
            if (u == Upstream.DOWN) {
                url = "http://localhost:" + EdgeTestSupport.closedPort();
            } else {
                EdgeTestSupport.Stub stub = new EdgeTestSupport.Stub();
                stub.mode = EdgeTestSupport.Stub.Mode.valueOf(u.name());
                stubs.put(u, stub);
                url = stub.url();
            }
            upstreams.put(u, url);
            gateways.put(u, EdgeTestSupport.startGateway(EdgeTestSupport.edge(url, Duration.ofMillis(500))));
        }
    }

    @AfterAll
    static void stop() throws IOException {
        gateways.values().forEach(WebServer::stop);
        for (EdgeTestSupport.Stub s : stubs.values()) {
            s.close();
        }
    }

    @TestFactory
    Stream<DynamicTest> tokenVectors() throws IOException {
        JsonNode cases = load("tokens.json");
        assertTrue(cases.size() >= 130, "cases: " + cases.size());
        HmacTokenVerifier verifier = new HmacTokenVerifier(EdgeTestSupport.SECRET, TOKEN_NOW);
        List<DynamicTest> tests = new ArrayList<>();
        for (JsonNode c : cases) {
            tests.add(DynamicTest.dynamicTest(c.get("name").asText(), () -> {
                String header = c.get("authorization").asText();
                String sub = header.isEmpty() ? null : verifier.subject(TokenVerifier.bearer(header));
                assertEquals(c.get("sub").isNull() ? null : c.get("sub").asText(), sub, header);
            }));
        }
        return tests.stream();
    }

    @TestFactory
    Stream<DynamicTest> httpVectors() throws IOException {
        JsonNode cases = load("http.json");
        assertTrue(cases.size() >= 45, "cases: " + cases.size());
        List<DynamicTest> tests = new ArrayList<>();
        for (JsonNode c : cases) {
            tests.add(DynamicTest.dynamicTest(c.get("name").asText(), () -> check(c)));
        }
        return tests.stream();
    }

    private static void check(JsonNode c) throws IOException {
        JsonNode up = c.get("upstream");
        Upstream mode = Upstream.valueOf(up.get("mode").asText().toUpperCase());
        EdgeTestSupport.Stub stub = stubs.get(mode);
        int before = 0;
        if (stub != null) {
            synchronized (stubs) { // OK vectors share one stub; each sets its reply first
                if (mode == Upstream.OK) {
                    stub.status = up.get("status").asInt();
                    stub.contentType = up.get("contentType").isNull() ? null : up.get("contentType").asText();
                    stub.body = up.get("body").asText().getBytes(UTF_8);
                }
                before = stub.seen.size();
                run(c, mode, stub, before);
            }
        } else {
            run(c, mode, null, 0);
        }
    }

    private static void run(JsonNode c, Upstream mode, EdgeTestSupport.Stub stub, int before) throws IOException {
        List<String[]> headers = new ArrayList<>();
        for (JsonNode h : c.get("headers")) {
            headers.add(new String[] {h.get(0).asText(), h.get(1).asText()});
        }
        byte[] body = body(c.get("body"));
        EdgeTestSupport.Response r = EdgeTestSupport.send(gateways.get(mode).getPort(), c.get("method").asText(),
                c.get("path").asText(), headers, body);
        assertEquals(c.get("status").asInt(), r.status(), "status");
        assertEquals(c.get("contentType").isNull() ? null : c.get("contentType").asText(), r.headers().get("content-type"), "content-type");
        assertEquals(c.get("response").asText(), r.text(), "body");
        if (c.get("xUpstream").asBoolean()) {
            assertEquals(upstreams.get(mode), r.headers().get("x-upstream"), "x-upstream");
        } else {
            assertFalse(r.headers().containsKey("x-upstream"), "x-upstream");
        }
        assertFalse(r.headers().containsKey("x-secret"), "upstream-only header passed on");
        int forwarded = stub == null ? 0 : stub.seen.size() - before;
        assertEquals(c.get("forwarded").asInt(), forwarded, "requests that reached the replica");
        JsonNode sent = c.get("sent");
        if (sent == null) {
            return;
        }
        EdgeTestSupport.Seen seen = stub.seen.get(stub.seen.size() - 1);
        assertEquals(sent.get("method").asText(), seen.method(), "method");
        assertEquals(sent.get("target").asText(), seen.target(), "target");
        for (String[] f : new String[][] {{"contentType", "content-type"}, {"accept", "accept"}, {"authorization", "authorization"}}) {
            JsonNode want = sent.get(f[0]);
            assertEquals(want.isNull() ? null : want.asText(), seen.headers().get(f[1]), f[1]);
        }
        String given = headers.stream().filter(h -> h[0].equals("x-request-id")).map(h -> h[1]).findFirst().orElse(null);
        String rid = seen.headers().get("x-request-id");
        if (sent.get("requestId").asText().equals("kept")) {
            assertEquals(given, rid, "x-request-id kept");
        } else {
            assertEquals("new", sent.get("requestId").asText());
            assertTrue(rid.matches("[0-9a-f]{32}"), "x-request-id new: " + rid);
            assertNotEquals(given, rid);
        }
        for (String name : seen.headers().keySet()) { // nothing else from the client reaches the replica
            assertTrue(List.of("content-type", "accept", "authorization", "x-request-id", "content-length", "host",
                    "user-agent", "connection").contains(name), "forwarded header " + name);
        }
        assertEquals(sent.get("bodyLength").asInt(), seen.body().length, "body length");
        assertTrue(sent.get("bodySame").asBoolean());
        assertArrayEquals(body == null ? new byte[0] : body, seen.body(), "body");
    }

    private static byte[] body(JsonNode b) {
        if (b.isNull()) {
            return null;
        }
        if (b.isObject()) {
            return b.get("repeat").asText().repeat(b.get("count").asInt()).getBytes(ISO_8859_1);
        }
        return b.asText().getBytes(UTF_8);
    }
}
