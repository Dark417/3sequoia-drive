package com.sequoiadrive.booking;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.anySet;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import com.netflix.graphql.dgs.DgsQueryExecutor;
import com.sequoiadrive.common.Tokens;
import com.sequoiadrive.user.v1.Customer;
import graphql.ExecutionResult;
import graphql.GraphQLError;
import io.grpc.Status;
import jakarta.persistence.EntityManager;
import java.time.Clock;
import java.time.Instant;
import java.time.ZoneId;
import java.time.ZoneOffset;
import java.util.Arrays;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Primary;
import org.springframework.http.HttpHeaders;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.context.bean.override.mockito.MockitoSpyBean;
import org.springframework.transaction.support.TransactionCallback;
import org.springframework.transaction.support.TransactionTemplate;

/**
 * The booking subgraph's resolvers through DGS, with the real FleetClient talking gRPC to FakeFleet on localhost.
 * Mirrors 2python/tests/unit/test_booking_schema.py (the P1 paths; customer scoping is P4-F3-T3).
 */
@SpringBootTest(properties = {BookingTestDb.URL, BookingTestDb.SECRET, "no-show.every-seconds=86400"})
class BookingFetchersTest {
    static final Instant NOW = Instant.parse("2030-01-01T00:00:00Z");
    static final String P = "2030-06-01T10:00:00Z";
    static final String R = "2030-06-04T10:00:00Z";
    static final String FIELDS = "id confirmationCode status pickupAt returnAt days dailyRateCents subtotalCents taxCents"
            + " totalCents createdAt vehicle { id } customer { id }";
    static final String QUOTE = "query($v: ID!, $p: DateTime!, $r: DateTime!) { quote(vehicleId: $v, pickupAt: $p,"
            + " returnAt: $r) { days dailyRateCents subtotalCents taxCents totalCents pickupAt returnAt vehicle { id } } }";
    static final String CREATE = "mutation($v: ID!, $p: DateTime!, $r: DateTime!) { createReservation(vehicleId: $v,"
            + " pickupAt: $p, returnAt: $r) { " + FIELDS + " } }";
    static final String CANCEL = "mutation($c: String!) { cancelReservation(confirmationCode: $c) { " + FIELDS + " } }";
    static final String ONE = "query($c: String!) { reservation(confirmationCode: $c) { " + FIELDS + " } }";
    static final String LIST = "{ reservations { confirmationCode status createdAt } }";
    static final String ENTITIES = "query($r: [_Any!]!) { _entities(representations: $r) { ... on Reservation { id status } } }";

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

    static final class MutableClock extends Clock {
        volatile Instant now = NOW;

        @Override
        public ZoneId getZone() {
            return ZoneOffset.UTC;
        }

        @Override
        public Clock withZone(ZoneId zone) {
            return this;
        }

        @Override
        public Instant instant() {
            return now;
        }
    }

    @TestConfiguration
    static class FixedClock {
        @Bean
        @Primary
        MutableClock testClock() {
            return new MutableClock();
        }
    }

    @Autowired DgsQueryExecutor graphql;
    @Autowired MutableClock clock;
    @Autowired JdbcTemplate jdbc;
    @Autowired NoShows noShows;
    @Autowired EntityManager em;
    @Autowired TransactionTemplate transaction;
    @MockitoSpyBean Reservations reservations;
    @MockitoSpyBean Reviews reviews;
    @MockitoBean UserClient users; // every id is a customer without a licence, unless a test says otherwise

    @BeforeEach
    void clean() {
        FLEET.reset();
        BANK.reset();
        jdbc.update("delete from reviews");
        jdbc.update("delete from reservation_line_items");
        jdbc.update("delete from reservations");
        clock.now = NOW;
        licence("");
    }

    void licence(String expiresOn) {
        when(users.getCustomer(anyString(), any())).thenAnswer(call -> Optional.of(
                Customer.newBuilder().setId(call.getArgument(0)).setLicenseExpiresOn(expiresOn).build()));
    }

    static Map<String, Object> vars(String... kv) {
        Map<String, Object> m = new HashMap<>();
        for (int i = 0; i < kv.length; i += 2) {
            m.put(kv[i], kv[i + 1]);
        }
        return m;
    }

    static final String CUSTOMER = "7";
    static final Tokens TOKENS = new Tokens("test-secret-for-booking-service-0123456789");

    /** As the signed-in customer 7. */
    ExecutionResult execute(String query, Map<String, Object> variables) {
        return executeAs(CUSTOMER, query, variables);
    }

    /** As `customer` (a token issued now), or with no Authorization header when it is null. */
    ExecutionResult executeAs(String customer, String query, Map<String, Object> variables) {
        HttpHeaders headers = new HttpHeaders();
        if (customer != null) {
            headers.add("Authorization", "Bearer " + TOKENS.issue(customer, clock.instant()));
        }
        return graphql.execute(query, variables, null, headers);
    }

    @SuppressWarnings("unchecked")
    Map<String, Object> run(String query, Map<String, Object> variables) {
        ExecutionResult result = execute(query, variables);
        assertTrue(result.getErrors().isEmpty(), result.getErrors().toString());
        return (Map<String, Object>) result.getData();
    }

    @SuppressWarnings("unchecked")
    Map<String, Object> create(String vehicle, String pickup, String ret) {
        return (Map<String, Object>) run(CREATE, vars("v", vehicle, "p", pickup, "r", ret)).get("createReservation");
    }

    /** The first error; fails when the request succeeded. */
    GraphQLError errorOf(String query, Map<String, Object> variables) {
        ExecutionResult result = execute(query, variables);
        assertFalse(result.getErrors().isEmpty(), String.valueOf((Object) result.getData()));
        return result.getErrors().get(0);
    }

    String codeOf(String query, Map<String, Object> variables) {
        Map<String, Object> ext = errorOf(query, variables).getExtensions();
        return ext == null ? null : (String) ext.get("code");
    }

    int rows() {
        return jdbc.queryForObject("select count(*) from reservations", Integer.class);
    }

    @Test
    @SuppressWarnings("unchecked")
    void quote() {
        Map<String, Object> q = (Map<String, Object>) run(QUOTE, vars("v", "1", "p", "2030-06-01T05:00:00.9-05:00", "r", R))
                .get("quote");
        assertEquals(Map.of("days", 3, "dailyRateCents", 5000, "subtotalCents", 15000, "taxCents", 1238,
                "totalCents", 16238, "pickupAt", P, "returnAt", R, "vehicle", Map.of("id", "1")), q);
        assertTrue(FLEET.holds().isEmpty()); // reads only
    }

    @Test
    void createHoldsTheVehicleThenOverlapIsUnavailable() {
        Map<String, Object> r = create("1", P, R);
        assertEquals("CONFIRMED", r.get("status"));
        assertEquals(Map.of("id", "1"), r.get("vehicle"));
        assertEquals(Map.of("id", CUSTOMER), r.get("customer"));
        assertTrue(((String) r.get("confirmationCode")).matches("SQ-[A-Z2-9]{6}"), (String) r.get("confirmationCode"));
        assertEquals("2030-01-01T00:00:00Z", r.get("createdAt"));
        assertEquals(16238, r.get("totalCents"));
        // The hold exists in fleet under the reservation's id and the same window.
        assertEquals(List.of(new FakeFleet.Hold("1", Instant.parse(P), Instant.parse(R), (String) r.get("id"))),
                FLEET.holds());
        assertEquals(r, run(ONE, vars("c", (String) r.get("confirmationCode"))).get("reservation"));

        assertEquals("VEHICLE_UNAVAILABLE", codeOf(CREATE, vars("v", "1", "p", "2030-06-02T10:00:00Z", "r", "2030-06-05T10:00:00Z")));
        assertEquals(1, rows()); // the loser wrote nothing
        assertEquals(1, FLEET.holds().size());
        assertEquals("CONFIRMED", create("1", R, "2030-06-05T10:00:00Z").get("status")); // back-to-back is fine
    }

    @Test
    void wholeSecondsAreHeldAndStored() {
        Map<String, Object> r = create("2", "2030-06-01T10:00:00.999Z", "2030-06-04T10:00:00.5Z");
        assertEquals(P, r.get("pickupAt"));
        assertEquals(Instant.parse(P), FLEET.holds().get(0).start());
        assertEquals(Instant.parse(R), FLEET.holds().get(0).end());
    }

