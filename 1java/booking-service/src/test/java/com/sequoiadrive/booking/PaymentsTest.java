package com.sequoiadrive.booking;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.when;

import com.netflix.graphql.dgs.DgsQueryExecutor;
import com.sequoiadrive.common.Tokens;
import com.sequoiadrive.user.v1.Customer;
import graphql.ExecutionResult;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.HttpHeaders;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.context.bean.override.mockito.MockitoSpyBean;

/** P7-F5-T4 and T6: booking and payment agree in the end, wherever a call gets lost (2python: test_booking_payments.py, test_one_way.py). */
@SpringBootTest(properties = {BookingTestDb.URL, BookingTestDb.SECRET, "no-show.every-seconds=86400", "pending.every-seconds=86400"})
class PaymentsTest {
    static final String P = "2040-06-01T10:00:00Z";
    static final String R = "2040-06-03T10:00:00Z"; // vehicle 1: 2 days at 5000
    static final int TOTAL = 10825;
    static final String CREATE = "mutation($m: PaymentMethod, $d: ID) { createReservation(vehicleId: \"1\", pickupAt: \"" + P + "\", returnAt: \"" + R
            + "\", paymentMethod: $m, dropoffLocationId: $d) { confirmationCode } }";
    static final String CHANGE = "mutation($c: String!) { changeReservationDates(confirmationCode: $c, pickupAt: \"2040-06-05T10:00:00Z\","
            + " returnAt: \"2040-06-08T10:00:00Z\") { totalCents lineItems { kind amountCents } } }"; // 3 days: 16238
    static final String CANCEL = "mutation($c: String!) { cancelReservation(confirmationCode: $c) { status paymentPending } }";
    static final Tokens TOKENS = new Tokens("test-secret-for-booking-service-0123456789");
    static final FakeFleet FLEET = new FakeFleet();
    static final FakePayments BANK = new FakePayments();

    @DynamicPropertySource
    static void targets(DynamicPropertyRegistry registry) {
        registry.add("fleet.grpc.target", FLEET::target);
        registry.add("payment.grpc.target", BANK::target);
    }

    @AfterAll
    static void stop() throws InterruptedException {
        FLEET.stop();
        BANK.stop();
    }

    @Autowired DgsQueryExecutor graphql;
    @Autowired JdbcTemplate jdbc;
    @Autowired Counter counter;
    @Autowired Pending pending;
    @Autowired NoShows noShows;
    @Autowired Orphans orphans;
    @MockitoSpyBean Reservations reservations;
    @MockitoBean UserClient users;

    @BeforeEach
    void clean() {
        FLEET.reset();
        BANK.reset();
        jdbc.update("delete from reservation_line_items");
        jdbc.update("delete from reservations");
        when(users.getCustomer(anyString(), any())).thenReturn(Optional.of(Customer.newBuilder().setId("7").build()));
    }

    ExecutionResult execute(String query, Map<String, Object> variables) {
        HttpHeaders headers = new HttpHeaders();
        headers.add("Authorization", "Bearer " + TOKENS.issue("7", Clock.systemUTC().instant()));
        return graphql.execute(query, variables, null, headers);
    }

    /** The code of the error, "uncoded" when it has none, null when there is no error. */
    String codeOf(String query, Map<String, Object> variables) {
        ExecutionResult r = execute(query, variables);
        if (r.getErrors().isEmpty()) {
            return null;
        }
        Map<String, Object> extensions = r.getErrors().get(0).getExtensions();
        return extensions == null || extensions.get("code") == null ? "uncoded" : (String) extensions.get("code");
    }

    Reservation row() {
        List<Reservation> rows = reservations.list("7");
        return rows.isEmpty() ? null : rows.get(0);
    }

    Reservation book(String dropoff) {
        Map<String, Object> variables = new HashMap<>();
        variables.put("d", dropoff);
        assertNull(codeOf(CREATE, variables));
        return row();
    }

    Reservation handOverAndReturn(Reservation row, Duration late) {
        counter.pickUp(row.getConfirmationCode(), 1, 8, row.getPickupAt(), null);
        return pending.settle(counter.returnVehicle(row.getConfirmationCode(), 2, 8, row.getReturnAt().plus(late)));
    }

