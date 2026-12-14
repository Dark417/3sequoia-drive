package com.sequoiadrive.common;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.io.InputStream;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.OptionalLong;
import java.util.stream.Stream;
import org.junit.jupiter.api.DynamicTest;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.TestFactory;

/** Every vector written by 1java/tools/make_vectors.py from the 2python functions, one test each. */
class VectorsTest {
    static JsonNode load(String name) throws IOException {
        try (InputStream in = VectorsTest.class.getResourceAsStream("/vectors/" + name)) {
            return new ObjectMapper().readTree(in);
        }
    }

    static Instant fromMicros(long micros) {
        return Instant.ofEpochSecond(Math.floorDiv(micros, 1_000_000L), Math.floorMod(micros, 1_000_000L) * 1000L);
    }

    @TestFactory
    Stream<DynamicTest> dateTimeParse() throws IOException {
        List<DynamicTest> tests = new ArrayList<>();
        for (JsonNode v : load("datetime.json").get("parse")) {
            String input = v.get("input").asText();
            tests.add(DynamicTest.dynamicTest("parse " + input.replace("\n", "\\n"), () -> {
                if (v.get("ok").asBoolean()) {
                    Instant parsed = DateTimes.parse(input);
                    assertEquals(fromMicros(v.get("epochMicros").asLong()), parsed);
                    assertEquals(v.get("output").asText(), DateTimes.format(parsed));
                } else {
                    IllegalArgumentException e = assertThrows(IllegalArgumentException.class, () -> DateTimes.parse(input));
                    assertEquals(v.get("message").asText(), e.getMessage());
                }
            }));
        }
        assertTrue(tests.size() > 50);
        return tests.stream();
    }

    @TestFactory
    Stream<DynamicTest> dateTimeFormat() throws IOException {
        List<DynamicTest> tests = new ArrayList<>();
        for (JsonNode v : load("datetime.json").get("format")) {
            long micros = v.get("epochMicros").asLong();
            tests.add(DynamicTest.dynamicTest("format " + micros,
                    () -> assertEquals(v.get("output").asText(), DateTimes.format(fromMicros(micros)))));
        }
        return tests.stream();
    }

    @TestFactory
    Stream<DynamicTest> ids() throws IOException {
        List<DynamicTest> tests = new ArrayList<>();
        for (JsonNode v : load("ids.json")) {
            String input = v.get("input").asText();
            String label = input.length() > 30 ? input.substring(0, 30) + "..." : input;
            tests.add(DynamicTest.dynamicTest("id '" + label + "'", () -> {
                OptionalLong expected = v.get("output").isNull() ? OptionalLong.empty() : OptionalLong.of(v.get("output").asLong());
                assertEquals(expected, Ids.parse(input));
                expected.ifPresent(id -> assertEquals(input, Ids.format(id)));
            }));
        }
        return tests.stream();
    }

    /** Review PR #2 round 2: a JVM whose default locale prints non-ASCII digits still formats ASCII. */
    @Test
    void formatIgnoresTheDefaultLocale() {
        Locale saved = Locale.getDefault(Locale.Category.FORMAT);
        try {
            Locale.setDefault(Locale.Category.FORMAT, Locale.forLanguageTag("ar-EG-u-nu-arab"));
            assertEquals("2026-12-10T12:34:56Z", DateTimes.format(Instant.parse("2026-12-10T12:34:56.789Z")));
        } finally {
            Locale.setDefault(Locale.Category.FORMAT, saved);
        }
    }
}
