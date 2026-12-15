package com.sequoiadrive.gateway;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;
import org.junit.jupiter.api.DynamicTest;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.TestFactory;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.boot.web.server.WebServer;

/** Step 4: decisions against vectors from 2python, the step inside the edge, key rules, policy load and hot reload. */
class RateLimitTest {
    private static final String TOO_MANY =
            "{\"errors\":[{\"message\":\"Too many requests. Please wait a moment and try again.\",\"extensions\":{\"code\":\"RATE_LIMITED\"}}]}";

    static JsonNode vectors() throws IOException {
        try (InputStream in = RateLimitTest.class.getResourceAsStream("/vectors/ratelimit.json")) {
            return new ObjectMapper().readTree(in);
        }
    }

    /** Every step of every scenario: forwarded, or 429 with 2python's Retry-After. */
    @TestFactory
    List<DynamicTest> decisionsMatchPython() throws IOException {
        JsonNode v = vectors();
        PolicyProvider.InMemory policies = new PolicyProvider.InMemory();
        Map<String, Policy> map = new java.util.HashMap<>();
        v.get("policies").fields().forEachRemaining(e -> map.put(e.getKey(),
                new Policy(e.getKey(), e.getValue().get(0).asLong(), e.getValue().get(1).asLong(), e.getValue().get(2).asLong())));
        policies.replace(map);
        List<DynamicTest> tests = new ArrayList<>();
        for (JsonNode s : v.get("scenarios")) {
            tests.add(DynamicTest.dynamicTest(s.get("name").asText(), () -> {
                AtomicLong now = new AtomicLong();
                RateLimitCounterStore store = new RateLimitCounterStore.InProcess(now::get);
                int i = 0;
                for (JsonNode step : s.get("steps")) {
                    now.set(step.get(2).asLong());
                    String sub = step.get(0).isNull() ? null : step.get(0).asText();
                    Decision d = RateLimitStep.decide(store, policies, sub, step.get(1).asText());
                    JsonNode want = step.get(3);
                    String got = d.allowed() ? "forwarded" : "429 " + RateLimitStep.retryAfterSeconds(d.retryAfterMs());
                    assertEquals(want.isNull() ? "forwarded" : want.get(0).asInt() + " " + want.get(1).asText(), got, "step " + i);
                    if (!want.isNull()) {
                        assertEquals(TOO_MANY, want.get(2).asText());
                    }
                    i++;
                }
            }));
        }
        return tests;
    }

    @Test
    void keyRules() {
        assertEquals(new RateLimitStep.Key("user:7", "user"), RateLimitStep.clientKey("7", "10.0.0.1"));
        assertEquals(new RateLimitStep.Key("ip:10.0.0.1", "anonymous"), RateLimitStep.clientKey(null, "10.0.0.1"));
        assertEquals(new RateLimitStep.Key("ip:unknown", "anonymous"), RateLimitStep.clientKey(null, null));
        assertEquals(1, RateLimitStep.retryAfterSeconds(1));
        assertEquals(1, RateLimitStep.retryAfterSeconds(1000));
        assertEquals(2, RateLimitStep.retryAfterSeconds(1001));
    }

    /** Allowed requests are forwarded; over the limit the edge answers 2python's 429 and forwards nothing; X-Forwarded-For is ignored. */
    @Test
    void overTheLimitIsRefusedAndNotForwarded() throws Exception {
        PolicyProvider.InMemory policies = new PolicyProvider.InMemory();
        policies.replace(Map.of("anonymous", new Policy("anonymous", 100, 60, 2), "user", new Policy("user", 100, 60, 5)));
        AtomicLong now = new AtomicLong(1000);
        try (EdgeTestSupport.Stub stub = new EdgeTestSupport.Stub()) {
            Edge edge = EdgeTestSupport.edge(new NaivePrefixRouter(), new AwsAlbPassthroughBalancer(stub.url()), Duration.ofSeconds(5),
                    new RateLimitCounterStore.InProcess(now::get), policies);
            WebServer server = EdgeTestSupport.startGateway(edge);
            try {
                int port = server.getPort();
                byte[] body = "{\"query\":\"{a}\"}".getBytes(java.nio.charset.StandardCharsets.UTF_8);
                List<String[]> json = List.<String[]>of(new String[] {"content-type", "application/json"});
                assertEquals(207, EdgeTestSupport.send(port, "POST", "/graphql", json, body).status());
                assertEquals(207, EdgeTestSupport.send(port, "POST", "/graphql", json, body).status());
                List<String[]> forged = List.of(new String[] {"content-type", "application/json"}, new String[] {"x-forwarded-for", "1.2.3.4"});
                EdgeTestSupport.Response refused = EdgeTestSupport.send(port, "POST", "/graphql", forged, body);
                assertEquals(429, refused.status());
                assertEquals("1", refused.headers().get("retry-after"));
                assertEquals("application/json", refused.headers().get("content-type"));
                assertEquals(TOO_MANY, refused.text());
                assertEquals(2, stub.seen.size());
                assertEquals(200, EdgeTestSupport.send(port, "GET", "/healthz", List.of(), null).status()); // never counted
                now.addAndGet(1000);
                assertEquals(207, EdgeTestSupport.send(port, "POST", "/graphql", json, body).status());
                assertEquals(3, stub.seen.size());
            } finally {
                server.stop();
            }
        }
    }