    void nothingIsLeft() {
        assertNull(row());
        assertEquals(List.of(), BANK.openKeys());
        assertTrue(FLEET.holds().isEmpty());
    }

    // --- booking ---

    @Test
    void aCardThatFailsLeavesNothing() {
        assertEquals("PAYMENT_DECLINED", codeOf(CREATE, Map.of("m", "TEST_DECLINED")));
        assertEquals("", BANK.ledger());
        nothingIsLeft();
        assertEquals("PAYMENT_TIMEOUT", codeOf(CREATE, Map.of("m", "TEST_TIMEOUT")));
        assertEquals("AUTHORIZE " + TOTAL + ", VOID " + TOTAL, BANK.ledger(), "the bank was late, and it was given back");
        nothingIsLeft();
    }

    @Test
    void noAnswerFromPaymentBooksNothing() {
        BANK.down.add("Authorize");
        assertEquals("PAYMENT_TIMEOUT", codeOf(CREATE, Map.of()));
        nothingIsLeft();
        assertEquals(1, BANK.closed.size(), "the key is closed, however late the bank comes");
    }

    @Test
    void aRowThatIsNotWrittenGivesTheAuthorizationBack() {
        doThrow(new IllegalStateException("disk full")).when(reservations).insert(any(), any(), any());
        assertTrue(codeOf(CREATE, Map.of()) != null);
        nothingIsLeft();
        assertEquals("AUTHORIZE " + TOTAL + ", VOID " + TOTAL, BANK.ledger());
    }

    // --- cancel, no-show, return ---

    /** PR #14 finding 1: twelve voids that time out ahead of two that would work; a round has time for about four. */
    @Test
    void reservationsAfterOnesThatKeepTimingOutAreSettledToo() {
        List<String> ids = new java.util.ArrayList<>();
        for (int i = 0; i < 12; i++) {
            ids.add(String.format("a-%02d", i));
            BANK.slow.add(ids.get(i) + ":auth:1");
        }
        ids.addAll(List.of("b-0", "b-1"));
        for (String id : ids) {
            jdbc.update("insert into reservations (id, confirmation_code, vehicle_id, customer_id, pickup_at, return_at, status, days, daily_rate_cents,"
                    + " subtotal_cents, tax_cents, total_cents, created_at, authorization_key, payment_pending) values (?, ?, '1', '7',"
                    + " '2040-01-01 00:00:00.000000', '2040-01-02 00:00:00.000000', 'CANCELLED', 1, 1, 1, 0, 1, '2040-01-01 00:00:00.000000', ?, 1)",
                    id, "SQ-" + id, id + ":auth:1");
        }
        for (int i = 0; i < 5; i++) {
            pending.settleAll(Duration.ofMillis(200));
        }
        List<String> waiting = jdbc.queryForList("select id from reservations where payment_pending", String.class);
        assertEquals(12, waiting.size(), "still waiting: " + waiting);
        assertTrue(!waiting.contains("b-0") && !waiting.contains("b-1"), "still waiting: " + waiting);
    }

    @Test
    void aCancelWhilePaymentIsDownIsSettledLater() {
        Reservation booked = book(null);
        BANK.down.add("Void");
        ExecutionResult r = execute(CANCEL, Map.of("c", booked.getConfirmationCode()));
        assertEquals(Map.of("cancelReservation", Map.of("status", "CANCELLED", "paymentPending", true)), r.getData());
        assertEquals(0, pending.settleAll(Pending.ROUND_TIME));
        BANK.down.clear();
        assertEquals(1, pending.settleAll(Pending.ROUND_TIME));
        assertEquals(0, pending.settleAll(Pending.ROUND_TIME));
        assertEquals("AUTHORIZE " + TOTAL + ", VOID " + TOTAL, BANK.ledger());
    }

