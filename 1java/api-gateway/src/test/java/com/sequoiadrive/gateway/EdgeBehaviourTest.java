package com.sequoiadrive.gateway;

import static java.nio.charset.StandardCharsets.ISO_8859_1;
import static java.nio.charset.StandardCharsets.UTF_8;
import static org.junit.jupiter.api.Assertions.assertArrayEquals;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.io.IOException;
import java.io.OutputStream;
import java.net.InetAddress;
import java.net.Socket;
import java.time.Duration;
import java.util.Base64;
import java.util.List;
import java.util.Random;
import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.boot.web.server.WebServer;

/** What the vectors cannot express: fresh tokens, streamed and declared bodies, large answers, an upstream that comes back. */
class EdgeBehaviourTest {
    private static final String QUERY = "{\"query\":\"{ __typename }\"}";
    private EdgeTestSupport.Stub stub;
    private WebServer gateway;

    @BeforeEach
    void start() throws IOException {
        stub = new EdgeTestSupport.Stub();
        gateway = EdgeTestSupport.startGateway(EdgeTestSupport.edge(stub.url(), Duration.ofSeconds(2)));
    }

    @AfterEach
    void stop() throws IOException {
        gateway.stop();
        stub.close();
    }

    private EdgeTestSupport.Response post(String... headers) throws IOException {
        return EdgeTestSupport.send(gateway.getPort(), "POST", "/graphql", EdgeTestSupport.headers(headers), QUERY.getBytes(UTF_8));
    }

    static String token(String payload, String secret) throws Exception {
        Base64.Encoder b64 = Base64.getUrlEncoder().withoutPadding();
        String input = b64.encodeToString("{\"alg\":\"HS256\",\"typ\":\"JWT\"}".getBytes(UTF_8)) + "." + b64.encodeToString(payload.getBytes(UTF_8));
        Mac mac = Mac.getInstance("HmacSHA256");
        mac.init(new SecretKeySpec(secret.getBytes(UTF_8), "HmacSHA256"));
        return input + "." + b64.encodeToString(mac.doFinal(input.getBytes(UTF_8)));
    }

    @Test
    void aValidTokenGoesOnUnchangedAndABadOneIsRemoved() throws Exception {
        long now = System.currentTimeMillis() / 1000;
        String good = token("{\"sub\":\"7\",\"iat\":" + now + ",\"exp\":" + (now + 86400) + "}", EdgeTestSupport.SECRET);
        assertEquals(207, post("authorization", "Bearer " + good).status());
        assertEquals("Bearer " + good, stub.seen.get(0).headers().get("authorization"));
        String other = token("{\"sub\":\"7\",\"iat\":" + now + ",\"exp\":" + (now + 86400) + "}", "another-secret-" + "y".repeat(32));
        String expired = token("{\"sub\":\"7\",\"iat\":" + (now - 86400) + ",\"exp\":" + now + "}", EdgeTestSupport.SECRET);
        for (String bad : List.of("Bearer " + other, "Bearer " + expired, good, "Bearer " + good.substring(0, good.length() - 3) + "AAA")) {
            EdgeTestSupport.Response r = post("authorization", bad);
            assertEquals(207, r.status(), bad);
            assertNull(stub.seen.get(stub.seen.size() - 1).headers().get("authorization"), bad);
        }
    }

    @Test
    void aStreamedBodyIsCountedAndRefusedPast100Kb() throws IOException {
        assertEquals(413, chunked(EdgeServlet.MAX_BODY_BYTES + 1).status());
        assertEquals(413, chunked(1024 * 1024).status());
        assertTrue(stub.seen.isEmpty());
        EdgeTestSupport.Response ok = chunked(EdgeServlet.MAX_BODY_BYTES);
        assertEquals(207, ok.status());
        assertEquals(EdgeServlet.MAX_BODY_BYTES, stub.seen.get(0).body().length);
    }

    private EdgeTestSupport.Response chunked(int size) throws IOException {
        try (Socket s = new Socket(InetAddress.getLoopbackAddress(), gateway.getPort())) {
            s.setSoTimeout(20_000);
            OutputStream out = s.getOutputStream();
            out.write(("POST /graphql HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\nContent-Type: application/json\r\n"
                    + "Transfer-Encoding: chunked\r\n\r\n").getBytes(ISO_8859_1));
            try {
                for (int sent = 0; sent < size; sent += 8192) {
                    int n = Math.min(8192, size - sent);
                    out.write((Integer.toHexString(n) + "\r\n").getBytes(ISO_8859_1));
                    out.write("x".repeat(n).getBytes(ISO_8859_1));
                    out.write("\r\n".getBytes(ISO_8859_1));
                }
                out.write("0\r\n\r\n".getBytes(ISO_8859_1));
                out.flush();
            } catch (IOException e) {
                // refused early; read the answer
            }
            return EdgeTestSupport.read(s.getInputStream());
        }
    }