    @Test
    void policiesParseAsPython() {
        Policy p = Policy.parse("{\"a\":{\"sustained_limit\":6,\"window_seconds\":60,\"burst_limit\":3}}").get("a");
        assertEquals(List.of(new Rule(6, 60000), new Rule(3, 1000)), p.rules());
        for (String bad : List.of("{bad", "[]", "{}", "{\"a\":{\"sustained_limit\":6,\"window_seconds\":60}}",
                "{\"a\":{\"sustained_limit\":0,\"window_seconds\":60,\"burst_limit\":3}}",
                "{\"a\":{\"sustained_limit\":1.5,\"window_seconds\":60,\"burst_limit\":3}}",
                "{\"a\":{\"sustained_limit\":true,\"window_seconds\":60,\"burst_limit\":3}}",
                "{\"a\":{\"sustained_limit\":\"6\",\"window_seconds\":60,\"burst_limit\":3}}")) {
            assertThrows(IllegalArgumentException.class, () -> Policy.parse(bad), bad);
        }
    }

    @Test
    void policyFileLoadsReloadsAndRetriesAnUnreadableVersion(@TempDir Path dir) throws Exception {
        Path file = dir.resolve("p.json");
        Files.writeString(file, policies(5));
        AtomicInteger failReads = new AtomicInteger();
        FilePolicyAdapter adapter = new FilePolicyAdapter(file, List.of("anonymous", "user"), 60_000) {
            @Override
            String read() throws IOException {
                if (failReads.getAndUpdate(n -> Math.max(0, n - 1)) > 0) {
                    throw new IOException("locked");
                }
                return super.read();
            }
        };
        PolicyProvider.InMemory store = new PolicyProvider.InMemory();
        try {
            adapter.watch(store::replace);
            assertEquals(5, store.get("user").burstLimit());

            write(file, policies(77)); // changed: reloaded
            adapter.checkOnce();
            assertEquals(77, store.get("user").burstLimit());

            write(file, "{bad json"); // invalid: kept, and not read again until it changes
            adapter.checkOnce();
            assertEquals(77, store.get("user").burstLimit());

            write(file, "{\"user\":{\"sustained_limit\":1,\"window_seconds\":1,\"burst_limit\":1}}"); // missing a required policy
            adapter.checkOnce();
            assertEquals(77, store.get("user").burstLimit());

            write(file, policies(9)); // unreadable right now: the same version is read again at the next poll
            failReads.set(1);
            adapter.checkOnce();
            assertEquals(77, store.get("user").burstLimit());
            adapter.checkOnce();
            assertEquals(9, store.get("user").burstLimit());

            Files.delete(file); // missing: kept
            adapter.checkOnce();
            assertEquals(9, store.get("user").burstLimit());
            write(file, policies(11)); // back
            adapter.checkOnce();
            assertEquals(11, store.get("user").burstLimit());
        } finally {
            adapter.close();
        }
        assertThrows(IllegalStateException.class, () -> new PolicyProvider.InMemory().get("user"));
    }

    @Test
    void aBadFileAtStartRefusesToStart(@TempDir Path dir) throws IOException {
        Path file = dir.resolve("p.json");
        Files.writeString(file, "{\"anonymous\":{\"sustained_limit\":1,\"window_seconds\":1,\"burst_limit\":1}}");
        FilePolicyAdapter adapter = new FilePolicyAdapter(file, List.of("anonymous", "user"), 60_000);
        assertThrows(IllegalArgumentException.class, () -> adapter.watch(p -> { }));
        FilePolicyAdapter missing = new FilePolicyAdapter(dir.resolve("none.json"), List.of(), 60_000);
        assertThrows(IllegalStateException.class, () -> missing.watch(p -> { }));
    }

    private static String policies(int userBurst) {
        return "{\"anonymous\":{\"sustained_limit\":6000,\"window_seconds\":60,\"burst_limit\":600},"
                + "\"user\":{\"sustained_limit\":600,\"window_seconds\":60,\"burst_limit\":" + userBurst + "}}";
    }

    /** Writes and moves the mtime on, so a same-size rewrite within the clock's resolution is still a new version. */
    private static void write(Path file, String text) throws IOException {
        long before = Files.exists(file) ? Files.getLastModifiedTime(file).toMillis() : 0;
        Files.writeString(file, text);
        Files.setLastModifiedTime(file, java.nio.file.attribute.FileTime.fromMillis(Math.max(before + 2000, System.currentTimeMillis())));
    }
}