    @Test
    @SuppressWarnings("unchecked")
    void reservationsNewestFirst() {
        for (int i = 0; i < 3; i++) {
            clock.now = NOW.plusSeconds(60L * i);
            create(String.valueOf(i + 1), P, R);
        }
        List<Map<String, Object>> list = (List<Map<String, Object>>) run(LIST, Map.of()).get("reservations");
        assertEquals(List.of("2030-01-01T00:02:00Z", "2030-01-01T00:01:00Z", "2030-01-01T00:00:00Z"),
                list.stream().map(x -> x.get("createdAt")).toList());
    }

    @Test
    void cancelCommitsThenReleasesTheHold() {
        Map<String, Object> r = create("1", P, R);
        String code = (String) r.get("confirmationCode");
        @SuppressWarnings("unchecked")
        Map<String, Object> c = (Map<String, Object>) run(CANCEL, vars("c", code)).get("cancelReservation");
        Map<String, Object> expected = new HashMap<>(r);
        expected.put("status", "CANCELLED");
        assertEquals(expected, c);
        assertEquals(List.of(r.get("id")), FLEET.released());
        assertTrue(FLEET.holds().isEmpty());
        assertEquals("CANNOT_CANCEL", codeOf(CANCEL, vars("c", code)));
        assertEquals("CONFIRMED", create("1", P, R).get("status")); // the vehicle is free again
    }

    @Test
    void cannotCancelAtPickup() {
        String code = (String) create("1", P, R).get("confirmationCode");
        clock.now = Instant.parse(P);
        assertEquals("CANNOT_CANCEL", codeOf(CANCEL, vars("c", code)));
        assertTrue(FLEET.released().isEmpty());
    }

    @Test
    void unknownConfirmationCode() {
        assertNull(run("{ reservation(confirmationCode: \"SQ-NOPE00\") { id } }", Map.of()).get("reservation"));
        assertEquals("RESERVATION_NOT_FOUND", codeOf(CANCEL, vars("c", "SQ-NOPE00")));
        assertEquals("RESERVATION_NOT_FOUND", codeOf(CANCEL, vars("c", "SQ-\uD800")), "a lone surrogate is an unknown code, as in 2python");
        assertTrue(FLEET.released().isEmpty());
    }

    @Test
    void cancelSucceedsWhenTheReleaseFails() {
        Map<String, Object> r = create("1", P, R);
        FLEET.fail.put("ReleaseHold", Status.UNAVAILABLE);
        @SuppressWarnings("unchecked")
        Map<String, Object> c = (Map<String, Object>) run(CANCEL, vars("c", (String) r.get("confirmationCode")))
                .get("cancelReservation");
        assertEquals("CANCELLED", c.get("status"));
        assertEquals(1, FLEET.holds().size()); // the orphan hold (known issue, Design Doc 4.4)
    }

    @ParameterizedTest
    @CsvSource({
        "quote, 1, 2030-06-01T10:00:00Z, 2030-06-01T10:00:00Z, INVALID_DATES",
        "quote, 1, 2030-06-04T10:00:00Z, 2030-06-01T10:00:00Z, INVALID_DATES",
        "quote, 1, 2029-12-31T23:59:59Z, 2030-06-04T10:00:00Z, PICKUP_IN_PAST",
        "quote, 1, 2030-06-01T10:00:00Z, 2030-07-01T10:00:01Z, RENTAL_TOO_LONG",
        "quote, 999999, 2029-12-31T00:00:00Z, 2030-06-04T10:00:00Z, PICKUP_IN_PAST",
        "quote, 999999, 2030-06-01T10:00:00Z, 2030-06-04T10:00:00Z, VEHICLE_NOT_FOUND",
        "quote, abc, 2030-06-01T10:00:00Z, 2030-06-04T10:00:00Z, VEHICLE_NOT_FOUND",
        "quote, '', 2030-06-01T10:00:00Z, 2030-06-04T10:00:00Z, VEHICLE_NOT_FOUND",
        "quote, 1, 2030-06-01T10:00:00, 2030-06-04T10:00:00Z, INVALID_DATES",
        "quote, 1, garbage, 2030-06-04T10:00:00Z, INVALID_DATES",
        "create, 1, 2030-06-01T10:00:00Z, 2030-06-01T10:00:00Z, INVALID_DATES",
        "create, 1, 2030-06-04T10:00:00Z, 2030-06-01T10:00:00Z, INVALID_DATES",
        "create, 1, 2029-12-31T23:59:59Z, 2030-06-04T10:00:00Z, PICKUP_IN_PAST",
        "create, 1, 2030-06-01T10:00:00Z, 2030-07-01T10:00:01Z, RENTAL_TOO_LONG",
        "create, 999999, 2029-12-31T00:00:00Z, 2030-06-04T10:00:00Z, PICKUP_IN_PAST",
        "create, 999999, 2030-06-01T10:00:00Z, 2030-06-04T10:00:00Z, VEHICLE_NOT_FOUND",
        "create, abc, 2030-06-01T10:00:00Z, 2030-06-04T10:00:00Z, VEHICLE_NOT_FOUND",
        "create, '', 2030-06-01T10:00:00Z, 2030-06-04T10:00:00Z, VEHICLE_NOT_FOUND",
        "create, 1, 2030-06-01T10:00:00, 2030-06-04T10:00:00Z, INVALID_DATES",
        "create, 1, 2030-06-01T10:00:00+18:01, 2030-06-04T10:00:00Z, INVALID_DATES",
    })
    void errorCodes(String operation, String vehicle, String pickup, String ret, String code) {
        assertEquals(code, codeOf(operation.equals("quote") ? QUOTE : CREATE, vars("v", vehicle, "p", pickup, "r", ret)));
        assertEquals(0, rows());
        assertTrue(FLEET.holds().isEmpty());
        assertTrue(FLEET.released().isEmpty());
    }

    @Test
    void localChecksComeBeforeAnyCallToFleet() {
        assertEquals("INVALID_DATES", codeOf(CREATE, vars("v", "1", "p", R, "r", P)));
        assertEquals("PICKUP_IN_PAST", codeOf(QUOTE, vars("v", "1", "p", "2029-01-01T00:00:00Z", "r", R)));
        assertEquals(0, FLEET.calls);
    }

    @ParameterizedTest
    @CsvSource({"GetVehicle, UNAVAILABLE, is not reachable", "GetVehicle, DEADLINE_EXCEEDED, is not reachable",
        "GetVehicle, INTERNAL, gave an unexpected answer", "CreateHold, UNAVAILABLE, is not reachable",
        "CreateHold, INTERNAL, gave an unexpected answer"})
    void fleetFailureIsNotABusinessErrorAndLeavesNoReservation(String method, Status.Code status, String text) {
        FLEET.fail.put(method, Status.fromCode(status));
        GraphQLError e = errorOf(CREATE, vars("v", "1", "p", P, "r", R));
        Map<String, Object> ext = e.getExtensions();
        assertTrue(ext == null || !ext.containsKey("code"), String.valueOf(ext));
        assertTrue(e.getMessage().startsWith("fleet-service " + text + ": " + method + " failed: " + status.name()),
                e.getMessage()); // 2python's message as is: no exception class in front (P4 eval finding 4)
        assertTrue(ext == null || ext.isEmpty(), String.valueOf(ext)); // no errorType either
        assertEquals(0, rows());
        assertTrue(FLEET.holds().isEmpty());
        if (method.equals("GetVehicle")) {
            Map<String, Object> q = errorOf(QUOTE, vars("v", "1", "p", P, "r", R)).getExtensions();
            assertTrue(q == null || !q.containsKey("code"), String.valueOf(q));
        }
    }

    @Test
    void insertFailureReleasesTheHold() {
        doThrow(new IllegalStateException("disk full")).when(reservations)
                .insert(any(), any(), any());
        GraphQLError e = errorOf(CREATE, vars("v", "2", "p", P, "r", R));
        assertTrue(e.getExtensions() == null || !e.getExtensions().containsKey("code"), String.valueOf(e.getExtensions()));
        assertEquals(1, FLEET.released().size());
        assertTrue(FLEET.holds().isEmpty()); // hold taken, then given back
        assertEquals(0, rows());
    }

    @Test
    void insertFailureStillFailsWhenTheReleaseFailsToo() {
        doThrow(new IllegalStateException("disk full")).when(reservations)
                .insert(any(), any(), any());
        FLEET.fail.put("ReleaseHold", Status.UNAVAILABLE);
        GraphQLError e = errorOf(CREATE, vars("v", "2", "p", P, "r", R));
        assertTrue(e.getMessage().contains("disk full"), e.getMessage()); // the insert's error, not the release's
        assertEquals(0, rows());
    }

