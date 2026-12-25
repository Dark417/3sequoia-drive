package com.sequoiadrive.booking;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.sequoiadrive.common.UncodedException;
import io.grpc.Deadline;
import io.grpc.Status;
import jakarta.persistence.EntityManager;
import java.time.Duration;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.TimeUnit;
import java.util.stream.IntStream;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.transaction.support.TransactionTemplate;

/** P6-F6: after a stop at any step of a change there may be one hold too many, never one too few (2python: test_changes.py). */
@SpringBootTest(properties = {BookingTestDb.URL, BookingTestDb.SECRET, "no-show.every-seconds=86400"})
class ChangesTest {
    static final Instant T0 = Instant.parse("2030-06-01T10:00:00Z");
    static final Deadline LATER = Deadline.after(600, TimeUnit.SECONDS);
    static final FakeFleet FLEET = new FakeFleet();
    static final FakePayments BANK = new FakePayments();

    @DynamicPropertySource
    static void fleetTarget(DynamicPropertyRegistry registry) {
        registry.add("fleet.grpc.target", FLEET::target);
        registry.add("payment.grpc.target", BANK::target);
    }

    @AfterAll
    static void stopFleet() throws InterruptedException {
        FLEET.stop();
        BANK.stop();
    }

    @Autowired Changes changes;
    @Autowired Reservations reservations;
    @Autowired NoShows noShows;
    @Autowired Undo undo;
    @Autowired FleetClient client;
    @Autowired JdbcTemplate jdbc;
    @Autowired EntityManager em;
    @Autowired TransactionTemplate transaction;

    Reservation booked;

    /** Vehicle 1 from T0 for two days. */
    @BeforeEach
    void book() {
        FLEET.reset();
        BANK.reset();
        jdbc.update("delete from reservation_line_items");
        jdbc.update("delete from reservations");
        Instant end = day(2);
        client.createHold("1", T0, end, "r1");
        booked = reservations.insert(new Reservation("r1", "SQ-ONE", "1", "7", T0, end, Pricing.quote(4200, T0, end), day(-1), null), LATER, row -> { });
    }

    static Instant day(int n) {
        return T0.plus(n, ChronoUnit.DAYS);
    }

    Optional<Reservation> move(Reservation row, int first, int last, Deadline commitBy) {
        return changes.replaceHold(row, "1", day(first), day(last), LATER, commitBy, Map.of("pickupAt", day(first), "returnAt", day(last)), () -> true);
    }

    Reservation stored() {
        return reservations.findById("r1", "7").orElseThrow();
    }

    /** "first-last" of every hold, in days from T0. */
    static List<String> held() {
        return FLEET.holds().stream().map(h -> Duration.between(T0, h.start()).toDays() + "-" + Duration.between(T0, h.end()).toDays()).sorted().toList();
    }

    @Test
    void aChangeMovesTheHold() {
        Reservation changed = move(booked, 1, 4, LATER).orElseThrow();
        assertEquals(day(1), changed.getPickupAt());
        assertEquals(day(4), changed.getReturnAt());
        assertTrue(changed.getHold().startsWith("r1#"), changed.getHold());
        assertEquals(changed.getHold() + " SQ-ONE", FLEET.codes.get(1));
        assertEquals(List.of("r1"), FLEET.released());
        assertEquals(List.of("1-4"), held());
        assertEquals(changed.getHold(), stored().getHold());
    }

    @Test
    void step1FailsOrLosesItsAnswer() {
        FLEET.fail.put("CreateHold", Status.INTERNAL);
        assertThrows(FleetClient.FleetException.class, () -> move(booked, 3, 5, LATER));
        assertEquals(List.of(), FLEET.released(), "an answer: there is no hold");
        FLEET.fail.clear();
        FLEET.loseAnswer.put("CreateHold", Status.DEADLINE_EXCEEDED);
        assertThrows(FleetClient.FleetException.class, () -> move(booked, 3, 5, LATER));
        assertEquals(List.of("0-2"), held());
        assertEquals(T0, stored().getPickupAt());
        assertEquals("r1", stored().getHold());
    }

    @Test
    void step2ChangesNoRowOrIsTooLate() {
        UncodedException e = assertThrows(UncodedException.class, () -> move(booked, 3, 5, Deadline.after(-1, TimeUnit.SECONDS)));
        assertEquals("the database was busy for too long; nothing is changed", e.getMessage());
        assertEquals(T0, stored().getPickupAt());
        assertEquals(List.of("0-2"), held());
        jdbc.update("update reservations set status = 'ACTIVE'"); // handed over at the same moment
        assertTrue(move(booked, 3, 5, LATER).isEmpty());
        assertEquals(List.of("0-2"), held());
    }

