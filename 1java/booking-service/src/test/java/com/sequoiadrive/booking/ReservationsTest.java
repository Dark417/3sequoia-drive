package com.sequoiadrive.booking;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.fasterxml.jackson.databind.JsonNode;
import com.sequoiadrive.common.BusinessException;
import com.sequoiadrive.common.DateTimes;
import io.grpc.Deadline;
import jakarta.persistence.EntityManager;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Iterator;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.Callable;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.stream.Stream;
import org.junit.jupiter.api.DynamicTest;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.TestFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.support.TransactionTemplate;

@SpringBootTest(properties = {BookingTestDb.URL, BookingTestDb.SECRET})
class ReservationsTest {
    static final Instant PICKUP = Instant.parse("2030-06-01T10:00:00Z");
    static final Pricing.Price PRICE = Pricing.quote(5000, PICKUP, PICKUP.plusSeconds(2 * 86400));

    private static final Deadline SOON = Deadline.after(600, TimeUnit.SECONDS);

    @Autowired Reservations reservations;
    @Autowired JdbcTemplate jdbc;
    @Autowired TransactionTemplate transaction;
    @Autowired EntityManager em;

    // The `sql` column of sqlite_master as SQLAlchemy writes it for 2python/booking_service/models.py
    // (read from a database created by 2python on 2026-12-15; the P9 columns from 2026-12-25); only the whitespace is normalised.
    static final Map<String, String> PYTHON_SQL = Map.of(
            "reservations", "CREATE TABLE reservations ( id VARCHAR NOT NULL, confirmation_code VARCHAR NOT NULL,"
                    + " vehicle_id VARCHAR NOT NULL, customer_id VARCHAR NOT NULL, pickup_at DATETIME NOT NULL,"
                    + " return_at DATETIME NOT NULL, status VARCHAR NOT NULL, days INTEGER NOT NULL,"
                    + " daily_rate_cents INTEGER NOT NULL, subtotal_cents INTEGER NOT NULL, tax_cents INTEGER NOT NULL,"
                    + " total_cents INTEGER NOT NULL, created_at DATETIME NOT NULL, picked_up_at DATETIME, returned_at DATETIME,"
                    + " odometer_out INTEGER, odometer_in INTEGER, fuel_out INTEGER, fuel_in INTEGER, late_fee_cents INTEGER,"
                    + " final_total_cents INTEGER, hold_key VARCHAR, booked_class VARCHAR, pickup_location_id VARCHAR,"
                    + " dropoff_location_id VARCHAR, move_pending BOOLEAN DEFAULT 0 NOT NULL, payment_method VARCHAR, authorization_key VARCHAR,"
                    + " host_id VARCHAR, pickup_address VARCHAR, expires_at DATETIME,"
                    + " cancelled_by_host BOOLEAN DEFAULT 0 NOT NULL, payment_pending BOOLEAN DEFAULT 0 NOT NULL, PRIMARY KEY (id),"
                    + " UNIQUE (confirmation_code) )",
            "reservation_line_items", "CREATE TABLE reservation_line_items ( reservation_id VARCHAR NOT NULL, position INTEGER NOT NULL,"
                    + " kind VARCHAR NOT NULL, option_code VARCHAR, quantity INTEGER NOT NULL, amount_cents INTEGER NOT NULL,"
                    + " PRIMARY KEY (reservation_id, position), FOREIGN KEY(reservation_id) REFERENCES reservations (id) )",
            "ix_reservations_move_pending", "CREATE INDEX ix_reservations_move_pending ON reservations (move_pending)",
            "ix_reservations_payment_pending", "CREATE INDEX ix_reservations_payment_pending ON reservations (payment_pending)",
            "ix_reservations_customer_id", "CREATE INDEX ix_reservations_customer_id ON reservations (customer_id)",
            "ix_reservations_status_pickup_at", "CREATE INDEX ix_reservations_status_pickup_at ON reservations (status, pickup_at)",
            // P10, read from a database created by 2python on 2026-12-30
            "reviews", "CREATE TABLE reviews ( id INTEGER NOT NULL, reservation_id VARCHAR NOT NULL, author_role VARCHAR NOT NULL,"
                    + " author_id VARCHAR NOT NULL, stars INTEGER NOT NULL, text VARCHAR, created_at DATETIME NOT NULL,"
                    + " hidden BOOLEAN DEFAULT 0 NOT NULL, PRIMARY KEY (id), UNIQUE (reservation_id, author_role),"
                    + " FOREIGN KEY(reservation_id) REFERENCES reservations (id) )",
            "ix_reviews_reservation_id", "CREATE INDEX ix_reviews_reservation_id ON reviews (reservation_id)");