    @Test
    void entitiesFindReservationsByIdAndNullForUnknown() {
        String id = (String) create("1", P, R).get("id");
        Map<String, Object> rep = Map.of("__typename", "Reservation", "id", id);
        Map<String, Object> unknown = Map.of("__typename", "Reservation", "id", "no-such-id");
        Map<String, Object> data = run(ENTITIES, Map.of("r", List.of(rep, unknown)));
        List<Object> expected = new java.util.ArrayList<>();
        expected.add(Map.of("id", id, "status", "CONFIRMED"));
        expected.add(null);
        assertEquals(expected, data.get("_entities"));
    }

    // --- P4-F3-T3: the signed-in customer -------------------------------------------------------------------------

    @Test
    void nobodySignedInIsUnauthenticatedBeforeAnyOtherCheck() {
        assertEquals("UNAUTHENTICATED", code(executeAs(null, LIST, Map.of())));
        assertEquals("UNAUTHENTICATED", code(executeAs(null, ONE, vars("c", "SQ-AAAAAA"))));
        assertEquals("UNAUTHENTICATED", code(executeAs(null, CANCEL, vars("c", "SQ-AAAAAA"))));
        // a vehicle that does not exist and times in the past: still UNAUTHENTICATED, and fleet is never asked
        assertEquals("UNAUTHENTICATED", code(executeAs(null, CREATE, vars("v", "999", "p", "2020-01-01T00:00:00Z", "r", "2020-01-02T00:00:00Z"))));
        HttpHeaders forged = new HttpHeaders();
        forged.add("Authorization", "Bearer " + new Tokens("another-secret-another-secret-0123456789").issue(CUSTOMER, clock.instant()));
        assertEquals("UNAUTHENTICATED", code(graphql.execute(LIST, Map.of(), null, forged)));
        assertEquals(0, FLEET.calls);
    }

    @Test
    @SuppressWarnings("unchecked")
    void anotherCustomersReservationLooksLikeNone() {
        String code = (String) create("1", P, R).get("confirmationCode");
        String id = (String) jdbc.queryForObject("select id from reservations", String.class);
        assertNull(((Map<String, Object>) executeAs("8", ONE, vars("c", code)).getData()).get("reservation"));
        assertEquals(List.of(), ((Map<String, Object>) executeAs("8", LIST, Map.of()).getData()).get("reservations"));
        assertEquals("RESERVATION_NOT_FOUND", code(executeAs("8", CANCEL, vars("c", code))));
        Map<String, Object> rep = Map.of("r", List.of(Map.of("__typename", "Reservation", "id", id)));
        assertEquals(Arrays.asList((Object) null), ((Map<String, Object>) executeAs("8", ENTITIES, rep).getData()).get("_entities"));
        assertEquals(Arrays.asList((Object) null), ((Map<String, Object>) executeAs(null, ENTITIES, rep).getData()).get("_entities"));
        assertEquals("CONFIRMED", ((Map<String, Object>) run(ONE, vars("c", code)).get("reservation")).get("status"));
    }

    static String code(ExecutionResult r) {
        assertFalse(r.getErrors().isEmpty(), String.valueOf((Object) r.getData()));
        return String.valueOf(r.getErrors().get(0).getExtensions().get("code"));
    }

    // --- P5-F2-T4: the licence check (2python: test_booking_schema.py) ---

    @Test
    void onlyALicenceDateBeforeThePickupDayBlocks() {
        licence("2030-05-31");
        assertEquals("LICENSE_EXPIRED", codeOf(CREATE, vars("v", "1", "p", P, "r", R)));
        assertEquals("LICENSE_EXPIRED", codeOf(CREATE, vars("v", "999999", "p", P, "r", R)));
        assertEquals("INVALID_DATES", codeOf(CREATE, vars("v", "1", "p", R, "r", P)));
        licence("2030-06-01");
        assertEquals("LICENSE_EXPIRED", codeOf(CREATE, vars("v", "1", "p", "2030-06-01T20:00:00-06:00", "r", R)), "the UTC day");
        assertEquals(0, FLEET.calls, "fleet is not even asked");
        assertEquals("CONFIRMED", create("1", P, R).get("status"));
        licence("");
        assertEquals("CONFIRMED", create("2", P, R).get("status"));
    }

    @ParameterizedTest
    @CsvSource({"true, user-service is not reachable: x", "false, user-service gave an unexpected answer: x"})
    void withoutUserServiceNothingIsBooked(boolean unreachable, String message) {
        when(users.getCustomer(anyString(), any())).thenThrow(new UserClient.UserServiceException("x", unreachable, null));
        GraphQLError e = errorOf(CREATE, vars("v", "1", "p", P, "r", R));
        assertEquals(message, e.getMessage());
        assertNull(e.getExtensions());
        assertEquals(0, FLEET.calls);
    }

    @Test
    void aTokenThatOutlivedItsAccountCannotBook() {
        when(users.getCustomer(anyString(), any())).thenReturn(Optional.empty());
        assertEquals("UNAUTHENTICATED", codeOf(CREATE, vars("v", "1", "p", P, "r", R)));
    }

    // --- review PR #12 (2026-12-15), finding 1: the gateway gives up after 10 s ---

    static final String CHANGE_DATES = "mutation($c: String!) { changeReservationDates(confirmationCode: $c, pickupAt: \"2030-06-11T10:00:00Z\","
            + " returnAt: \"2030-06-12T10:00:00Z\") { id } }";

    /** Review PR #13, finding 2: the first read may wait for a connection, and the time runs. */
    @Test
    void theFirstReadOfAChangeCountsForItsDeadline() throws Exception {
        String code = (String) create("1", P, R).get("confirmationCode");
        org.mockito.Mockito.doAnswer(call -> {
            Thread.sleep(400);
            return call.callRealMethod();
        }).when(reservations).find(anyString(), anyString());
        long[] left = {Long.MAX_VALUE};
        when(users.getCustomer(anyString(), any())).thenAnswer(call -> {
            left[0] = call.<io.grpc.Deadline>getArgument(1).timeRemaining(java.util.concurrent.TimeUnit.MILLISECONDS);
            return Optional.of(Customer.newBuilder().setId("7").build());
        });
        run(CHANGE_DATES, vars("c", code));
        assertTrue(left[0] <= BookingFetchers.CREATE_CALLS.toMillis() - 350, "left: " + left[0]);
    }

    /** Review PR #13, finding 5. */
    @Test
    void thePickUpTimeIsCheckedAgainWhenTheChangeIsWritten() {
        String code = (String) create("1", P, R).get("confirmationCode");
        when(users.getCustomer(anyString(), any())).thenAnswer(call -> {
            clock.now = Instant.parse(P); // it comes while the licence is checked
            return Optional.of(Customer.newBuilder().setId("7").build());
        });
        assertEquals("CANNOT_CHANGE", codeOf(CHANGE_DATES, vars("c", code)));
        assertEquals("2030-06-01 10:00:00.000000", jdbc.queryForObject("select pickup_at from reservations", String.class));
        assertEquals(1, FLEET.holds().size(), "the new hold is released");
    }

    @Test
    void theCallsOfOneBookingShareOneDeadline() {
        assertTrue(BookingFetchers.CREATE_CALLS.plusSeconds(5).toSeconds() < 10, "SQLite waits up to 5 s for the lock after the calls");
        when(users.getCustomer(anyString(), any())).thenAnswer(call -> {
            long left = call.<io.grpc.Deadline>getArgument(1).timeRemaining(java.util.concurrent.TimeUnit.MILLISECONDS);
            assertTrue(left <= BookingFetchers.CREATE_CALLS.toMillis(), "left: " + left);
            Thread.sleep(left - 500);
            return Optional.of(Customer.newBuilder().setId("7").build());
        });
        FLEET.delayMillis = 1500; // fine by itself, too long for what is left
        long began = System.nanoTime();
        assertEquals("fleet-service is not reachable: GetVehicle failed: DEADLINE_EXCEEDED", errorOf(CREATE, vars("v", "1", "p", P, "r", R)).getMessage());
        long ms = (System.nanoTime() - began) / 1_000_000;
        assertTrue(ms < BookingFetchers.CREATE_CALLS.toMillis() + 900, "took " + ms + " ms");
        assertEquals(0, rows());
    }