    @ParameterizedTest
    @ValueSource(booleans = {true, false})
    void aReturnWhilePaymentIsDownTakesTheMoneyOnceLater(boolean written) {
        Reservation booked = book(null);
        (written ? BANK.lost : BANK.down).add("Capture");
        Reservation back = handOverAndReturn(booked, Duration.ofHours(3));
        assertEquals(ReservationStatus.COMPLETED, back.getStatus());
        assertTrue(back.isPaymentPending() && row().isPaymentPending());
        assertEquals(0, orphans.voidAuthorizations(Orphans.ROUND_TIME), "the capture is still to come");
        BANK.lost.clear();
        BANK.down.clear();
        pending.round();
        assertEquals(false, row().isPaymentPending());
        assertEquals("AUTHORIZE " + TOTAL + ", CAPTURE " + TOTAL + ", CHARGE 2500", BANK.ledger());
    }

    @Test
    void aNoShowGivesTheAuthorizationBack() {
        book(null);
        jdbc.update("update reservations set pickup_at = '2020-01-01 00:00:00.000000'");
        assertEquals(1, noShows.mark());
        assertEquals(ReservationStatus.NO_SHOW, row().getStatus());
        assertEquals(false, row().isPaymentPending());
        assertEquals("AUTHORIZE " + TOTAL + ", VOID " + TOTAL, BANK.ledger());
    }

    @Test
    void aLongPaymentHistoryIsShownWhole() {
        // Review of merged PR #14, finding 1 (card PR14-R8-1 = A): booking reads every page of ListEntries. 2python: test_booking_payments.py
        Reservation booked = book(null);
        assertNull(codeOf(CHANGE, Map.of("c", booked.getConfirmationCode()))); // AUTHORIZE, then VOID of the one before
        BANK.entriesPerPage = 2;
        ExecutionResult r = execute("{ reservations { payments { kind } } }", Map.of());
        assertTrue(r.getErrors().isEmpty(), r.getErrors().toString());
        Map<String, List<Map<String, List<Map<String, Object>>>>> data = r.getData();
        assertEquals(List.of("AUTHORIZED", "AUTHORIZED", "VOIDED"), data.get("reservations").get(0).get("payments").stream().map(p -> p.get("kind")).toList());
    }

    @Test
    void aReservationFromBeforeP7IsChargedAtTheReturnAndNothingElse() {
        Reservation booked = book(null);
        BANK.reset();
        jdbc.update("delete from reservation_line_items");
        jdbc.update("update reservations set authorization_key = null, payment_method = null, pickup_location_id = null, dropoff_location_id = null");
        assertEquals(List.of(new Pricing.Item("RENTAL", 10000), new Pricing.Item("TAX", 825)), row().getLineItems());
        assertNull(codeOf(CHANGE, Map.of("c", booked.getConfirmationCode())));
        assertEquals("", BANK.ledger());
        handOverAndReturn(row(), Duration.ZERO);
        assertEquals("CHARGE 16238", BANK.ledger());
    }

    // --- other dates ---

    @Test
    void otherDatesGetAnAuthorizationOfTheirOwnFirst() {
        Reservation booked = book(null);
        assertNull(codeOf(CHANGE, Map.of("c", booked.getConfirmationCode())));
        assertEquals("AUTHORIZE " + TOTAL + ", AUTHORIZE 16238, VOID " + TOTAL, BANK.ledger());
        assertEquals(List.of(row().getAuthorizationKey()), BANK.openKeys());
        assertEquals(List.of(new Pricing.Item("RENTAL", 15000), new Pricing.Item("TAX", 1238)), row().getLineItems());
        assertEquals(2, jdbc.queryForObject("select count(*) from reservation_line_items", Integer.class));
    }

    @ParameterizedTest
    @ValueSource(booleans = {true, false})
    void aChangeWithoutAnAnswerFromPaymentChangesNothing(boolean written) {
        Reservation booked = book(null);
        (written ? BANK.lost : BANK.down).add("Authorize");
        assertEquals("PAYMENT_TIMEOUT", codeOf(CHANGE, Map.of("c", booked.getConfirmationCode())));
        assertEquals(booked.getPickupAt(), row().getPickupAt());
        assertEquals(booked.getHold(), row().getHold());
        assertEquals(List.of(booked.getAuthorizationKey()), BANK.openKeys());
        assertEquals(1, FLEET.holds().size());
    }

    // --- the jobs ---