    @Test
    void aDeclaredLengthOver100KbIsRefusedWithoutWaitingForTheBody() throws IOException {
        try (Socket s = new Socket(InetAddress.getLoopbackAddress(), gateway.getPort())) {
            s.setSoTimeout(3_000); // the client sends 1 of 200000 bytes and waits: the answer must not wait for the rest
            s.getOutputStream().write(("POST /graphql HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\n"
                    + "Content-Length: 200000\r\n\r\n{").getBytes(ISO_8859_1));
            s.getOutputStream().flush();
            String status = EdgeTestSupport.line(s.getInputStream());
            assertTrue(status.startsWith("HTTP/1.1 413"), status);
        }
        assertTrue(stub.seen.isEmpty());
    }

    @Test
    void aLargeAnswerComesBackByteForByte() throws IOException {
        byte[] big = new byte[5 * 1024 * 1024];
        new Random(7).nextBytes(big);
        stub.body = big;
        stub.contentType = "application/octet-stream";
        EdgeTestSupport.Response r = post("content-type", "application/json");
        assertEquals(207, r.status());
        assertArrayEquals(big, r.body());
        assertEquals(String.valueOf(big.length), r.headers().get("content-length"));
    }

    @Test
    void anUpstreamThatIsDownIs503AndServesAgainWhenItIsBack() throws IOException {
        int port = stub.server.getLocalPort();
        stub.close();
        EdgeTestSupport.Response down = post("content-type", "application/json");
        assertEquals(503, down.status());
        assertTrue(down.text().contains("\"UPSTREAM_UNAVAILABLE\""));
        stub = new EdgeTestSupport.Stub(port);
        assertEquals(207, post("content-type", "application/json").status());
        assertEquals(1, stub.seen.size());
    }

    @Test
    void anUpstreamThatDropsTheConnectionIsAskedOnce() throws IOException {
        stub.mode = EdgeTestSupport.Stub.Mode.DROP;
        assertEquals(502, post().status());
        assertEquals(1, stub.seen.size()); // a mutation may have run: never retried
    }

    @Test
    void noUpstreamConfiguredIs503() throws IOException {
        WebServer bare = EdgeTestSupport.startGateway(EdgeTestSupport.edge(null, Duration.ofSeconds(1)));
        try {
            EdgeTestSupport.Response r = EdgeTestSupport.send(bare.getPort(), "POST", "/graphql", List.of(), QUERY.getBytes(UTF_8));
            assertEquals(503, r.status());
            assertEquals("{\"errors\":[{\"message\":\"No healthy upstream is available.\",\"extensions\":{\"code\":\"UPSTREAM_UNAVAILABLE\"}}]}", r.text());
        } finally {
            bare.stop();
        }
    }

    @Test
    void otherMethodsGetTheSame404() throws IOException {
        for (String method : List.of("TRACE", "PROPFIND", "get")) {
            EdgeTestSupport.Response r = EdgeTestSupport.send(gateway.getPort(), method, "/graphql", List.of(), null);
            assertEquals(404, r.status(), method);
            assertEquals("{\"errors\":[{\"message\":\"Not found.\",\"extensions\":{\"code\":\"NOT_FOUND\"}}]}", r.text(), method);
        }
        // Known difference: Tomcat answers CONNECT with its own 501 before any servlet runs (2python: the 404 above).
        assertEquals(501, EdgeTestSupport.send(gateway.getPort(), "CONNECT", "/graphql", List.of(), null).status());
        assertTrue(stub.seen.isEmpty());
    }

    @Test
    void forwardedForHeadersFromClientsAreNotPassedOn() throws IOException {
        post("x-forwarded-for", "1.2.3.4", "forwarded", "for=1.2.3.4", "x-real-ip", "1.2.3.4", "x-forwarded-proto", "https");
        for (String name : List.of("x-forwarded-for", "forwarded", "x-real-ip", "x-forwarded-proto")) {
            assertFalse(stub.seen.get(0).headers().containsKey(name), name);
        }
    }

    /** Known difference: Tomcat re-serialises content-type parameters without the space ("a/b; charset=x" -> "a/b;charset=x"). */
    @Test
    void anUpstreamContentTypeWithParametersKeepsItsMeaning() throws IOException {
        stub.contentType = "application/graphql-response+json; charset=utf-8";
        assertEquals("application/graphql-response+json;charset=utf-8", post().headers().get("content-type"));
    }

    @Test
    void queryStringsReachTheUpstreamAsValidUris() {
        assertEquals("/graphql?a=%7Cb%20c%25zz&d=%41", EdgeServlet.quoteTarget("/graphql?a=|b c%zz&d=%41"));
        assertEquals("/graphql", EdgeServlet.unquote("/%67raphql"));
        assertEquals("/a%zzb%", EdgeServlet.unquote("/a%zzb%"));
        assertEquals("/café", EdgeServlet.unquote("/caf%C3%A9"));
    }
}