    @Test
    void nothingIsCommittedAfterTheDeadline() { // review round 4, finding 1
        org.mockito.Mockito.doAnswer(call -> {
            Object[] a = call.getArguments();
            long left = ((io.grpc.Deadline) a[1]).timeRemaining(java.util.concurrent.TimeUnit.MILLISECONDS);
            assertTrue(left > 0 && left <= BookingFetchers.CREATE.toMillis(), "left: " + left);
            return new Reservations(em, transaction).insert((Reservation) a[0], io.grpc.Deadline.after(-1, java.util.concurrent.TimeUnit.SECONDS), row -> { }); // as if the waits had used it up
        }).when(reservations).insert(any(), any(), any());
        assertEquals("the database was busy for too long; nothing is booked", errorOf(CREATE, vars("v", "1", "p", P, "r", R)).getMessage());
        assertEquals(0, rows());
        assertEquals(1, FLEET.released().size());
    }

    @Test
    void aHoldWithoutAnAnswerIsReleased() {
        FLEET.fail.put("CreateHold", Status.DEADLINE_EXCEEDED);
        errorOf(CREATE, vars("v", "1", "p", P, "r", R));
        assertEquals(1, FLEET.released().size());
        FLEET.fail.put("CreateHold", Status.INTERNAL);
        errorOf(CREATE, vars("v", "1", "p", P, "r", R));
        assertEquals(1, FLEET.released().size(), "an answer: there is no hold");
    }

    /** P6, card D4: fleet names the reservation to an Admin whose maintenance is refused. */
    @Test
    void aCodeDrawnAgainReachesTheHold() {
        String first = (String) create("1", P, R).get("confirmationCode");
        java.util.Iterator<String> codes = List.of(first, first, "SQ-THIRD2").iterator();
        Reservations drawing = new Reservations(em, transaction, codes::next);
        when(reservations.newCode()).thenAnswer(call -> drawing.newCode());
        org.mockito.Mockito.doAnswer(call -> drawing.insert(call.getArgument(0), call.getArgument(1), call.getArgument(2)))
                .when(reservations).insert(any(), any(), any());
        FLEET.codes.clear();
        Map<String, Object> r = create("2", P, R);
        assertEquals("SQ-THIRD2", r.get("confirmationCode"));
        assertEquals(List.of(r.get("id") + " " + first, r.get("id") + " " + first, r.get("id") + " SQ-THIRD2"), FLEET.codes);
        assertEquals(1, FLEET.holds().stream().filter(h -> h.reservationId().equals(r.get("id"))).count());
    }

    // --- P6-F7: by class ---

    static final String CREATE_CLASS = "mutation($l: ID!, $p: DateTime!, $r: DateTime!) { createClassReservation(locationId: $l, vehicleClass: SUV,"
            + " pickupAt: $p, returnAt: $r) { id confirmationCode bookedClass totalCents vehicle { id } } }";

    @Test
    void aClassHoldWithoutAnAnswerIsReleased() {
        FLEET.loseAnswer.put("CreateClassHold", Status.DEADLINE_EXCEEDED);
        assertEquals("fleet-service is not reachable: CreateClassHold failed: DEADLINE_EXCEEDED",
                errorOf(CREATE_CLASS, vars("l", "1", "p", P, "r", R)).getMessage());
        assertEquals(List.of(), FLEET.holds());
        FLEET.loseAnswer.clear();
        for (String vehicle : List.of("1", "2", "3")) {
            Map<String, Object> r = data(execute(CREATE_CLASS, vars("l", "1", "p", P, "r", R)), "createClassReservation");
            assertEquals(Map.of("id", vehicle), r.get("vehicle"));
            assertEquals("SUV", r.get("bookedClass"));
            assertEquals(16238, r.get("totalCents"));
            assertTrue(FLEET.codes.contains(r.get("id") + " " + r.get("confirmationCode")), "the code goes with the hold");
        }
        assertEquals("CLASS_UNAVAILABLE", codeOf(CREATE_CLASS, vars("l", "1", "p", P, "r", R)));
        assertEquals("CLASS_UNAVAILABLE", codeOf(CREATE_CLASS, vars("l", "abc", "p", P, "r", R)), "a malformed location is an unknown one");
        assertEquals(3, rows());
    }

    @Test
    void staffSwapOnlyWhatWasBookedByClass() {
        String swap = "mutation($c: String!, $v: ID) { pickUp(confirmationCode: $c, odometer: 5, fuel: 8, vehicleId: $v) { status vehicle { id } } }";
        String own = (String) create("3", P, R).get("confirmationCode");
        assertEquals("INVALID_SWAP", counterCode(staff(swap, vars("c", own, "v", "2"))));
        String c = (String) BookingFetchersTest.<Map<String, Object>>data(execute(CREATE_CLASS, vars("l", "1", "p", P, "r", R)),
                "createClassReservation").get("confirmationCode");
        for (String unknown : List.of("999", "abc", "")) {
            assertEquals("INVALID_SWAP", counterCode(staff(swap, vars("c", c, "v", unknown))));
        }
        FLEET.fail.put("CreateHold", Status.FAILED_PRECONDITION); // retired, or another class or location
        assertEquals("INVALID_SWAP", counterCode(staff(swap, vars("c", c, "v", "2"))));
        FLEET.fail.put("CreateHold", Status.UNAVAILABLE);
        assertNull(counterCode(staff(swap, vars("c", c, "v", "2"))));
        FLEET.fail.clear();
        assertEquals("VEHICLE_UNAVAILABLE", counterCode(staff(swap, vars("c", c, "v", "3"))));
        assertEquals("CONFIRMED", statusOf(c));
        assertEquals(Map.of("status", "ACTIVE", "vehicle", Map.of("id", "2")), data(staff(swap, vars("c", c, "v", "2")), "pickUp"));
        assertEquals(List.of("2", "3"), FLEET.holds().stream().map(FakeFleet.Hold::vehicleId).sorted().toList(), "vehicle 1 is free again");
        assertEquals("INVALID_TRANSITION", counterCode(staff(swap, vars("c", c, "v", "1"))));
        assertEquals("ACTIVE", BookingFetchersTest.<Map<String, Object>>data(staff(swap, vars("c", own, "v", "3")), "pickUp").get("status"), "no swap");
    }

    // --- P5-F4-T2: the counter (2python: test_booking_counter.py) ---

    static final String COUNTER_FIELDS = "confirmationCode status pickedUpAt returnedAt odometerOut odometerIn fuelOut fuelIn lateFeeCents finalTotalCents";
    static final String PICK_UP = "mutation($c: String!, $o: Int!, $f: Int!) { pickUp(confirmationCode: $c, odometer: $o, fuel: $f) { " + COUNTER_FIELDS + " } }";
    static final String RETURN = PICK_UP.replace("pickUp(", "returnVehicle(");
    static final String FIND = "query($c: String, $e: String) { staffReservations(confirmationCode: $c, email: $e) { confirmationCode customer { id } } }";

    ExecutionResult staff(String query, Map<String, Object> variables) {
        HttpHeaders headers = new HttpHeaders();
        headers.add("Authorization", "Bearer " + TOKENS.issue("99", "STAFF", clock.instant()));
        return graphql.execute(query, variables, null, headers);
    }

    static Map<String, Object> reading(String code, int odometer, int fuel) {
        return Map.of("c", code, "o", odometer, "f", fuel);
    }

    static String counterCode(ExecutionResult r) {
        assertFalse(r.getErrors().isEmpty(), String.valueOf((Object) r.getData()));
        Map<String, Object> ext = r.getErrors().get(0).getExtensions();
        return ext == null ? null : (String) ext.get("code");
    }

    @SuppressWarnings("unchecked")
    static <T> T data(ExecutionResult r, String field) {
        assertTrue(r.getErrors().isEmpty(), r.getErrors().toString());
        return (T) ((Map<String, Object>) r.getData()).get(field);
    }