    private Reservation add(String id, String customerId, String vehicleId, Instant pickupAt, Instant returnAt, Pricing.Price price, Instant now) {
        return add(reservations, id, customerId, vehicleId, pickupAt, returnAt, price, now);
    }

    private Reservation add(Reservations to, String id, String customerId, String vehicleId, Instant pickupAt, Instant returnAt,
            Pricing.Price price, Instant now) {
        return to.insert(new Reservation(id, to.newCode(), vehicleId, customerId, pickupAt, returnAt, price, now, null), SOON,
                row -> redrawn.add(row.getConfirmationCode()));
    }

    private final List<String> redrawn = new ArrayList<>();

    @Test
    void schemaEqualsWhatPythonCreates() {
        Map<String, String> got = new TreeMap<>();
        jdbc.query("select name, sql from sqlite_master where sql is not null and name not like 'sqlite_%'",
                rs -> { got.put(rs.getString(1), rs.getString(2).replaceAll("\\s+", " ").trim()); });
        assertEquals(new TreeMap<>(PYTHON_SQL), got);
    }

    @Test
    void rowIsStoredTheWayPythonStoresIt() {
        Reservation r = add("row-1", "7", "3", PICKUP, PICKUP.plusSeconds(2 * 86400), PRICE,
                Instant.parse("2030-01-01T00:00:00Z"));
        Map<String, Object> row = jdbc.queryForMap("select * from reservations where id = 'row-1'");
        assertEquals("2030-06-01 10:00:00.000000", row.get("pickup_at"));
        assertEquals("2030-06-03 10:00:00.000000", row.get("return_at"));
        assertEquals("2030-01-01 00:00:00.000000", row.get("created_at"));
        assertEquals("CONFIRMED", row.get("status"));
        assertEquals(r.getConfirmationCode(), row.get("confirmation_code"));
        assertTrue(r.getConfirmationCode().matches("SQ-[ABCDEFGHJKMNPQRSTUVWXYZ23456789]{6}"), r.getConfirmationCode());
        assertEquals(2, row.get("days"));
        assertEquals(10000, row.get("subtotal_cents"));
        assertEquals(825, row.get("tax_cents"));
        assertEquals(10825, row.get("total_cents"));
        Reservation back = reservations.find(r.getConfirmationCode(), "7").orElseThrow();
        assertEquals(PICKUP, back.getPickupAt());
        assertEquals(ReservationStatus.CONFIRMED, back.getStatus());
        assertEquals(10825, back.getTotalCents());
    }

    /** Each vector runs the same cases as the Python resolver: row status, owner, caller, known code, "now". */
    @TestFactory
    Stream<DynamicTest> cancelTransitionVectors() throws Exception {
        JsonNode vectors = PricingTest.load("transitions.json");
        assertTrue(vectors.size() >= 56, "vectors: " + vectors.size());
        List<DynamicTest> tests = new ArrayList<>();
        int n = 0;
        for (JsonNode v : vectors) {
            String id = "t" + n++;
            String name = v.get("status").asText() + " row of " + v.get("rowCustomer").asText() + ", caller "
                    + v.get("caller").asText() + ", known " + v.get("codeKnown").asBoolean() + ", now "
                    + v.get("nowOffsetSeconds").asLong() + " s from pickup";
            tests.add(DynamicTest.dynamicTest(name, () -> checkTransition(id, v)));
        }
        return tests.stream();
    }

