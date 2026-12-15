package com.sequoiadrive.localcache;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.request;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.io.InputStream;
import java.net.URI;
import java.util.ArrayList;
import java.util.Base64;
import java.util.List;
import java.util.stream.Stream;
import org.junit.jupiter.api.DynamicTest;
import org.junit.jupiter.api.TestFactory;
import org.springframework.http.HttpMethod;
import org.springframework.mock.web.MockHttpServletResponse;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;

/** Every counter and HTTP vector written by 1java/tools/make_vectors.py from 2python's SlidingWindowLog and local_cache app. */
class VectorsTest {
    private static final ObjectMapper JSON = new ObjectMapper();

    static JsonNode load(String name) throws IOException {
        try (InputStream in = VectorsTest.class.getResourceAsStream("/vectors/" + name)) {
            return JSON.readTree(in);
        }
    }

    @TestFactory
    Stream<DynamicTest> counterVectors() throws IOException {
        JsonNode scenarios = load("counters.json");
        assertTrue(scenarios.size() >= 20, "scenarios: " + scenarios.size());
        List<DynamicTest> tests = new ArrayList<>();
        for (JsonNode scenario : scenarios) {
            tests.add(DynamicTest.dynamicTest(scenario.get("name").asText(), () -> {
                SlidingWindowLog log = new SlidingWindowLog();
                int n = 0;
                for (JsonNode s : scenario.get("steps")) {
                    List<Rule> rules = new ArrayList<>();
                    for (JsonNode r : s.get(1)) {
                        rules.add(new Rule(capped(r.get(0)), capped(r.get(1))));
                    }
                    Decision d = log.recordAndAllow(s.get(0).asText(), rules, s.get(2).asLong());
                    String at = "step " + n++ + " " + s;
                    assertEquals(s.get(3).asBoolean(), d.allowed(), at);
                    assertEquals(s.get(4).asLong(), d.retryAfterMs(), at);
                    assertEquals(s.get(5).asInt(), log.keyCount(), at);
                }
            }));
        }
        return tests.stream();
    }

    /** The HTTP layer caps huge integers; the counter vector with 10**30 is fed the same way. */
    private static long capped(JsonNode n) {
        return n.bigIntegerValue().min(java.math.BigInteger.ONE.shiftLeft(62)).longValueExact();
    }

    @TestFactory
    Stream<DynamicTest> httpVectors() throws IOException {
        JsonNode cases = load("http.json");
        assertTrue(cases.size() >= 60, "cases: " + cases.size());
        List<DynamicTest> tests = new ArrayList<>();
        for (JsonNode c : cases) {
            tests.add(DynamicTest.dynamicTest(c.get("name").asText(), () -> {
                // A fresh app per case, the clock stopped at 1000 ms, as the Python side ran it.
                MockMvc mvc = MockMvcBuilders.standaloneSetup(new LocalCacheController(new CounterStore(() -> 1000))).build();
                for (JsonNode step : c.get("steps")) {
                    check(step, mvc);
                }
            }));
        }
        return tests.stream();
    }

    private static void check(JsonNode step, MockMvc mvc) throws Exception {
        MockHttpServletRequestBuilder req = request(HttpMethod.valueOf(step.get("method").asText()), URI.create(step.get("path").asText()));
        step.get("headers").fields().forEachRemaining(h -> req.header(h.getKey(), h.getValue().asText()));
        if (step.has("body")) {
            req.content(step.get("body").asText().getBytes(java.nio.charset.StandardCharsets.UTF_8));
        } else if (step.has("bodyBase64")) {
            req.content(Base64.getDecoder().decode(step.get("bodyBase64").asText()));
        }
        MockHttpServletResponse res = mvc.perform(req).andReturn().getResponse();
        String at = step.toString();
        assertEquals(step.get("status").asInt(), res.getStatus(), at);
        assertEquals(textOrNull(step.get("allow")), res.getHeader("Allow"), at);
        assertEquals(textOrNull(step.get("contentType")), res.getContentType(), at);
        if (step.has("location")) {
            URI location = URI.create(res.getHeader("Location"));
            String path = location.getRawPath() + (location.getRawQuery() == null ? "" : "?" + location.getRawQuery());
            assertEquals(step.get("location").asText(), path, at);
        } else {
            assertNull(res.getHeader("Location"), at);
        }
        JsonNode actual = res.getContentAsByteArray().length == 0 ? null : JSON.readTree(res.getContentAsByteArray());
        if (step.has("errors")) {
            JsonNode errors = actual.get("detail");
            assertEquals(step.get("errors").size(), errors.size(), at + " got " + actual);
            for (int i = 0; i < errors.size(); i++) {
                JsonNode want = step.get("errors").get(i);
                assertEquals(want.get("type"), errors.get(i).get("type"), at);
                assertEquals(want.get("msg"), errors.get(i).get("msg"), at);
                if (!want.get("loc").isNull()) { // a JSON syntax error is compared by type only
                    assertEquals(want.get("loc"), errors.get(i).get("loc"), at);
                }
            }
        } else if (step.has("response")) {
            assertEquals(step.get("response"), actual, at);
        } else {
            assertNull(actual, at);
        }
    }

    private static String textOrNull(JsonNode n) {
        return n == null || n.isNull() ? null : n.asText();
    }
}
