package com.sequoiadrive.fleet;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.sequoiadrive.fleet.v1.CreateClassHoldRequest;
import com.sequoiadrive.fleet.v1.CreateHoldRequest;
import com.sequoiadrive.fleet.v1.FleetServiceGrpc;
import com.sequoiadrive.fleet.v1.GetClassOfferRequest;
import com.sequoiadrive.fleet.v1.GetVehicleRequest;
import com.sequoiadrive.fleet.v1.GetVehicleResponse;
import com.sequoiadrive.fleet.v1.ListReservationHoldsRequest;
import com.sequoiadrive.fleet.v1.ReleaseHoldRequest;
import io.grpc.Grpc;
import io.grpc.InsecureChannelCredentials;
import io.grpc.ManagedChannel;
import io.grpc.Status;
import io.grpc.StatusRuntimeException;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.function.Function;
import java.util.stream.Collectors;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.RepeatedTest;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.TestInstance;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;

/**
 * CreateHold, ReleaseHold and GetVehicle through the real gRPC server of the context (Netty on localhost), on a
 * SQLite file. Mirrors 2python/tests/unit/test_grpc_server.py and test_holds.py.
 */
@SpringBootTest(properties = {FleetTestDb.URL, FleetTestDb.GRPC_PORT, FleetTestDb.SECRET})
@TestInstance(TestInstance.Lifecycle.PER_CLASS)
class FleetGrpcTest {
    static final String START = "2030-06-01T10:00:00Z";
    static final String END = "2030-06-04T10:00:00Z";

    @Autowired FleetGrpcServer server;
    @Autowired JdbcTemplate jdbc;
    @Autowired FleetData data;

    ManagedChannel channel;
    FleetServiceGrpc.FleetServiceBlockingStub stub;

    @BeforeAll
    void connect() {
        channel = Grpc.newChannelBuilder("localhost:" + server.port(), InsecureChannelCredentials.create()).build();
        stub = FleetServiceGrpc.newBlockingStub(channel).withDeadlineAfter(1, TimeUnit.MINUTES);
    }

    @AfterAll
    void disconnect() throws InterruptedException {
        channel.shutdownNow().awaitTermination(5, TimeUnit.SECONDS);
    }

    @BeforeEach
    void noHolds() {
        jdbc.update("delete from vehicle_holds");
    }

    static CreateHoldRequest hold(String vehicleId, String start, String end, String reservationId) {
        return CreateHoldRequest.newBuilder().setVehicleId(vehicleId).setStartAt(start).setEndAt(end)
                .setReservationId(reservationId).build();
    }

    static CreateHoldRequest hold(String reservationId) {
        return hold("1", START, END, reservationId);
    }

    static Status.Code codeOf(Runnable call) {
        return assertThrows(StatusRuntimeException.class, call::run).getStatus().getCode();
    }

    long holdCount() {
        return jdbc.queryForObject("select count(*) from vehicle_holds", Long.class);
    }

    @Test
    void getVehicle() {
        GetVehicleResponse reply = stub.getVehicle(GetVehicleRequest.newBuilder().setVehicleId("1").build());
        assertEquals("1", reply.getVehicleId());
        assertTrue(reply.getDailyRateCents() > 0);
        assertEquals(Status.Code.NOT_FOUND,
                codeOf(() -> stub.getVehicle(GetVehicleRequest.newBuilder().setVehicleId("999999").build())));
        assertEquals(Status.Code.INVALID_ARGUMENT,
                codeOf(() -> stub.getVehicle(GetVehicleRequest.newBuilder().setVehicleId("abc").build())));
    }