    private void checkTransition(String id, JsonNode v) {
        Instant pickup = DateTimes.parse(v.get("pickupAt").asText());
        Reservation row = add(id, v.get("rowCustomer").asText(), "1", pickup, pickup.plusSeconds(2 * 86400),
                PRICE, pickup.minusSeconds(30 * 86400));
        jdbc.update("update reservations set status = ? where id = ?", v.get("status").asText(), id);
        String code = v.get("codeKnown").asBoolean() ? row.getConfirmationCode() : "SQ-NOPE22";
        Instant now = pickup.plusSeconds(v.get("nowOffsetSeconds").asLong());
        JsonNode outcome = v.get("outcome");
        if (outcome.has("error")) {
            BusinessException e = assertThrows(BusinessException.class,
                    () -> reservations.cancel(code, v.get("caller").asText(), now));
            assertEquals(outcome.get("error").asText(), e.getCode());
            assertEquals(v.get("status").asText(), jdbc.queryForObject("select status from reservations where id = ?", String.class, id));
        } else {
            Reservation cancelled = reservations.cancel(code, v.get("caller").asText(), now);
            assertEquals(outcome.get("status").asText(), cancelled.getStatus().name());
            assertEquals(outcome.get("status").asText(), jdbc.queryForObject("select status from reservations where id = ?", String.class, id));
        }
    }

    @Test
    void concurrentCancelsHaveOneWinner() throws Exception {
        Reservation r = add("race", "9", "1", PICKUP, PICKUP.plusSeconds(86400), PRICE, PICKUP.minusSeconds(86400));
        Instant now = PICKUP.minusSeconds(3600);
        ExecutorService pool = Executors.newFixedThreadPool(8);
        try {
            List<Future<String>> results = new ArrayList<>();
            for (int i = 0; i < 8; i++) {
                results.add(pool.submit((Callable<String>) () -> {
                    try {
                        return reservations.cancel(r.getConfirmationCode(), "9", now).getStatus().name();
                    } catch (BusinessException e) {
                        return e.getCode();
                    }
                }));
            }
            Map<String, Integer> counts = new TreeMap<>();
            for (Future<String> f : results) {
                counts.merge(f.get(), 1, Integer::sum);
            }
            assertEquals(Map.of("CANCELLED", 1, "CANNOT_CANCEL", 7), counts);
        } finally {
            pool.shutdownNow();
        }
    }

    @Test
    void listIsNewestFirstThenIdAndOnlyMine() {
        Instant t0 = Instant.parse("2030-01-01T00:00:00Z");
        add("l-b", "list-user", "1", PICKUP, PICKUP.plusSeconds(86400), PRICE, t0);
        add("l-a", "list-user", "1", PICKUP, PICKUP.plusSeconds(86400), PRICE, t0);
        add("l-c", "list-user", "1", PICKUP, PICKUP.plusSeconds(86400), PRICE, t0.plusSeconds(60));
        add("l-x", "other-user", "1", PICKUP, PICKUP.plusSeconds(86400), PRICE, t0.plusSeconds(120));
        assertEquals(List.of("l-c", "l-a", "l-b"), reservations.list("list-user").stream().map(Reservation::getId).toList());
    }

    @Test
    void takenConfirmationCodeIsDrawnAgainFiveTimesAtMost() {
        add("c-1", "5", "1", PICKUP, PICKUP.plusSeconds(86400), PRICE, PICKUP);
        String taken = jdbc.queryForObject("select confirmation_code from reservations where id = 'c-1'", String.class);
        Iterator<String> draws = List.of(taken, taken, "SQ-FRESH2").iterator();
        Reservations twice = new Reservations(em, transaction, draws::next);
        assertEquals("SQ-FRESH2", add(twice, "c-2", "5", "1", PICKUP, PICKUP.plusSeconds(86400), PRICE, PICKUP).getConfirmationCode());
        assertEquals(List.of(taken, "SQ-FRESH2"), redrawn, "fleet is told every time");

        int[] attempts = {0};
        Reservations always = new Reservations(em, transaction, () -> { attempts[0]++; return taken; });
        assertThrows(RuntimeException.class,
                () -> add(always, "c-3", "5", "1", PICKUP, PICKUP.plusSeconds(86400), PRICE, PICKUP));
        assertEquals(Reservations.CODE_ATTEMPTS, attempts[0]);
    }
}