    @Test
    void openAuthorizationsNobodyReliesOnAreGivenBack() {
        Reservation booked = book(null);
        BANK.down.add("Void"); // the old authorization of a change stays
        assertNull(codeOf(CHANGE, Map.of("c", booked.getConfirmationCode())));
        BANK.rows.add(new FakePayments.Row("gone:auth:1", "gone", com.sequoiadrive.payment.v1.EntryKind.AUTHORIZE, 100, null)); // no row was written
        assertEquals(3, BANK.openKeys().size());
        BANK.down.clear();
        assertEquals(0, orphans.voidAuthorizations(Duration.ZERO), "a round has a time limit");
        assertEquals(2, orphans.voidAuthorizations(Orphans.ROUND_TIME));
        assertEquals(List.of(row().getAuthorizationKey()), BANK.openKeys());
    }

    @Test
    void theNextRoundGoesOnWhereTheLastOneStopped() { // PR #14 round 7: those in use at the start must not use up every round
        book(null); // the first page: in use
        BANK.rows.add(new FakePayments.Row("gone:auth:1", "gone", com.sequoiadrive.payment.v1.EntryKind.AUTHORIZE, 100, null));
        assertEquals(0, orphans.voidAuthorizations(Duration.ZERO));
        assertEquals(1, orphans.voidAuthorizations(Orphans.ROUND_TIME));
        assertEquals(List.of("", "1", "2"), BANK.pages, "the second round begins at the second page");
        assertEquals(0, orphans.voidAuthorizations(Duration.ZERO));
        assertEquals("", BANK.pages.get(3), "after the end: the start again");
        assertEquals(0, orphans.voidAuthorizations(Orphans.ROUND_TIME)); // to the end, so the next test starts at the beginning
    }

    @Test
    void aMoveThatGotLostIsMadeByTheJobAndItsHoldIsNoOrphan() {
        Reservation booked = book("2");
        assertEquals("2", booked.oneWayTo());
        assertEquals(List.of("2"), FLEET.oneWayTo);
        FLEET.fail.put("MoveVehicle", io.grpc.Status.UNAVAILABLE);
        Reservation back = handOverAndReturn(booked, Duration.ZERO);
        assertTrue(back.isMovePending() && !back.isPaymentPending());
        assertEquals(0, orphans.release(Orphans.ROUND_TIME));
        FLEET.fail.clear();
        assertEquals(1, pending.settleAll(Pending.ROUND_TIME));
        assertEquals(List.of(booked.getHold()), FLEET.moved);
        assertTrue(FLEET.released.contains(booked.getHold()), "card P10-L1: the hold goes with the move");
        assertEquals(0, orphans.release(Orphans.ROUND_TIME));
    }

    @Test
    void anEarlyOneWayPickUpWaitsForTheBookingsBeforeIt() {
        // Review PR #14 round 2, finding 1 (card PR14-R2-1 = A); 2python: test_one_way.py. "first" has vehicle 1 two days before "away",
        // which goes one way: picking "away" up while "first" still needs the vehicle is VEHICLE_UNAVAILABLE.
        String first = book(null).getConfirmationCode();
        synchronized (FLEET) {
            FLEET.holds.clear(); // fleet is not what is checked here
        }
        jdbc.update("update reservations set pickup_at = '2040-05-30 10:00:00.000000', return_at = '2040-05-31 10:00:00.000000'");
        assertNull(codeOf(CREATE, Map.of("d", "2")));
        String away = jdbc.queryForObject("select confirmation_code from reservations where confirmation_code <> ?", String.class, first);
        Instant early = Instant.parse("2040-05-30T12:00:00Z");
        org.junit.jupiter.api.Assertions.assertThrows(FleetClient.VehicleUnavailableException.class,
                () -> counter.pickUp(away, 1, 8, early, null)); // VEHICLE_UNAVAILABLE
        assertEquals(ReservationStatus.CONFIRMED, counter.find(away).orElseThrow().getStatus());
        assertEquals(ReservationStatus.ACTIVE, counter.pickUp(away, 1, 8, Instant.parse("2040-05-31T10:00:00Z"), null).getStatus(), "first is over");
    }

    @Test
    void anUnknownDropOffLocation() {
        assertEquals("LOCATION_NOT_FOUND", codeOf(CREATE, Map.of("d", "99")));
        assertEquals("LOCATION_NOT_FOUND", codeOf(CREATE, Map.of("d", "")));
        nothingIsLeft();
    }
}