    @Test
    void pickUpThenReturnLate() {
        String c = (String) create("1", P, R).get("confirmationCode"); // 3 days at 5000: 16238 with tax
        clock.now = Instant.parse("2030-06-01T10:05:00.900Z");
        Map<String, Object> out = data(staff(PICK_UP, reading(c, 100, 8)), "pickUp");
        Map<String, Object> expected = new HashMap<>(Map.of("confirmationCode", c, "status", "ACTIVE", "pickedUpAt", "2030-06-01T10:05:00Z",
                "odometerOut", 100, "fuelOut", 8));
        for (String later : new String[] {"returnedAt", "odometerIn", "fuelIn", "lateFeeCents", "finalTotalCents"}) {
            expected.put(later, null);
        }
        assertEquals(expected, out);
        clock.now = Instant.parse("2030-06-04T10:30:00Z");
        Map<String, Object> back = data(staff(RETURN, reading(c, 250, 3)), "returnVehicle");
        expected.putAll(Map.of("status", "COMPLETED", "returnedAt", "2030-06-04T10:30:00Z", "odometerIn", 250, "fuelIn", 3,
                "lateFeeCents", 834, "finalTotalCents", 16238 + 834));
        assertEquals(expected, back);
        assertEquals(back, data(execute("query($c: String!) { reservation(confirmationCode: $c) { " + COUNTER_FIELDS + " } }", Map.of("c", c)), "reservation"));
    }

    @Test
    void aReturnedVehicleCanBeBookedAgainAtOnce() {
        // Card P10-L1 = A: the hold ends at the return, not at the old returnAt (three days later here). 2python: test_booking_counter.py
        String c = (String) create("1", P, R).get("confirmationCode");
        data(staff(PICK_UP, reading(c, 1, 1)), "pickUp");
        assertEquals("VEHICLE_UNAVAILABLE", codeOf(CREATE, vars("v", "1", "p", "2030-06-02T10:00:00Z", "r", R)));
        clock.now = Instant.parse("2030-06-01T12:00:00Z");
        data(staff(RETURN, reading(c, 1, 1)), "returnVehicle");
        assertFalse(c.equals(create("1", "2030-06-02T10:00:00Z", R).get("confirmationCode")));
    }

    @Test
    void theFeeIsCountedInTheWholeSecondsThatAreShown() {
        String c = (String) create("1", P, R).get("confirmationCode");
        data(staff(PICK_UP, reading(c, 1, 1)), "pickUp");
        clock.now = Instant.parse("2030-06-04T10:29:00.999Z");
        Map<String, Object> back = data(staff(RETURN, reading(c, 1, 1)), "returnVehicle");
        assertEquals(0, back.get("lateFeeCents"));
    }

    @Test
    void orderOfTheCounterChecks() {
        String c = (String) create("1", P, R).get("confirmationCode");
        for (String q : new String[] {PICK_UP, RETURN}) {
            assertEquals("UNAUTHENTICATED", counterCode(executeAs(null, q, reading(c, -1, 1))));
            assertEquals("FORBIDDEN", counterCode(execute(q, reading(c, -1, 1))));
            assertEquals("INVALID_READING", counterCode(staff(q, reading("SQ-NOPE00", -1, 1))));
            assertEquals("INVALID_READING", counterCode(staff(q, reading("SQ-NOPE00", 1, 9))));
            assertEquals("RESERVATION_NOT_FOUND", counterCode(staff(q, reading("SQ-NOPE00", 1, 1))));
            assertEquals("RESERVATION_NOT_FOUND", counterCode(staff(q, reading("SQ-\uD800", 1, 1))), "a lone surrogate");
        }
        assertEquals("INVALID_TRANSITION", counterCode(staff(RETURN, reading(c, 1, 1))));
        data(staff(PICK_UP, reading(c, 100, 8)), "pickUp");
        assertEquals("INVALID_TRANSITION", counterCode(staff(PICK_UP, reading(c, 100, 8))));
        assertEquals("INVALID_READING", counterCode(staff(RETURN, reading(c, 99, 8))));
        data(staff(RETURN, reading(c, 100, 8)), "returnVehicle");
        assertEquals("INVALID_TRANSITION", counterCode(staff(RETURN, reading(c, 99, 8))), "before the comparison with pick-up");
    }

    @Test
    void ofManyReturnsAtOnceOneWins() {
        String c = (String) create("1", P, R).get("confirmationCode");
        data(staff(PICK_UP, reading(c, 1, 1)), "pickUp");
        List<String> answers = java.util.stream.IntStream.range(0, 8).parallel().mapToObj(i -> {
            ExecutionResult r = staff(RETURN, reading(c, 10 + i, 1));
            return r.getErrors().isEmpty() ? "won" : counterCode(r);
        }).sorted().toList();
        assertEquals(List.of("INVALID_TRANSITION", "INVALID_TRANSITION", "INVALID_TRANSITION", "INVALID_TRANSITION", "INVALID_TRANSITION",
                "INVALID_TRANSITION", "INVALID_TRANSITION", "won"), answers);
    }

    /** Review PR #12: the answer is the row this change wrote, also when somebody changes it again right after the commit. */
    @Test
    void pickUpAnswersWhatItWroteEvenWhenAReturnFollowsAtOnce() {
        String c = (String) create("1", P, R).get("confirmationCode");
        Instant now = Instant.parse(P);
        Counter other = new Counter(em, transaction, null);
        Counter slow = new Counter(em, new TransactionTemplate(transaction.getTransactionManager()) {
            @Override
            public <T> T execute(TransactionCallback<T> action) {
                T result = super.execute(action);
                other.returnVehicle(c, 20, 1, now.plusSeconds(60));
                return result;
            }
        }, null);
        Reservation out = slow.pickUp(c, 10, 8, now, null);
        assertEquals("COMPLETED", statusOf(c), "the return came in between");
        assertEquals(ReservationStatus.ACTIVE, out.getStatus());
        assertEquals(10, out.getOdometerOut());
        assertNull(out.getReturnedAt());
        assertNull(out.getFinalTotalCents());
    }

    @Test
    void staffFindByCodeOrEmail() {
        String mine = (String) create("1", P, R).get("confirmationCode");
        Map<String, Object> row = Map.of("confirmationCode", mine, "customer", Map.of("id", CUSTOMER));
        when(users.findByEmail(anyString())).thenReturn(Optional.empty());
        when(users.findByEmail("seven@example.com")).thenReturn(Optional.of(Customer.newBuilder().setId(CUSTOMER).build()));
        assertEquals(List.of(row), data(staff(FIND, vars("c", mine)), "staffReservations"));
        assertEquals(List.of(row), data(staff(FIND, vars("e", "seven@example.com")), "staffReservations"));
        assertEquals(List.of(), data(staff(FIND, vars("e", "who@example.com")), "staffReservations"));
        assertEquals(List.of(), data(staff(FIND, vars("c", mine.toLowerCase())), "staffReservations"));
        assertEquals("BAD_USER_INPUT", counterCode(staff(FIND, Map.of())));
        assertEquals("BAD_USER_INPUT", counterCode(staff(FIND, vars("c", mine, "e", "a@example.com"))));
        assertEquals("FORBIDDEN", counterCode(execute(FIND, Map.of())));
        when(users.findByEmail(anyString())).thenThrow(new UserClient.UserServiceException("x", true, null));
        assertNull(counterCode(staff(FIND, vars("e", "seven@example.com"))), "an error without a code, not an empty list");
    }

    // --- P5-F5-T2: no-shows (2python: test_no_show.py) ---

    static final String MARK = "mutation { markNoShows }";

    Object statusOf(String code) {
        Map<String, Object> r = data(execute("query($c: String!) { reservation(confirmationCode: $c) { status } }", Map.of("c", code)), "reservation");
        return r.get("status");
    }

    @Test
    void noShowOnlyAfterTheGracePeriod() {
        String c = (String) create("1", P, R).get("confirmationCode");
        clock.now = Instant.parse(P).plus(java.time.Duration.ofHours(24));
        assertEquals(0, (Integer) data(staff(MARK, Map.of()), "markNoShows"));
        assertEquals("CONFIRMED", statusOf(c));
        clock.now = clock.now.plusSeconds(1);
        assertEquals(1, (Integer) data(staff(MARK, Map.of()), "markNoShows"));
        assertEquals("NO_SHOW", statusOf(c));
        assertEquals(0, (Integer) data(staff(MARK, Map.of()), "markNoShows"));
        assertEquals(1, FLEET.released().size());
        assertTrue(FLEET.holds().isEmpty());
        assertEquals("INVALID_TRANSITION", counterCode(staff(PICK_UP, reading(c, 1, 1))));
    }