    /** Review PR #12 round 5, finding 2: the caller's deadline passes while the hold waits for the write lock; its ReleaseHold may go first. */
    @Test
    void aHoldWhoseCallerGaveUpIsNeverWritten() throws Exception {
        String url = jdbc.execute((java.sql.Connection c) -> c.getMetaData().getURL());
        try (java.sql.Connection writer = java.sql.DriverManager.getConnection(url); var statement = writer.createStatement()) {
            statement.execute("begin immediate");
            var hurried = FleetServiceGrpc.newBlockingStub(channel);
            assertEquals(Status.Code.DEADLINE_EXCEEDED,
                    codeOf(() -> hurried.withDeadlineAfter(300, TimeUnit.MILLISECONDS).createHold(hold("late"))));
            assertEquals(Status.Code.DEADLINE_EXCEEDED,
                    codeOf(() -> hurried.withDeadlineAfter(300, TimeUnit.MILLISECONDS).createClassHold(CreateClassHoldRequest.newBuilder()
                            .setLocationId("1").setVehicleClass("SUV").setStartAt(START).setEndAt(END).setReservationId("late2").build())));
            statement.execute("rollback");
        }
        Thread.sleep(1000); // the wait for the lock polls; by now both have had it
        assertEquals(0, holdCount());
        stub.createHold(hold("next"));
    }

    @Test
    void createHoldOkThenRetryOverlapAndBackToBack() {
        stub.createHold(hold("r1"));
        stub.createHold(hold("r1")); // same reservation_id, same arguments: idempotent
        assertEquals(1, holdCount());
        assertEquals(Status.Code.ALREADY_EXISTS, codeOf(() -> stub.createHold(hold("r2"))));
        stub.createHold(hold("1", END, "2030-06-05T10:00:00Z", "r3")); // back to back after
        stub.createHold(hold("1", "2030-05-31T10:00:00Z", START, "r4")); // back to back before
        stub.createHold(hold("2", START, END, "r5")); // another vehicle is unaffected
        assertEquals(4, holdCount());
    }

    @ParameterizedTest(name = "{0}")
    @CsvSource({
        "identical,     2030-06-01T10:00:00Z, 2030-06-04T10:00:00Z",
        "overlap-start, 2030-06-01T09:00:00Z, 2030-06-01T11:00:00Z",
        "overlap-end,   2030-06-04T09:00:00Z, 2030-06-04T11:00:00Z",
        "inside,        2030-06-02T10:00:00Z, 2030-06-02T11:00:00Z",
        "contains,      2030-05-31T10:00:00Z, 2030-06-05T10:00:00Z",
        "offset-inside, 2030-06-04T14:59:59+05:00, 2030-06-04T20:00:00+05:00",
    })
    void overlappingHoldIsRejected(String name, String start, String end) {
        stub.createHold(hold("r1"));
        assertEquals(Status.Code.ALREADY_EXISTS, codeOf(() -> stub.createHold(hold("1", start, end, "r2"))));
        assertEquals(1, holdCount());
    }

    @Test
    void sameReservationIsIdempotentAcrossOffsetsAndRejectsAnotherWindow() {
        stub.createHold(hold("r1"));
        stub.createHold(hold("1", "2030-06-01T15:00:00+05:00", END, "r1")); // the same instant, another offset
        assertEquals(1, holdCount());
        assertEquals(Status.Code.ALREADY_EXISTS,
                codeOf(() -> stub.createHold(hold("1", "2030-07-01T10:00:00Z", "2030-07-02T10:00:00Z", "r1"))));
        assertEquals(Status.Code.ALREADY_EXISTS, codeOf(() -> stub.createHold(hold("2", START, END, "r1"))));
        assertEquals(1, holdCount());
    }

    @Test
    void unknownVehicleIsNotFound() {
        assertEquals(Status.Code.NOT_FOUND, codeOf(() -> stub.createHold(hold("999999", START, END, "r1"))));
        assertEquals(0, holdCount());
    }

    @ParameterizedTest(name = "{0}")
    @CsvSource({
        "bad-time,          1, not a time,           2030-06-04T10:00:00Z, r1",
        "no-offset,         1, 2030-06-01T10:00:00Z, 2030-06-04T10:00:00,  r1",
        "end-before-start,  1, 2030-06-04T10:00:00Z, 2030-06-01T10:00:00Z, r1",
        "empty-window,      1, 2030-06-01T10:00:00Z, 2030-06-01T10:00:00Z, r1",
        "bad-id,            x, 2030-06-01T10:00:00Z, 2030-06-04T10:00:00Z, r1",
        "no-reservation-id, 1, 2030-06-01T10:00:00Z, 2030-06-04T10:00:00Z, ''",
    })
    void invalidArgument(String name, String vehicleId, String start, String end, String reservationId) {
        assertEquals(Status.Code.INVALID_ARGUMENT, codeOf(() -> stub.createHold(hold(vehicleId, start, end, reservationId))));
        assertEquals(0, holdCount());
    }

