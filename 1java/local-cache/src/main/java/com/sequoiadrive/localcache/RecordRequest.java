package com.sequoiadrive.localcache;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.JsonNodeFactory;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.math.BigInteger;
import java.util.ArrayList;
import java.util.List;

/**
 * The body of `POST /v1/record`, validated the way 2python's pydantic model does: `key` is 1 to 256 characters, `rules` is 1 to 8
 * objects with positive integer `limit` and `window_ms` (unknown fields are ignored). Errors are FastAPI-shaped
 * (`type`, `loc`, `msg`); `input` and `ctx` are not sent.
 */
record RecordRequest(String key, List<Rule> rules) {
    private static final BigInteger CAP = BigInteger.ONE.shiftLeft(62); // Python ints are unbounded; larger values act the same

    /** Either `request` or a non-empty `errors`. */
    record Result(RecordRequest request, ArrayNode errors) {}

    static ObjectNode error(String type, String msg, Object... loc) {
        ObjectNode e = JsonNodeFactory.instance.objectNode().put("type", type);
        ArrayNode path = e.putArray("loc");
        for (Object p : loc) {
            if (p instanceof Integer i) {
                path.add(i);
            } else {
                path.add(p.toString());
            }
        }
        e.put("msg", msg);
        return e;
    }

    static Result validate(JsonNode body) {
        ArrayNode errors = JsonNodeFactory.instance.arrayNode();
        if (!body.isObject()) {
            errors.add(notObject("body"));
            return new Result(null, errors);
        }
        String key = null;
        JsonNode k = body.get("key");
        if (k == null) {
            errors.add(error("missing", "Field required", "body", "key"));
        } else if (!k.isTextual()) {
            errors.add(error("string_type", "Input should be a valid string", "body", "key"));
        } else {
            int n = k.textValue().codePointCount(0, k.textValue().length());
            if (n < 1) {
                errors.add(error("string_too_short", "String should have at least 1 character", "body", "key"));
            } else if (n > 256) {
                errors.add(error("string_too_long", "String should have at most 256 characters", "body", "key"));
            } else {
                key = k.textValue();
            }
        }
        List<Rule> rules = rules(body.get("rules"), errors);
        return errors.isEmpty() ? new Result(new RecordRequest(key, rules), null) : new Result(null, errors);
    }

    private static List<Rule> rules(JsonNode node, ArrayNode errors) {
        if (node == null) {
            errors.add(error("missing", "Field required", "body", "rules"));
        } else if (!node.isArray()) {
            errors.add(error("list_type", "Input should be a valid list", "body", "rules"));
        } else if (node.isEmpty()) {
            errors.add(error("too_short", "List should have at least 1 item after validation, not 0", "body", "rules"));
        } else if (node.size() > 8) {
            errors.add(error("too_long", "List should have at most 8 items after validation, not " + node.size(), "body", "rules"));
        } else {
            List<Rule> rules = new ArrayList<>();
            for (int i = 0; i < node.size(); i++) {
                JsonNode item = node.get(i);
                if (!item.isObject()) {
                    errors.add(notObject("body", "rules", i));
                    continue;
                }
                long limit = positive(item, "limit", i, errors);
                long window = positive(item, "window_ms", i, errors);
                if (limit > 0 && window > 0) {
                    rules.add(new Rule(limit, window));
                }
            }
            return rules;
        }
        return List.of();
    }

    /** The value, or 0 after adding an error. */
    private static long positive(JsonNode item, String field, int index, ArrayNode errors) {
        JsonNode v = item.get(field);
        if (v == null) {
            errors.add(error("missing", "Field required", "body", "rules", index, field));
        } else if (!v.isIntegralNumber()) { // a float (even 1.0), a string, a boolean or null
            errors.add(error("int_type", "Input should be a valid integer", "body", "rules", index, field));
        } else if (v.bigIntegerValue().signum() <= 0) {
            errors.add(error("greater_than", "Input should be greater than 0", "body", "rules", index, field));
        } else {
            return v.bigIntegerValue().min(CAP).longValueExact();
        }
        return 0;
    }

    static ObjectNode notObject(Object... loc) {
        return error("model_attributes_type", "Input should be a valid dictionary or object to extract fields from", loc);
    }
}