    @Test
    void noShowWithAGraceOfZeroAndOtherStatusesLeftAlone() {
        String active = (String) create("1", P, R).get("confirmationCode");
        String cancelled = (String) create("2", P, R).get("confirmationCode");
        String late = (String) create("3", P, R).get("confirmationCode");
        data(staff(PICK_UP, reading(active, 1, 1)), "pickUp");
        run(CANCEL, vars("c", cancelled));
        clock.now = Instant.parse(P);
        assertEquals(0, noShows.mark(java.time.Duration.ZERO, NoShows.MARK_TIME));
        clock.now = clock.now.plusSeconds(1);
        assertEquals(1, noShows.mark(java.time.Duration.ZERO, NoShows.MARK_TIME));
        assertEquals(List.of("ACTIVE", "CANCELLED", "NO_SHOW"), List.of(statusOf(active), statusOf(cancelled), statusOf(late)));
    }

    @Test
    void aFailedReleaseLeavesTheStatusAndTheJobRoundNeverThrows() {
        String c = (String) create("1", P, R).get("confirmationCode");
        FLEET.fail.put("ReleaseHold", Status.UNAVAILABLE);
        clock.now = Instant.parse(P).plus(java.time.Duration.ofDays(2));
        noShows.round();
        assertEquals("NO_SHOW", statusOf(c));
        assertEquals(1, FLEET.released().size());
        noShows.round();
        assertEquals(1, FLEET.released().size(), "not retried");
        clock.now = null; // the next round fails inside
        noShows.round();
        clock.now = NOW;
    }

    @Test
    void aRequestExpiresAtItsTimeAndAnAnswerAfterItIsRefused() { // P9-F4-T4 (2python: test_no_show.py, the same name)
        String c = (String) create("1", P, R).get("confirmationCode");
        jdbc.update("update reservations set status = 'PENDING', expires_at = ?, host_id = '8'",
                new UtcDateTimeText().convertToDatabaseColumn(clock.now.plus(java.time.Duration.ofHours(1))));
        clock.now = clock.now.plus(java.time.Duration.ofMinutes(59)).plusSeconds(59);
        assertEquals(0, noShows.expire());
        assertEquals("PENDING", statusOf(c));
        clock.now = clock.now.plusSeconds(1);
        assertEquals("CANNOT_ACCEPT", counterCode(executeAs("8", "mutation($c: String!) { acceptReservation(confirmationCode: $c) { status } }",
                Map.of("c", c))), "the time decides, not the job");
        assertEquals(1, noShows.expire());
        assertEquals("EXPIRED", statusOf(c));
        assertEquals(0, noShows.expire());
        assertEquals(1, FLEET.released().size());
    }

    /** PR #15 round 4, finding 1 (2python: test_no_show.py, the same name): the time after the wait for the write lock decides. */
    @ParameterizedTest
    @CsvSource({"acceptReservation, PENDING, expires_at, CANNOT_ACCEPT", "declineReservation, PENDING, expires_at, CANNOT_ACCEPT",
            "hostCancelReservation, CONFIRMED, pickup_at, CANNOT_CANCEL"})
    void aHostAnswerThatWaitedForTheWriteLockReadsTheTimeAfterIt(String operation, String before, String limit, String error) throws Exception {
        String c = (String) create("1", P, R).get("confirmationCode");
        Instant at = clock.now.plus(java.time.Duration.ofHours(1));
        jdbc.update("update reservations set status = ?, " + limit + " = ?, host_id = '8'", before, new UtcDateTimeText().convertToDatabaseColumn(at));
        clock.now = at.minusSeconds(1);
        String file = jdbc.queryForObject("select file from pragma_database_list where name = 'main'", String.class);
        try (var other = java.sql.DriverManager.getConnection("jdbc:sqlite:" + file); var statement = other.createStatement()) {
            statement.execute("BEGIN IMMEDIATE");
            Thread later = new Thread(() -> {
                try {
                    Thread.sleep(300); // sooner than SQLite gives up (5 s)
                    clock.now = at;
                    statement.execute("ROLLBACK");
                } catch (Exception e) {
                    throw new IllegalStateException(e);
                }
            });
            later.start();
            ExecutionResult r = executeAs("8", "mutation($c: String!) { " + operation + "(confirmationCode: $c) { status } }", Map.of("c", c));
            later.join();
            assertEquals(error, counterCode(r));
        }
        assertEquals(before, statusOf(c));
    }

    /** `n` CONFIRMED reservations that are due, straight into the table; fleet answers every call after `delayMillis`. */
    void backlog(int n, long delayMillis) {
        Instant pickup = Instant.parse(P);
        for (int i = 0; i < n; i++) {
            reservations.insert(new Reservation("late-" + i, reservations.newCode(), "1", CUSTOMER, pickup, Instant.parse(R),
                    Pricing.quote(5000, pickup, Instant.parse(R)), NOW, null), io.grpc.Deadline.after(60, java.util.concurrent.TimeUnit.SECONDS), row -> { });
        }
        clock.now = pickup.plus(java.time.Duration.ofDays(2));
        FLEET.delayMillis = delayMillis;
    }

    @Test
    void holdsAreReleasedSideBySide() { // review PR #12: one at a time, 100 of them took longer than the gateway waits
        backlog(2 * NoShows.RELEASES_AT_ONCE, 300);
        assertEquals(2 * NoShows.RELEASES_AT_ONCE, (Integer) data(staff(MARK, Map.of()), "markNoShows"));
        assertEquals(2 * NoShows.RELEASES_AT_ONCE, FLEET.released().size());
        assertTrue(FLEET.mostAtOnce > 1 && FLEET.mostAtOnce <= NoShows.RELEASES_AT_ONCE, "at once: " + FLEET.mostAtOnce);
    }

    @Test
    void aCallStopsMarkingInTimeAndTheNextOneGoesOn() {
        backlog(30, 500);
        java.time.Duration grace = java.time.Duration.ofHours(24);
        int first = noShows.mark(grace, java.time.Duration.ofMillis(200)); // over while the first releases still run
        assertTrue(first >= 1 && first <= NoShows.RELEASES_AT_ONCE, "first: " + first);
        assertEquals(first, FLEET.answered, "every hold of a marked reservation is released before the answer");
        FLEET.delayMillis = 0;
        assertEquals(30 - first, noShows.mark(grace, NoShows.MARK_TIME));
        assertEquals(30, FLEET.released().stream().distinct().count());
    }

    // --- review PR #12 (2026-12-15), finding 2: the limit covers the query and the waits for SQLite's lock ---

    @ParameterizedTest
    @CsvSource({"BEGIN EXCLUSIVE", "BEGIN IMMEDIATE"})
    void anotherWriterDoesNotStretchTheCall(String lock) throws Exception {
        backlog(3, 0);
        String file = jdbc.queryForObject("select file from pragma_database_list where name = 'main'", String.class);
        try (var other = java.sql.DriverManager.getConnection("jdbc:sqlite:" + file); var statement = other.createStatement()) {
            statement.execute(lock);
            long began = System.nanoTime();
            assertEquals(0, noShows.mark(java.time.Duration.ofHours(24), java.time.Duration.ofMillis(400)));
            long ms = (System.nanoTime() - began) / 1_000_000;
            assertTrue(ms < 2000, "SQLite's usual wait is 5 s; took " + ms + " ms");
            statement.execute("ROLLBACK");
        }
        assertEquals(5000, jdbc.queryForObject("pragma busy_timeout", Integer.class), "the pooled connection waits as usual again");
        assertEquals(3, noShows.mark(java.time.Duration.ofHours(24), NoShows.MARK_TIME));
    }

    @Test
    void theWaitForAPooledConnectionCounts() throws Exception { // review round 3, finding 2
        backlog(3, 0);
        var pool = (com.zaxxer.hikari.HikariDataSource) jdbc.getDataSource();
        assertEquals(NoShows.MARK_TIME.toMillis(), pool.getConnectionTimeout());
        var taken = new java.util.ArrayList<java.sql.Connection>();
        try {
            for (int i = 0; i < pool.getMaximumPoolSize(); i++) {
                taken.add(pool.getConnection());
            }
            long began = System.nanoTime();
            assertEquals(0, noShows.mark());
            long ms = (System.nanoTime() - began) / 1_000_000;
            assertTrue(ms < 6000, "took " + ms + " ms");
        } finally {
            for (var connection : taken) {
                connection.close();
            }
        }
        assertEquals(3, noShows.mark());
    }

