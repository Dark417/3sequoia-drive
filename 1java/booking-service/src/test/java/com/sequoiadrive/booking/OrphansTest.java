package com.sequoiadrive.booking;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import io.grpc.Deadline;
import io.grpc.Status;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.List;
import java.util.concurrent.TimeUnit;
import java.util.function.BooleanSupplier;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.system.CapturedOutput;
import org.springframework.boot.test.system.OutputCaptureExtension;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;

/** P6-F9: the hourly clean-up (2python: test_orphans.py). Which holds are old, and that maintenance is none, is in FleetGrpcTest. */
@SpringBootTest(properties = {BookingTestDb.URL, BookingTestDb.SECRET, "no-show.every-seconds=86400"})
@ExtendWith(OutputCaptureExtension.class)
class OrphansTest {
    static final Instant START = Instant.parse("2040-01-01T00:00:00Z");
    static final Clock CLOCK = Clock.fixed(Instant.parse("2039-12-01T12:00:00Z"), ZoneOffset.UTC);
    static final FakeFleet FLEET = new FakeFleet();

    @DynamicPropertySource
    static void fleetTarget(DynamicPropertyRegistry registry) {
        registry.add("fleet.grpc.target", FLEET::target);
    }

    @AfterAll
    static void stopFleet() throws InterruptedException {
        FLEET.stop();
    }

    @Autowired Reservations reservations;
    @Autowired FleetClient client;
    @Autowired PaymentClient payments; // nobody listens there
    @Autowired JdbcTemplate jdbc;

    Orphans orphans;

    @BeforeEach
    void clean() {
        FLEET.reset();
        jdbc.update("delete from reservation_line_items");
        jdbc.update("delete from reservations");
        orphans = new Orphans(reservations, client, payments, CLOCK, 1);
    }

    static Instant day(int n) {
        return START.plus(Duration.ofDays(n));
    }

    void reserve(String id, String status, String holdKey) {
        reservations.insert(new Reservation(id, "SQ-" + id, "1", "7", day(0), day(1), Pricing.quote(1, day(0), day(1)), START, null),
                Deadline.after(60, TimeUnit.SECONDS), row -> { });
        jdbc.update("update reservations set status = ?, hold_key = ? where id = ?", status, holdKey, id);
    }

    static List<String> left() {
        return FLEET.holds().stream().map(FakeFleet.Hold::reservationId).toList();
    }

    static void await(BooleanSupplier condition) throws InterruptedException {
        for (int i = 0; i < 500 && !condition.getAsBoolean(); i++) {
            Thread.sleep(20);
        }
        assertTrue(condition.getAsBoolean());
    }

    @Test
    void onlyHoldsWithoutALiveReservationGo() {
        int n = 0;
        for (String key : List.of("confirmed", "active", "cancelled", "completed", "no-show", "nobody", "changed", "changed#new", "changed#lost")) {
            client.createHold("1", day(n), day(++n), key);
        }
        reserve("confirmed", "CONFIRMED", null);
        reserve("active", "ACTIVE", null);
        reserve("cancelled", "CANCELLED", null);
        reserve("completed", "COMPLETED", null);
        reserve("no-show", "NO_SHOW", null);
        reserve("changed", "CONFIRMED", "changed#new");
        assertEquals(6, orphans.release(Orphans.ROUND_TIME));
        assertEquals(List.of("confirmed", "active", "changed#new"), left());
        assertTrue(FLEET.listedBefore.size() > 1, "several pages");
        assertEquals(List.of("2039-12-01T11:50:00Z"), FLEET.listedBefore.stream().distinct().toList(), "ten minutes before now");
        assertEquals(0, orphans.release(Orphans.ROUND_TIME));
    }

    @Test
    void aRoundHasATimeLimit() {
        client.createHold("1", day(0), day(1), "nobody");
        assertEquals(0, orphans.release(Duration.ZERO));
        assertEquals(List.of("nobody"), left());
    }

    @Test
    void aFailedRoundIsLoggedAndTheNextOneWorks(CapturedOutput output) throws Exception {
        client.createHold("1", day(0), day(1), "nobody");
        FLEET.fail.put("ListReservationHolds", Status.UNAVAILABLE);
        FleetClient.FleetException e = assertThrows(FleetClient.FleetException.class, () -> orphans.release(Orphans.ROUND_TIME));
        assertEquals("ListReservationHolds failed: UNAVAILABLE", e.getMessage());
        orphans.start(); // every second here
        try {
            await(() -> output.getOut().contains("the orphan clean-up failed (holds); next try in 1 s"));
            assertEquals(List.of("nobody"), left());
            synchronized (FLEET) {
                FLEET.fail.clear();
            }
            await(() -> left().isEmpty());
        } finally {
            orphans.stop();
        }
        assertEquals(false, orphans.isRunning());
    }

    @Test
    void stoppingDoesNotWaitForTheRound(CapturedOutput output) throws Exception {
        FLEET.delayMillis = 2500;
        orphans.start();
        await(() -> !FLEET.listedBefore.isEmpty());
        long began = System.nanoTime();
        orphans.stop();
        assertTrue(System.nanoTime() - began < 1_500_000_000L);
        assertTrue(output.getOut().contains("stopped with the service") && !output.getOut().contains("clean-up failed"), output.getOut());
    }
}
