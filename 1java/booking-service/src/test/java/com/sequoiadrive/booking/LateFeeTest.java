package com.sequoiadrive.booking;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.fasterxml.jackson.databind.JsonNode;
import java.io.IOException;
import java.time.Duration;
import java.time.Instant;
import org.junit.jupiter.api.Test;

/** Every late fee vector written by 1java/tools/make_vectors.py from 2python's late_fee.py. */
class LateFeeTest {
    @Test
    void vectors() throws IOException {
        JsonNode vectors = PricingTest.load("late_fee.json");
        assertTrue(vectors.size() > 300, "vectors: " + vectors.size());
        for (JsonNode v : vectors) {
            assertEquals(v.get("lateFeeCents").asLong(), LateFee.cents(Instant.parse(v.get("returnAt").asText()),
                    Instant.parse(v.get("returnedAt").asText()), v.get("dailyRateCents").asLong()), v.toString());
        }
    }

    @Test
    void namedBorders() {
        Instant due = Instant.parse("2030-06-04T10:00:00Z");
        assertEquals(0, LateFee.cents(due, due.plus(Duration.ofMinutes(29)), 5000));
        assertEquals(834, LateFee.cents(due, due.plus(Duration.ofMinutes(30)), 5000));
        assertEquals(5000, LateFee.cents(due, due.plus(Duration.ofHours(5).plusMinutes(1)), 5000));
        assertEquals(7500, LateFee.cents(due, due.plus(Duration.ofHours(27)), 5000));
    }
}