    @Test
    void whatIsMarkedIsReleasedWhenALaterUpdateFails() {
        backlog(3, 50);
        jdbc.execute("CREATE TRIGGER fails BEFORE UPDATE ON reservations WHEN old.id = 'late-1' BEGIN SELECT RAISE(ABORT, 'disk'); END");
        try {
            org.junit.jupiter.api.Assertions.assertThrows(org.springframework.dao.DataAccessException.class,
                    () -> noShows.mark(java.time.Duration.ofHours(24), NoShows.MARK_TIME));
            assertEquals(java.util.List.of("late-0"), FLEET.released());
            assertEquals(1, FLEET.answered);
        } finally {
            jdbc.execute("DROP TRIGGER fails");
        }
    }

    @Test
    void markNoShowsIsForStaff() {
        assertEquals("FORBIDDEN", counterCode(execute(MARK, Map.of())));
        assertEquals("UNAUTHENTICATED", counterCode(executeAs(null, MARK, Map.of())));
    }

    @Test
    void theGracePeriodIsAWholeNumberOfHours() {
        assertEquals(java.time.Duration.ofHours(24), NoShows.grace(""));
        assertEquals(java.time.Duration.ZERO, NoShows.grace("0"));
        assertEquals(java.time.Duration.ofHours(48), NoShows.grace(" 48 "));
        for (String bad : List.of("-1", "1.5", "a day", "٢", "9999999")) {
            org.junit.jupiter.api.Assertions.assertThrows(IllegalStateException.class, () -> NoShows.grace(bad), bad);
        }
    }

    /** PR #15 finding 1: the offer read before the hold said instantBook, the host turned it off before the hold was written. */
    @Test
    void aHostWhoTurnsInstantBookOffWhileTheHoldIsWrittenGetsARequest() {
        FLEET.hostInstantBook.addAll(List.of(true, false));
        assertEquals("PENDING", create("1", P, R).get("status"));
    }

    @Test
    void aRequestThatBecameTooLateWhileTheHoldWasWrittenHoldsNothing() {
        FLEET.hostInstantBook.addAll(List.of(true, false));
        String soon = "2030-01-01T01:00:00Z";
        String back = "2030-01-02T01:00:00Z";
        assertEquals("TOO_LATE_TO_REQUEST", codeOf(CREATE, vars("v", "1", "p", soon, "r", back)));
        assertEquals(1, FLEET.released().size());
        assertTrue(FLEET.holds().isEmpty());
        FLEET.hostInstantBook.clear();
        assertEquals("CONFIRMED", create("1", soon, back).get("status"));
    }

    // --- P10-F2-T2: ratings on Vehicle, one GROUP BY for many vehicles (card D6); the rows of 2python's test_reviews.py ---------------

    static final String RETURNED = "2026-12-01 12:00:00.000000";
    static final Instant RETURNED_AT = Instant.parse("2026-12-01T12:00:00Z");
    private int trips;

    /** A COMPLETED reservation of `vehicleId`, returned at RETURNED, and its reviews: role, stars pairs; `hidden` hides the customer's. */
    private void trip(String vehicleId, String hostId, boolean hidden, Object... rolesAndStars) {
        tripOf("1", vehicleId, hostId, hidden, rolesAndStars);
    }

    private void tripOf(String customer, String vehicleId, String hostId, boolean hidden, Object... rolesAndStars) {
        String id = "trip-" + (++trips);
        jdbc.update("insert into reservations (id, confirmation_code, vehicle_id, customer_id, pickup_at, return_at, status, days,"
                + " daily_rate_cents, subtotal_cents, tax_cents, total_cents, created_at, returned_at, host_id)"
                + " values (?, ?, ?, ?, ?, ?, 'COMPLETED', 1, 1, 1, 0, 1, ?, ?, ?)", id, id, vehicleId, customer, RETURNED, RETURNED, RETURNED, RETURNED, hostId);
        for (int k = 0; k < rolesAndStars.length; k += 2) {
            String role = (String) rolesAndStars[k];
            jdbc.update("insert into reviews (reservation_id, author_role, author_id, stars, created_at, hidden) values (?, ?, '1', ?, ?, ?)",
                    id, role, rolesAndStars[k + 1], RETURNED, hidden && role.equals("CUSTOMER"));
        }
    }

    static final String VEHICLE_RATINGS = "query($r: [_Any!]!) { _entities(representations: $r) { ... on Vehicle { id rating reviewCount } } }";

    @Test
    @SuppressWarnings("unchecked")
    void twentyVehiclesAreOneQueryAndOnlyPublicReviewsCount() {
        trip("1", null, false, "CUSTOMER", 5); // company vehicle: public at once
        trip("1", null, false, "CUSTOMER", 4);
        trip("1", null, false, "CUSTOMER", 4); // 13 / 3 = 4.33 -> 4.3
        trip("2", "7", false, "CUSTOMER", 2); // the host has not written: not public yet
        trip("3", "7", false, "CUSTOMER", 3, "HOST", 5); // both wrote: public; the host's stars never count here
        trip("3", "7", true, "CUSTOMER", 1, "HOST", 5);
        trip("4", null, false, "CUSTOMER", 4);
        trip("4", null, false, "CUSTOMER", 5); // 4.5 stays 4.5
        clock.now = RETURNED_AT.plusSeconds(3600);
        List<Map<String, Object>> reps = new java.util.ArrayList<>();
        for (int n = 1; n <= 20; n++) {
            reps.add(Map.of("__typename", "Vehicle", "id", String.valueOf(n)));
        }
        ExecutionResult result = executeAs(null, VEHICLE_RATINGS, Map.of("r", reps));
        assertTrue(result.getErrors().isEmpty(), result.getErrors().toString());
        Map<String, List<Object>> got = new HashMap<>();
        for (Map<String, Object> v : (List<Map<String, Object>>) ((Map<String, Object>) result.getData()).get("_entities")) {
            got.put((String) v.get("id"), Arrays.asList(v.get("rating"), v.get("reviewCount")));
        }
        verify(reviews, times(1)).ratings(anySet(), any());
        assertEquals(List.of(Arrays.asList(4.3, 3), Arrays.asList(null, 0), Arrays.asList(3.0, 1), Arrays.asList(4.5, 2), Arrays.asList(null, 0)),
                List.of(got.get("1"), got.get("2"), got.get("3"), got.get("4"), got.get("20")));
        clock.now = RETURNED_AT.plus(Reviews.WINDOW);
        result = executeAs(null, VEHICLE_RATINGS, Map.of("r", List.of(Map.of("__typename", "Vehicle", "id", "2"))));
        assertEquals(List.of(Map.of("id", "2", "rating", 2.0, "reviewCount", 1)), ((Map<String, Object>) result.getData()).get("_entities"),
                "14 days after the return a lone review is public");
    }

    @Test
    void averageRoundsHalfUp() {
        assertEquals(Arrays.asList(null, 4.5, 4.3, 4.7, 1.0), Arrays.asList(Reviews.average(0, 0), Reviews.average(9, 2), Reviews.average(13, 3),
                Reviews.average(14, 3), Reviews.average(1, 1)));
    }

    static final String VEHICLE_PAGE = "query($r: [_Any!]!, $f: Int, $a: ID) { _entities(representations: $r) { ... on Vehicle { reviews(first: $f, after: $a) { id } } } }";

    @SuppressWarnings("unchecked")
    private Object page(Object first, Object after) {
        Map<String, Object> v = new HashMap<>();
        v.put("r", List.of(Map.of("__typename", "Vehicle", "id", "5")));
        v.put("f", first);
        v.put("a", after);
        ExecutionResult result = executeAs(null, VEHICLE_PAGE, v);
        if (!result.getErrors().isEmpty()) {
            return result.getErrors().get(0).getExtensions().get("code");
        }
        List<Map<String, Object>> vehicles = (List<Map<String, Object>>) ((Map<String, Object>) result.getData()).get("_entities");
        return ((List<Map<String, Object>>) vehicles.get(0).get("reviews")).stream().map(r -> r.get("id")).toList();
    }

    /** The P10 acceptance test of this needs three trips on one vehicle (card P10-L1); the same check here, on rows. */
    @Test
    void reviewsComeNewestFirstInPages() {
        for (int k = 0; k < 3; k++) {
            trip("5", null, false, "CUSTOMER", 5);
        }
        trip("5", "7", false, "CUSTOMER", 1); // not public: never on a page
        clock.now = RETURNED_AT;
        List<String> newest = jdbc.queryForList("select id from reviews where stars = 5 order by id desc", Long.class).stream().map(String::valueOf).toList();
        assertEquals(newest, page(null, null)); // same createdAt: the higher id is newer
        assertEquals(newest.subList(0, 2), page(2, null));
        assertEquals(newest.subList(2, 3), page(2, newest.get(1)));
        assertEquals(List.of(), page(null, "999999"));
        assertEquals(List.of(), page(null, "x"));
        assertEquals("BAD_USER_INPUT", page(0, null));
        assertEquals("BAD_USER_INPUT", page(51, null));
    }

