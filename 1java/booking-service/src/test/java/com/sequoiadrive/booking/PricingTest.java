package com.sequoiadrive.booking;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.sequoiadrive.common.DateTimes;
import java.io.IOException;
import java.io.InputStream;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.stream.Stream;
import org.junit.jupiter.api.DynamicTest;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.TestFactory;

/** Every quote and day-count vector written by 1java/tools/make_vectors.py from 2python's pricing.py. */
class PricingTest {
    static JsonNode load(String name) throws IOException {
        try (InputStream in = PricingTest.class.getResourceAsStream("/vectors/" + name)) {
            return new ObjectMapper().readTree(in);
        }
    }

    @TestFactory
    Stream<DynamicTest> quoteVectors() throws IOException {
        JsonNode vectors = load("quote.json");
        assertTrue(vectors.size() > 500, "vectors: " + vectors.size());
        List<DynamicTest> tests = new ArrayList<>();
        for (JsonNode v : vectors) {
            String name = v.get("pickupAt").asText() + " to " + v.get("returnAt").asText() + " at "
                    + v.get("dailyRateCents").asLong();
            tests.add(DynamicTest.dynamicTest(name, () -> check(v)));
        }
        return tests.stream();
    }

    private static void check(JsonNode v) {
        // The same steps as the API: parse, drop the fraction, validate, then quote.
        Instant pickup = Pricing.wholeSeconds(DateTimes.parse(v.get("pickupAt").asText()));
        Instant ret = Pricing.wholeSeconds(DateTimes.parse(v.get("returnAt").asText()));
        Instant now = DateTimes.parse(v.get("now").asText());
        Optional<String> error = Pricing.validateTimes(pickup, ret, now);
        assertEquals(v.get("error").isNull() ? Optional.empty() : Optional.of(v.get("error").asText()), error);
        if (error.isEmpty()) {
            Pricing.Price price = Pricing.quote(v.get("dailyRateCents").asLong(), pickup, ret);
            assertEquals(v.get("days").asInt(), price.days());
            assertEquals(v.get("dailyRateCents").asLong(), price.dailyRateCents());
            assertEquals(v.get("subtotalCents").asLong(), price.subtotalCents());
            assertEquals(v.get("taxCents").asLong(), price.taxCents());
            assertEquals(v.get("totalCents").asLong(), price.totalCents());
            List<Pricing.Item> items = new ArrayList<>();
            v.get("items").fields().forEachRemaining(i -> items.add(new Pricing.Item(i.getKey(), i.getValue().asLong())));
            assertEquals(items, price.items());
        }
    }

    @Test
    void onlyTheRentalIsDiscountedAndTheTaxComesAfterIt() {
        Instant p = Instant.parse("2030-06-01T10:00:00Z");
        Pricing.Price price = Pricing.quote(5000, p, p.plusSeconds(28 * 24 * 3600), new Pricing.Extras(Map.of("INSURANCE", 1), 7500, 1000));
        assertEquals(List.of(new Pricing.Item("RENTAL", 140000), new Pricing.Item("MONTHLY_DISCOUNT", -28000),
                new Pricing.Item("OPTION", 42000, "INSURANCE", 1), new Pricing.Item("ONE_WAY_FEE", 7500),
                new Pricing.Item("AIRPORT_FEE", 1000), new Pricing.Item("TAX", 13406)), price.items());
    }

    @Test
    void namedDayCounts() {
        Instant p = Instant.parse("2030-06-01T10:00:00Z");
        assertEquals(4, Pricing.quote(100, p, p.plusSeconds(73 * 3600)).days());
        assertEquals(1, Pricing.quote(100, p, p.plusSeconds(1)).days());
        assertEquals(1, Pricing.quote(100, p, p.plusSeconds(24 * 3600)).days());
        assertEquals(2, Pricing.quote(100, p, p.plusSeconds(24 * 3600 + 1)).days());
        Instant now = p.minusSeconds(1);
        assertEquals(Optional.empty(), Pricing.validateTimes(p, p.plusSeconds(720 * 3600), now));
        assertEquals(Optional.of("RENTAL_TOO_LONG"), Pricing.validateTimes(p, p.plusSeconds(721 * 3600), now));
    }
}
