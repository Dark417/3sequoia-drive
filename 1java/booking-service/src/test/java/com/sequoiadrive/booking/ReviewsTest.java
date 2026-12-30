package com.sequoiadrive.booking;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.time.Duration;
import java.time.Instant;
import java.util.List;
import org.junit.jupiter.api.Test;

/** P10-F1-T2: the rules of a review's text and the one rule of "public", the vectors of 2python's tests/unit/test_reviews.py. */
class ReviewsTest {
    private static final Instant RETURNED = Instant.parse("2026-12-01T12:00:00Z");

    private static ReviewRow review(String role, boolean hidden) {
        ReviewRow r = new ReviewRow("r", role, "1", 4, null, RETURNED);
        if (hidden) {
            r.hide();
        }
        return r;
    }

    @Test
    void brokenRules() {
        Object[][] cases = {{0, null}, {6, null}, {5, "x".repeat(1001)}, {5, "a\u0000b"}, {5, "a\u007fb"}, {5, "a\u009fb"}, {5, "\ud800"}, {5, "a\nb"}};
        for (Object[] c : cases) {
            assertThrows(IllegalArgumentException.class, () -> Reviews.cleanText((int) c[0], (String) c[1]), String.valueOf(c[1]));
        }
    }

    @Test
    void savedText() {
        String car = "\uD83D\uDE97"; // one code point, two chars
        String[][] cases = {{null, null}, {"   ", null}, {"  ok  ", "ok"}, {"\u00a0ok\u00a0", "\u00a0ok\u00a0"}, {car.repeat(1000), car.repeat(1000)},
                {" " + "x".repeat(1000) + " ", "x".repeat(1000)}};
        for (String[] c : cases) {
            assertEquals(c[1], Reviews.cleanText(1, c[0]), String.valueOf(c[0]));
        }
    }

    @Test
    void publicWhenBothWroteOrAfter14Days() {
        ReviewRow guest = review("CUSTOMER", false);
        ReviewRow host = review("HOST", false);
        Instant just = RETURNED.plus(Duration.ofHours(1));
        assertFalse(Reviews.isPublic(guest, List.of(guest), "7", RETURNED, just));
        assertTrue(Reviews.isPublic(guest, List.of(guest, host), "7", RETURNED, just));
        assertFalse(Reviews.isPublic(guest, List.of(guest), "7", RETURNED, RETURNED.plus(Reviews.WINDOW).minusSeconds(1)));
        assertTrue(Reviews.isPublic(guest, List.of(guest), "7", RETURNED, RETURNED.plus(Reviews.WINDOW)));
    }

    @Test
    void aCompanyVehicleHasNoHostSideAndHiddenIsNeverPublic() {
        ReviewRow guest = review("CUSTOMER", false);
        assertTrue(Reviews.isPublic(guest, List.of(guest), null, RETURNED, RETURNED));
        ReviewRow hidden = review("CUSTOMER", true);
        assertFalse(Reviews.isPublic(hidden, List.of(hidden, review("HOST", false)), "7", RETURNED, RETURNED.plus(Reviews.WINDOW.multipliedBy(2))));
    }
}