    @Test
    void releaseIsIdempotentAndFreesTheWindow() {
        stub.createHold(hold("r1"));
        stub.releaseHold(ReleaseHoldRequest.newBuilder().setReservationId("r1").build());
        stub.releaseHold(ReleaseHoldRequest.newBuilder().setReservationId("r1").build());
        stub.releaseHold(ReleaseHoldRequest.newBuilder().setReservationId("never-existed").build());
        stub.createHold(hold("r2"));
        assertEquals(1, holdCount());
    }

    @Test
    void storedLikePythonAndRowsFromEitherStackCompare() {
        stub.createHold(hold("1", START, "2030-06-04T10:00:00.123456Z", "r1"));
        Map<String, Object> row = jdbc.queryForMap(
                "select start_at, typeof(start_at) t, end_at from vehicle_holds where reservation_id = 'r1'");
        // the text SQLAlchemy writes for 2python's UtcDateTime (read from a database 2python wrote, 2026-12-14)
        assertEquals("2030-06-01 10:00:00.000000", row.get("start_at"));
        assertEquals("text", row.get("t"));
        assertEquals("2030-06-04 10:00:00.123456", row.get("end_at"));
        // a row as 2python writes it blocks CreateHold and the vehicles filter
        jdbc.update("insert into vehicle_holds (vehicle_id, start_at, end_at, reservation_id)"
                + " values (2, '2030-06-01 10:00:00.000000', '2030-06-04 10:00:00.000000', 'py')");
        assertEquals(Status.Code.ALREADY_EXISTS,
                codeOf(() -> stub.createHold(hold("2", "2030-06-03T10:00:00Z", "2030-06-05T10:00:00Z", "r2"))));
        stub.createHold(hold("2", END, "2030-06-05T10:00:00Z", "r3"));
        List<Long> free = data.vehicles(1L, null, Instant.parse("2030-06-02T00:00:00Z"),
                Instant.parse("2030-06-03T00:00:00Z"), null, null, null).stream().map(Vehicle::getId).toList();
        assertTrue(!free.contains(1L) && !free.contains(2L) && free.contains(3L), free.toString());
    }

    // --- P6: by class. Location 1 has two SUVs: 3 (6800) and 4 (11500) ---

    static CreateClassHoldRequest.Builder classHold(String reservationId) {
        return CreateClassHoldRequest.newBuilder().setLocationId("1").setVehicleClass("SUV").setStartAt(START).setEndAt(END)
                .setReservationId(reservationId);
    }

    @Test
    void createClassHoldPicksRetriesAndSellsOut() {
        var offer = stub.getClassOffer(GetClassOfferRequest.newBuilder().setLocationId("1").setVehicleClass("SUV").setStartAt(START).setEndAt(END).build());
        assertEquals("3 6800", offer.getVehicleId() + " " + offer.getDailyRateCents());
        assertEquals(0, holdCount(), "reads only");
        for (int i = 0; i < 2; i++) { // the second is a retry of a call whose answer was lost
            var held = stub.createClassHold(classHold("c1").build());
            assertEquals("3 6800", held.getVehicleId() + " " + held.getDailyRateCents());
        }
        var second = stub.createClassHold(classHold("c2").setConfirmationCode("SQ-TWO").build());
        assertEquals("4 6800", second.getVehicleId() + " " + second.getDailyRateCents(), "the rate of the class, not of vehicle 4");
        assertEquals("SQ-TWO", jdbc.queryForObject("select confirmation_code from vehicle_holds where reservation_id = 'c2'", String.class));
        assertEquals(Status.Code.NOT_FOUND, codeOf(() -> stub.createClassHold(classHold("c3").build())));
        assertEquals(Status.Code.ALREADY_EXISTS, codeOf(() -> stub.createClassHold(classHold("c1").setEndAt("2030-06-05T10:00:00Z").build())));
        stub.releaseHold(ReleaseHoldRequest.newBuilder().setReservationId("c1").build());
        assertEquals("3", stub.createClassHold(classHold("c3").build()).getVehicleId());
    }

