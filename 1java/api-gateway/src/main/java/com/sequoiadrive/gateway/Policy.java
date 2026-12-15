package com.sequoiadrive.gateway;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeSet;

/** A rate-limit policy (2python `sequoia_common.ratelimit.Policy`): a sustained rule and a 1-second burst rule. */
record Policy(String name, long sustainedLimit, long windowSeconds, long burstLimit) {
    static final long BURST_WINDOW_MS = 1000;
    private static final Set<String> FIELDS = Set.of("sustained_limit", "window_seconds", "burst_limit");
    private static final ObjectMapper JSON = new ObjectMapper();

    List<Rule> rules() {
        return List.of(new Rule(sustainedLimit, windowSeconds * 1000), new Rule(burstLimit, BURST_WINDOW_MS));
    }

    /** `{"<name>": {"sustained_limit": n, "window_seconds": n, "burst_limit": n}, ...}`; IllegalArgumentException if anything is off. */
    static Map<String, Policy> parse(String text) {
        JsonNode data;
        try {
            data = JSON.readTree(text);
        } catch (IOException e) {
            throw new IllegalArgumentException("policy file is not JSON: " + e.getMessage(), e);
        }
        if (data == null || !data.isObject() || data.isEmpty()) {
            throw new IllegalArgumentException("policy file must be a non-empty JSON object");
        }
        Map<String, Policy> policies = new LinkedHashMap<>();
        for (Iterator<Map.Entry<String, JsonNode>> it = data.fields(); it.hasNext(); ) {
            Map.Entry<String, JsonNode> e = it.next();
            JsonNode f = e.getValue();
            Set<String> names = new TreeSet<>();
            if (f.isObject()) {
                f.fieldNames().forEachRemaining(names::add);
            }
            if (!f.isObject() || !names.equals(FIELDS)) {
                throw new IllegalArgumentException("policy '" + e.getKey() + "' must have exactly sustained_limit, window_seconds, burst_limit");
            }
            long[] v = new long[3];
            int i = 0;
            for (String name : List.of("sustained_limit", "window_seconds", "burst_limit")) {
                JsonNode n = f.get(name);
                if (!n.isIntegralNumber() || !n.canConvertToLong() || n.asLong() < 1) {
                    throw new IllegalArgumentException("policy '" + e.getKey() + "': every value must be a positive integer");
                }
                v[i++] = n.asLong();
            }
            policies.put(e.getKey(), new Policy(e.getKey(), v[0], v[1], v[2]));
        }
        return policies;
    }
}
