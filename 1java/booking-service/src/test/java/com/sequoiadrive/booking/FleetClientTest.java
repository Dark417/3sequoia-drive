package com.sequoiadrive.booking;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import io.grpc.Status;
import java.time.Duration;
import java.time.Instant;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.function.Executable;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;

/** The status table of FleetClient (same as 2python's fleet_client.py) and its deadline, against FakeFleet. */
class FleetClientTest {
    static final Instant START = Instant.parse("2030-06-01T10:00:00Z");
    static final Instant END = Instant.parse("2030-06-04T10:00:00Z");

    static FakeFleet fake;
    static FleetClient client;

    @BeforeAll
    static void start() {
        fake = new FakeFleet();
        client = new FleetClient(fake.target(), Duration.ofMillis(300));
    }

    @AfterAll
    static void stop() throws Exception {
        client.destroy();
        fake.stop();
    }

    @BeforeEach
    void reset() {
        fake.reset();
    }

    @Test
    void happyPath() {
        assertEquals(new FleetClient.Offer("1", 5000, "1", 0), client.getVehicle("1"));
        client.createHold("1", START, END, "r1");
        assertEquals(new FakeFleet.Hold("1", START, END, "r1"), fake.holds().get(0));
        client.releaseHold("r1");
        assertTrue(fake.holds().isEmpty());
    }

    @ParameterizedTest
    @CsvSource({"999999", "abc", "''"})
    void unknownOrMalformedVehicleIsNotFound(String id) {
        assertThrows(FleetClient.VehicleNotFoundException.class, () -> client.getVehicle(id));
    }

    @Test
    void overlapIsUnavailableAndUnknownVehicleIsNotFound() {
        client.createHold("1", START, END, "r1");
        assertThrows(FleetClient.VehicleUnavailableException.class,
                () -> client.createHold("1", START.plusSeconds(3600), END, "r2"));
        assertThrows(FleetClient.VehicleNotFoundException.class, () -> client.createHold("999", START, END, "r3"));
    }

    @Test
    void aRetiredVehicleIsUnavailableToo() { // P6
        fake.fail.put("CreateHold", Status.FAILED_PRECONDITION);
        assertThrows(FleetClient.HoldNotAllowedException.class, () -> client.createHold("1", START, END, "r1"));
        assertTrue(FleetClient.VehicleUnavailableException.class.isAssignableFrom(FleetClient.HoldNotAllowedException.class));
    }

    static void assertFleetError(Executable call, boolean unreachable, String message) {
        FleetClient.FleetException e = assertThrows(FleetClient.FleetException.class, call);
        assertEquals(unreachable, e.isUnreachable());
        assertEquals(message, e.getMessage());
    }

    @ParameterizedTest
    @CsvSource({"UNAVAILABLE, true", "DEADLINE_EXCEEDED, true", "INTERNAL, false", "PERMISSION_DENIED, false"})
    void otherStatusesAreFleetErrors(Status.Code code, boolean unreachable) {
        fake.fail.put("GetVehicle", Status.fromCode(code));
        fake.fail.put("CreateHold", Status.fromCode(code));
        fake.fail.put("ReleaseHold", Status.fromCode(code));
        assertFleetError(() -> client.getVehicle("1"), unreachable, "GetVehicle failed: " + code.name());
        assertFleetError(() -> client.createHold("1", START, END, "r1"), unreachable, "CreateHold failed: " + code.name());
        assertFleetError(() -> client.releaseHold("r1"), unreachable, "ReleaseHold failed: " + code.name());
    }

    @Test
    void invalidArgumentOnCreateHoldIsAnUnknownVehicle() { // P6: a malformed id, given by Staff for a swap
        fake.fail.put("CreateHold", Status.INVALID_ARGUMENT);
        assertThrows(FleetClient.VehicleNotFoundException.class, () -> client.createHold("1", START, END, "r1"));
    }

    @Test
    void byClassNotFoundAndInvalidArgumentAreUnavailable() { // P6
        io.grpc.Deadline soon = io.grpc.Deadline.after(60, java.util.concurrent.TimeUnit.SECONDS);
        assertEquals(new FleetClient.Offer("1", 5000, "1", 0), client.getClassOffer("1", "SUV", START, END, ""));
        assertEquals(new FleetClient.Offer("1", 5000, "1", 0), client.createClassHold("1", "SUV", START, END, "c1", "SQ-C", "", soon));
        for (Status status : new Status[] {Status.NOT_FOUND, Status.INVALID_ARGUMENT}) {
            fake.fail.put("GetClassOffer", status);
            fake.fail.put("CreateClassHold", status);
            assertThrows(FleetClient.ClassUnavailableException.class, () -> client.getClassOffer("1", "SUV", START, END, ""));
            assertThrows(FleetClient.ClassUnavailableException.class, () -> client.createClassHold("1", "SUV", START, END, "c2", "", "", soon));
        }
        fake.fail.put("GetClassOffer", Status.INTERNAL);
        fake.fail.put("CreateClassHold", Status.UNAVAILABLE);
        assertFleetError(() -> client.getClassOffer("1", "SUV", START, END, ""), false, "GetClassOffer failed: INTERNAL");
        assertFleetError(() -> client.createClassHold("1", "SUV", START, END, "c2", "", "", soon), true, "CreateClassHold failed: UNAVAILABLE");
    }

    @Test
    void slowFleetHitsTheDeadline() {
        fake.delayMillis = 1500;
        long t0 = System.nanoTime();
        assertFleetError(() -> client.getVehicle("1"), true, "GetVehicle failed: DEADLINE_EXCEEDED");
        long ms = (System.nanoTime() - t0) / 1_000_000;
        assertTrue(ms < 1200, "took " + ms + " ms");
    }

    @Test
    void nothingListeningIsUnreachable() throws Exception {
        FleetClient dead = new FleetClient("127.0.0.1:1", Duration.ofSeconds(5));
        try {
            assertFleetError(() -> dead.getVehicle("1"), true, "GetVehicle failed: UNAVAILABLE");
        } finally {
            dead.destroy();
        }
        assertFalse(FleetClient.TIMEOUT.isZero());
        assertEquals(Duration.ofSeconds(10), FleetClient.TIMEOUT);
    }
}