    @Test
    void aRetriedClassHoldAnswersThePriceOfTheFirstAnswer() { // review PR #13 round 2, finding 4 (card PR13-4 = A)
        var first = stub.createClassHold(classHold("c1").build());
        assertEquals("3 6800", first.getVehicleId() + " " + first.getDailyRateCents());
        try {
            jdbc.update("insert into class_rates (location_id, vehicle_class, daily_rate_cents) values (1, 'SUV', 7000)");
            var again = stub.createClassHold(classHold("c1").build());
            assertEquals("3 6800 " + first.getAirportFeeCents(), again.getVehicleId() + " " + again.getDailyRateCents() + " " + again.getAirportFeeCents());
            jdbc.update("update vehicles set retired_at = '2030-01-01 00:00:00.000000' where id in (3, 4)");
            assertEquals(6800, stub.createClassHold(classHold("c1").build()).getDailyRateCents(), "not 0 when the class has no vehicle in use");
            jdbc.update("update vehicles set retired_at = null where id = 4");
            jdbc.update("update vehicle_holds set daily_rate_cents = null, airport_fee_cents = null"); // a hold from before PR13-4
            assertEquals(7000, stub.createClassHold(classHold("c1").build()).getDailyRateCents(), "worked out as before");
        } finally {
            jdbc.update("update vehicles set retired_at = null where id in (3, 4)");
            jdbc.update("delete from class_rates where location_id = 1 and vehicle_class = 'SUV'");
        }
    }

    @ParameterizedTest(name = "{0} = {1}")
    @CsvSource({"locationId, abc, INVALID_ARGUMENT", "vehicleClass, SPACESHIP, INVALID_ARGUMENT", "vehicleClass, '', INVALID_ARGUMENT",
        "startAt, soon, INVALID_ARGUMENT", "endAt, 2030-06-01T10:00:00Z, INVALID_ARGUMENT", "reservationId, '', INVALID_ARGUMENT",
        "locationId, 999, NOT_FOUND", "vehicleClass, LUXURY, NOT_FOUND"})
    void classRequestsThatCannotBeAnswered(String field, String value, Status.Code expected) {
        CreateClassHoldRequest.Builder request = classHold("c1").setLocationId("3");
        switch (field) {
            case "locationId" -> request.setLocationId(value);
            case "vehicleClass" -> request.setVehicleClass(value);
            case "startAt" -> request.setStartAt(value);
            case "endAt" -> request.setEndAt(value);
            default -> request.setReservationId(value);
        }
        assertEquals(expected, codeOf(() -> stub.createClassHold(request.build())));
    }

    /** Two vehicles, 20 at once: exactly two get one, and not the same. */
    @RepeatedTest(5)
    void twentyThreadsShareTheVehiclesOfAClass() throws Exception {
        ExecutorService pool = Executors.newFixedThreadPool(20);
        try {
            List<Future<String>> results = new ArrayList<>();
            for (int n = 0; n < 20; n++) {
                CreateClassHoldRequest request = classHold("race-" + n).build();
                results.add(pool.submit(() -> {
                    try {
                        return stub.createClassHold(request).getVehicleId();
                    } catch (StatusRuntimeException e) {
                        return e.getStatus().getCode().name();
                    }
                }));
            }
            List<String> answers = new ArrayList<>();
            for (Future<String> f : results) {
                answers.add(f.get(1, TimeUnit.MINUTES));
            }
            assertEquals(Map.of("3", 1L, "4", 1L, "NOT_FOUND", 18L),
                    answers.stream().collect(Collectors.groupingBy(Function.identity(), Collectors.counting())));
        } finally {
            pool.shutdownNow();
        }
    }

