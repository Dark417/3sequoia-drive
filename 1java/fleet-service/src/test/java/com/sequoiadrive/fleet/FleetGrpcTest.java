package com.sequoiadrive.fleet;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.sequoiadrive.fleet.v1.CreateHoldRequest;
import com.sequoiadrive.fleet.v1.FleetServiceGrpc;
import com.sequoiadrive.fleet.v1.GetVehicleRequest;
import com.sequoiadrive.fleet.v1.GetVehicleResponse;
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