    /** Review PR #12 round 5, finding 1: somebody else is reading, so every statement goes through and only the COMMIT waits. */
    @Test
    void theWaitOfTheCommitCountsToo() throws Exception {
        String url = jdbc.execute((java.sql.Connection c) -> c.getMetaData().getURL());
        try (java.sql.Connection reader = java.sql.DriverManager.getConnection(url)) {
            reader.setAutoCommit(false);
            reader.createStatement().executeQuery("select count(*) from reservations").next();
            long began = System.nanoTime();
            UncodedException e = assertThrows(UncodedException.class, () -> move(booked, 3, 5, Deadline.after(500, TimeUnit.MILLISECONDS)));
            assertEquals("the database was busy for too long; nothing is changed", e.getMessage());
            e = assertThrows(UncodedException.class, () -> reservations.insert(new Reservation("r2", "SQ-TWO", "2", "7", T0, day(1),
                    Pricing.quote(4200, T0, day(1)), day(-1), null), Deadline.after(500, TimeUnit.MILLISECONDS), row -> { }));
            assertEquals("the database was busy for too long; nothing is booked", e.getMessage());
            assertTrue(System.nanoTime() - began < 3_000_000_000L, "SQLite's usual 5 s are over");
            reader.rollback();
        }
        assertEquals(List.of("0-2"), held());
        jdbc.update("update reservations set odometer_out = 1"); // the next user of the connection writes only its own
        assertEquals(1, jdbc.queryForObject("select count(*) from reservations", Integer.class));
        assertEquals(T0, stored().getPickupAt());
        for (int i = 0; i < 8; i++) {
            assertEquals(5000, jdbc.queryForObject("PRAGMA busy_timeout", Integer.class));
        }
    }

    /** Review PR #13, finding 5: the pick-up time passes between the first check and the write. */
    @Test
    void notAllowedAnyMoreOnceTheLockIsThere() {
        assertTrue(changes.replaceHold(booked, "1", day(3), day(5), LATER, LATER, Map.of("pickupAt", day(3)), () -> false).isEmpty());
        assertEquals(T0, stored().getPickupAt());
        assertEquals("r1", stored().getHold());
        assertEquals(List.of("0-2"), held());
    }

    @Test
    void aCommitThatFailsKeepsBothHolds() {
        Changes failing = new Changes(em, new TransactionTemplate(transaction.getTransactionManager()) {
            @Override
            public void executeWithoutResult(java.util.function.Consumer<org.springframework.transaction.TransactionStatus> action) {
                super.executeWithoutResult(action);
                throw new IllegalStateException("no answer to the commit");
            }
        }, client, undo);
        assertThrows(IllegalStateException.class, () -> failing.replaceHold(booked, "1", day(3), day(5), LATER, LATER, Map.of("pickupAt", day(3)), () -> true));
        assertEquals(List.of("0-2", "3-5"), held());
    }

    @Test
    void step3FailsAndLeavesOneHoldTooMany() {
        FLEET.fail.put("ReleaseHold", Status.UNAVAILABLE);
        assertEquals(day(3), move(booked, 3, 5, LATER).orElseThrow().getPickupAt());
        assertEquals(List.of("0-2", "3-5"), held(), "the orphan, until the clean-up");
    }

    /** Two requests read the same row; the one that comes second must not take away the hold of the first. */
    @Test
    void aSecondChangeFromAnOldReadLoses() {
        move(booked, 3, 5, LATER);
        assertThrows(FleetClient.HoldNotAllowedException.class, () -> move(booked, 6, 7, LATER)); // the hold it wants to replace is gone
        assertEquals(List.of("3-5"), held());
        assertEquals(day(3), stored().getPickupAt());
    }

    /** The same change, many times at once, all from the same read: each attempt has its own key, so the winner keeps its hold. */
    @Test
    void ofManyChangesAtOnceTheWinnerKeepsItsHold() {
        long won = IntStream.range(0, 8).parallel().filter(i -> {
            try {
                return move(booked, 10 + 2 * i, 11 + 2 * i, LATER).isPresent();
            } catch (FleetClient.HoldNotAllowedException e) {
                return false;
            }
        }).count();
        assertEquals(1, won);
        assertEquals(List.of(stored().getHold()), FLEET.holds().stream().map(FakeFleet.Hold::reservationId).toList());
        assertEquals(stored().getPickupAt(), FLEET.holds().get(0).start());
    }

    @Test
    void aNoShowReleasesTheHoldOfTheNewDates() {
        String hold = move(booked, 3, 5, LATER).orElseThrow().getHold();
        jdbc.update("update reservations set pickup_at = '2020-01-01 00:00:00.000000'");
        assertEquals(1, noShows.mark());
        assertEquals(List.of("r1", hold), FLEET.released());
        assertEquals(List.of(), held());
    }

    @Test
    void aCancelReleasesTheHoldOfTheNewDates() {
        assertNull(jdbc.queryForObject("select hold_key from reservations", String.class));
        String hold = move(booked, 3, 5, LATER).orElseThrow().getHold();
        Reservation cancelled = reservations.cancel("SQ-ONE", "7", T0);
        assertEquals(ReservationStatus.CANCELLED, cancelled.getStatus());
        assertEquals(hold, cancelled.getHold());
    }
}