    // --- P6-F9: the list for booking's clean-up ---

    static ListReservationHoldsRequest list(String createdBefore, String page) {
        return ListReservationHoldsRequest.newBuilder().setCreatedBefore(createdBefore).setPageToken(page).build();
    }

    @Test
    void listReservationHoldsGivesOldOnesAndNeverMaintenance() {
        stub.createHold(hold("now"));
        String row = "insert into vehicle_holds (vehicle_id, start_at, end_at, reservation_id, kind, created_at)"
                + " values (2, '2040-01-01 00:00:00.000000', '2040-01-02 00:00:00.000000', ?, ?, ?)";
        jdbc.update(row, "before-p6", "RESERVATION", null);
        jdbc.update(row, "maintenance:x", "MAINTENANCE", "2020-01-01 00:00:00.000000");
        jdbc.update(row, "old", "RESERVATION", "2020-01-01 00:00:00.000000");
        assertEquals(List.of("before-p6", "old"), stub.listReservationHolds(list("2020-01-01T00:00:01Z", "")).getReservationIdsList());
        assertEquals(List.of("before-p6"), stub.listReservationHolds(list("2020-01-01T00:00:00Z", "")).getReservationIdsList());
        assertEquals(List.of("now", "before-p6", "old"), stub.listReservationHolds(list("2100-01-01T00:00:00Z", "")).getReservationIdsList());
        assertEquals(Status.Code.INVALID_ARGUMENT, codeOf(() -> stub.listReservationHolds(list("soon", ""))));
        assertEquals(Status.Code.INVALID_ARGUMENT, codeOf(() -> stub.listReservationHolds(list("2100-01-01T00:00:00Z", "x"))));
    }

    @Test
    void listReservationHoldsHasPagesOf500() {
        List<Object[]> rows = new ArrayList<>();
        for (int i = 0; i < 501; i++) {
            rows.add(new Object[] {"h" + i});
        }
        jdbc.batchUpdate("insert into vehicle_holds (vehicle_id, start_at, end_at, reservation_id)"
                + " values (2, '2040-01-01 00:00:00.000000', '2040-01-02 00:00:00.000000', ?)", rows);
        var first = stub.listReservationHolds(list("2100-01-01T00:00:00Z", ""));
        assertEquals(500, first.getReservationIdsCount());
        stub.releaseHold(ReleaseHoldRequest.newBuilder().setReservationId("h0").build()); // what is released meanwhile shifts nothing
        var second = stub.listReservationHolds(list("2100-01-01T00:00:00Z", first.getNextPageToken()));
        assertEquals(List.of("h500"), second.getReservationIdsList());
        assertEquals("", second.getNextPageToken());
    }

    /** Tasks.md P4-F2-T1: 20 threads, same vehicle, same window: exactly 1 OK and 19 ALREADY_EXISTS, 20 runs in a row. */
    @RepeatedTest(20)
    void twentyThreadsGetExactlyOneHold() throws Exception {
        int threads = 20;
        ExecutorService pool = Executors.newFixedThreadPool(threads);
        CountDownLatch go = new CountDownLatch(1);
        List<Future<Status.Code>> results = new ArrayList<>();
        try {
            for (int n = 0; n < threads; n++) {
                CreateHoldRequest request = hold("3", START, END, "race-" + n);
                results.add(pool.submit(() -> {
                    go.await();
                    try {
                        stub.createHold(request);
                        return Status.Code.OK;
                    } catch (StatusRuntimeException e) {
                        return e.getStatus().getCode();
                    }
                }));
            }
            go.countDown();
            List<Status.Code> codes = new ArrayList<>();
            for (Future<Status.Code> f : results) {
                codes.add(f.get(1, TimeUnit.MINUTES));
            }
            assertEquals(Map.of(Status.Code.OK, 1L, Status.Code.ALREADY_EXISTS, 19L),
                    codes.stream().collect(Collectors.groupingBy(Function.identity(), Collectors.counting())));
            assertEquals(1, holdCount());
        } finally {
            pool.shutdownNow();
        }
    }
}