    /** P10-F3-T2: hosts' public reviews of a customer, seen by the host of the reservation only; 6 rows, one GROUP BY. */
    @Test
    @SuppressWarnings("unchecked")
    void theGuestRatingIsTheHostsOnlyAndOneQuery() {
        tripOf("21", "1", "7", false, "CUSTOMER", 5, "HOST", 3);
        tripOf("21", "2", "8", false, "CUSTOMER", 5, "HOST", 4); // another host's review counts too: 3.5
        tripOf("21", "3", "8", false, "HOST", 1); // the customer has not written: not public yet
        tripOf("21", "4", "7", false, "CUSTOMER", 2); // the customer's own stars never count here
        for (int n = 0; n < 4; n++) {
            tripOf(String.valueOf(30 + n), String.valueOf(10 + n), "7", false); // new customers: null
        }
        clock.now = RETURNED_AT.plusSeconds(3600);
        ExecutionResult result = executeAs("7", "{ hostReservations { customer { id } customerRating } }", Map.of());
        assertTrue(result.getErrors().isEmpty(), result.getErrors().toString());
        List<String> got = ((List<Map<String, Object>>) ((Map<String, Object>) result.getData()).get("hostReservations")).stream()
                .map(r -> ((Map<String, Object>) r.get("customer")).get("id") + "=" + r.get("customerRating")).sorted().toList();
        assertEquals(List.of("21=3.5", "21=3.5", "30=null", "31=null", "32=null", "33=null"), got);
        verify(reviews, times(1)).customerRatings(anySet(), any());
        result = executeAs("21", "{ reservations { customerRating } }", Map.of());
        assertTrue(result.getErrors().isEmpty(), result.getErrors().toString());
        assertTrue(((List<Map<String, Object>>) ((Map<String, Object>) result.getData()).get("reservations")).stream()
                .allMatch(r -> r.get("customerRating") == null), "not for the customer");
    }

    /** Fix #16 round 2 finding 2: `myReview` and `reviews` of every reservation of a list share one query. */
    @Test
    @SuppressWarnings("unchecked")
    void theReviewsOfAListOfReservationsAreOneQuery() {
        tripOf("21", "1", "7", false, "CUSTOMER", 5, "HOST", 3); // both wrote: both public
        tripOf("22", "2", "7", false, "HOST", 4); // the host's own, not public yet
        tripOf("23", "3", "7", false, "CUSTOMER", 2); // the customer's, not public yet: the host sees none
        for (int n = 0; n < 5; n++) {
            tripOf(String.valueOf(30 + n), String.valueOf(10 + n), "7", false); // no review
        }
        clock.now = RETURNED_AT.plusSeconds(3600);
        ExecutionResult result = executeAs("7", "{ hostReservations { customer { id } myReview { stars } reviews { authorRole stars } } }", Map.of());
        assertTrue(result.getErrors().isEmpty(), result.getErrors().toString());
        Map<String, String> got = new HashMap<>();
        for (Map<String, Object> r : (List<Map<String, Object>>) ((Map<String, Object>) result.getData()).get("hostReservations")) {
            got.put((String) ((Map<String, Object>) r.get("customer")).get("id"), r.get("myReview") + " " + r.get("reviews"));
        }
        assertEquals("{stars=3} [{authorRole=CUSTOMER, stars=5}, {authorRole=HOST, stars=3}]", got.get("21"));
        assertEquals("{stars=4} []", got.get("22"));
        assertEquals("null []", got.get("23"));
        assertEquals("null []", got.get("30"));
        verify(reviews, times(1)).ofReservations(anySet());
        verify(reviews, times(0)).ofReservation(any());
    }

    // --- review PR #15 round 5 (2026-12-29), finding 1: card PR15-R5-1 = A ---

    static final String QUOTE_CHANGE = "query($c: String!) { quoteChange(confirmationCode: $c, pickupAt: \"2030-06-11T10:00:00Z\","
            + " returnAt: \"2030-06-12T10:00:00Z\") { totalCents } }";

    @Test
    void aBookingTheHostMustApproveCannotMoveToDatesTheHostNeverSaw() {
        FLEET.hostInstantBook.add(true);
        String code = (String) create("1", P, R).get("confirmationCode");
        FLEET.hostInstantBook.clear();
        FLEET.hostInstantBook.add(false); // the same as a request the host accepted: CONFIRMED, and the host approves every booking
        assertEquals("CANNOT_CHANGE", codeOf(QUOTE_CHANGE, vars("c", code)));
        assertEquals("CANNOT_CHANGE", codeOf(CHANGE_DATES, vars("c", code)));
        assertEquals("2030-06-01 10:00:00.000000", jdbc.queryForObject("select pickup_at from reservations", String.class));
        FLEET.hostInstantBook.clear();
        FLEET.hostInstantBook.add(true);
        run(QUOTE_CHANGE, vars("c", code));
        run(CHANGE_DATES, vars("c", code));
        assertEquals("2030-06-11 10:00:00.000000", jdbc.queryForObject("select pickup_at from reservations", String.class));
    }

    @Test
    void aChangeOfACompanyBookingDoesNotAskWhoOwnsTheVehicle() {
        String code = (String) create("1", P, R).get("confirmationCode");
        int calls = FLEET.calls;
        run(QUOTE_CHANGE, vars("c", code));
        assertEquals(calls, FLEET.calls);
    }

    // --- review PR #15 round 6 (2026-12-31), finding 1: instantBook is read again once the replacement hold is written ---

    @Test
    void aHostWhoTurnsInstantBookOffWhileTheDatesChangeKeepsTheOldDates() {
        FLEET.hostInstantBook.add(true);
        String code = (String) create("1", P, R).get("confirmationCode");
        FLEET.hostInstantBook.clear();
        FLEET.hostInstantBook.addAll(List.of(true, false)); // true at the first read; the host turns it off before the new hold is written
        assertEquals("CANNOT_CHANGE", codeOf(CHANGE_DATES, vars("c", code)));
        assertEquals("2030-06-01 10:00:00.000000", jdbc.queryForObject("select pickup_at from reservations", String.class));
        assertEquals(1, FLEET.released().size(), "the new hold");
        assertTrue(FLEET.released().get(0).contains("#"));
        assertEquals(1, FLEET.holds().size(), "the old hold is still there");
    }

    // --- review of the merged PR #16 (2027-01-01), finding 1: a host's earnings are read per ledger page ---

    @Test
    @SuppressWarnings("unchecked")
    void theEarningsOfAHostAreReadPerLedgerPage() {
        trip("1", "7", false);
        trip("2", "7", false);
        trip("3", "7", false);
        String first = "trip-" + (trips - 2);
        String second = "trip-" + (trips - 1);
        String third = "trip-" + trips;
        for (int n = 0; n < 1200; n++) { // the ledger knows them, booking does not: left out, as before
            BANK.shares.add("gone-" + n);
        }
        BANK.shares.set(0, first); // the first page, its last row, the last page
        BANK.shares.set(499, third);
        BANK.shares.set(1199, second);
        ExecutionResult result = executeAs("7", "{ hostEarnings { reservation { id } baseCents platformFeeCents earningCents } }", Map.of());
        assertTrue(result.getErrors().isEmpty(), result.getErrors().toString());
        List<Map<String, Object>> rows = (List<Map<String, Object>>) ((Map<String, Object>) result.getData()).get("hostEarnings");
        assertEquals(List.of(third, second, first), rows.stream().map(r -> ((Map<String, Object>) r.get("reservation")).get("id")).toList(),
                "the same return time: the higher id first");
        assertEquals(Map.of("reservation", Map.of("id", third), "baseCents", 10, "platformFeeCents", 2, "earningCents", 8), rows.get(0));
        org.mockito.ArgumentCaptor<java.util.Set<String>> asked = org.mockito.ArgumentCaptor.forClass(java.util.Set.class);
        verify(reservations, times(3)).forHost(asked.capture(), anyString());
        assertEquals(List.of(500, 500, 200), asked.getAllValues().stream().map(java.util.Set::size).toList(), "one statement per page, at most its 500 ids");
    }
}
