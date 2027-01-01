package com.sequoiadrive.fleet;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.netflix.graphql.dgs.DgsQueryExecutor;
import com.sequoiadrive.common.BusinessException;
import com.sequoiadrive.fleet.v1.GetVehicleRequest;
import com.sequoiadrive.fleet.v1.GetVehicleResponse;
import graphql.ExecutionResult;
import io.grpc.stub.StreamObserver;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.function.Executable;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;

/**
 * P6: search, and what an Admin changes, below the API (2python: test_schema.py, test_fleet_admin.py, test_grpc_server.py).
 * The API rules are in tests/acceptance/P6.
 */
@SpringBootTest(properties = {FleetTestDb.URL, FleetTestDb.GRPC_PORT, FleetTestDb.SECRET, "test.database-of=FleetAdminTest"})
class FleetAdminTest {
    @Autowired DgsQueryExecutor graphql;
    @Autowired JdbcTemplate jdbc;
    @Autowired SeedLoader seed;
    @Autowired FleetData data;
    @Autowired Catalogue catalogue;
    @Autowired Holds holds;
    @Autowired FleetGrpcService grpc;

    /** Every test starts with the rows of contracts/seed/fleet.json. */
    @BeforeEach
    void freshSeed() {
        for (String table : List.of("vehicle_holds", "class_rates", "vehicles", "locations")) {
            jdbc.update("delete from " + table);
        }
        seed.afterSingletonsInstantiated();
    }

    List<String> ids(String args) {
        return graphql.executeAndExtractJsonPath("{ vehicles(" + args + ") { id } }", "data.vehicles[*].id");
    }

    @ParameterizedTest
    @CsvSource(delimiter = '|', value = {
        "minSeats: 7|4 6 18 20",
        "minSeats: 7, sort: PRICE_ASC|18 6 20 4",
        "minSeats: 7, sort: PRICE_DESC|4 20 6 18",
        "transmission: MANUAL|11",
        "vehicleClass: LUXURY, transmission: AUTOMATIC, sort: PRICE_ASC|10 5",
        "locationId: \"1\", minSeats: 6, vehicleClass: SUV|4",
        "minSeats: null, transmission: null, sort: null, locationId: \"1\"|1 2 3 4 5 6",
    })
    void seatsTransmissionAndSort(String args, String expected) {
        assertEquals(expected, String.join(" ", ids(args)));
    }

    @Test
    void theSamePriceIsOrderedByIdBothWays() {
        jdbc.update("update vehicles set daily_rate_cents = 100 where id in (2, 9, 14)");
        assertEquals(List.of("2", "9", "14"), ids("sort: PRICE_ASC").subList(0, 3));
        assertEquals(List.of("2", "9", "14"), ids("sort: PRICE_DESC").subList(17, 20));
    }

    // --- vehicles ---

    static final Instant NOW = Instant.parse("2030-06-01T10:00:00Z");
    static final Map<String, Object> CAMRY = Map.of("make", " Toyota ", "model", "Camry", "year", 2024, "seats", 5, "dailyRateCents", 5200,
            "vehicleClass", "SUV", "transmission", "MANUAL", "locationId", "4");

    static Instant day(int n) {
        return NOW.plus(n, ChronoUnit.DAYS);
    }

    static Catalogue.VehicleValues camry(String field, Object value) {
        Map<String, Object> input = new HashMap<>(CAMRY);
        input.put(field, value);
        return Catalogue.VehicleValues.of(input);
    }

    static String codeOf(Executable call) {
        return assertThrows(BusinessException.class, call).getCode();
    }

    @Test
    void aNewVehicleGetsTheNextId() {
        assertEquals("21", catalogue.addVehicle(camry("seats", 5)));
        Vehicle row = data.vehicle("21");
        assertEquals("Toyota SUV MANUAL 4 null", row.getMake() + " " + row.getVehicleClass() + " " + row.getTransmission() + " "
                + row.getLocation().getId() + " " + row.getRetiredAt());
        assertEquals("INVALID_VEHICLE", codeOf(() -> catalogue.addVehicle(camry("locationId", "99"))));
    }

    @ParameterizedTest
    @CsvSource({"year, 1989, 1990", "year, 2101, 2100", "seats, 0, 1", "seats, 16, 15", "dailyRateCents, 99, 100",
        "dailyRateCents, 1000001, 1000000"})
    void theNumbersHaveLimits(String field, int bad, int good) {
        assertEquals("INVALID_VEHICLE", codeOf(() -> camry(field, bad)));
        camry(field, good);
    }

    @Test
    void onlyAReservationThatIsNotOverFixesClassAndLocation() {
        holds.create(2, day(-3), NOW, "over", "", "", null, null);
        holds.create(2, NOW, day(1), "running", "", "", null, null);
        assertEquals("VEHICLE_HAS_BOOKINGS", codeOf(() -> catalogue.updateVehicle("2", camry("seats", 5), NOW)));
        assertEquals("VEHICLE_NOT_FOUND", codeOf(() -> catalogue.updateVehicle("999", camry("locationId", "99"), NOW)));
        assertEquals("INVALID_VEHICLE", codeOf(() -> catalogue.updateVehicle("2", camry("locationId", "99"), NOW)));
        assertEquals(1, data.vehicle("2").getLocation().getId());
        holds.release("running");
        catalogue.updateVehicle("2", camry("seats", 5), NOW);
        assertEquals("SUV", data.vehicle("2").getVehicleClass());
        assertEquals(4, data.vehicle("2").getLocation().getId());
    }

    @Test
    void aRetiredVehicleTakesNoNewHoldButARetryIsAnswered() {
        holds.create(1, NOW, day(1), "r1", "", "", null, null);
        catalogue.setRetired("1", NOW);
        holds.create(1, NOW, day(1), "r1", "", "", null, null); // booking repeats a call whose answer was lost
        assertThrows(Holds.NotAllowedException.class, () -> holds.create(1, day(1), day(2), "r2", "", "", null, null));
        catalogue.setRetired("1", day(1));
        assertEquals(NOW, data.vehicle("1").getRetiredAt(), "the first time is kept");
        assertEquals(19, data.vehicles(null, null, null, null, null, null, null).size());
        assertEquals(20, data.allVehicles().size());
        catalogue.setRetired("1", null);
        holds.create(1, day(1), day(2), "r2", "", "", null, null);
    }

    // --- locations ---

    static Catalogue.LocationValues waco(String code, String name, String hours) {
        Map<String, Object> input = new HashMap<>(Map.of("code", code, "name", name, "city", "Waco", "state", "TX"));
        input.put("openingHours", hours);
        return Catalogue.LocationValues.of(input);
    }

    @Test
    void aLocationCodeThatIsTakenChangesNothing() {
        assertEquals(5, catalogue.saveLocation(null, waco("ACT", "Waco", null)).getId());
        assertEquals("LOCATION_CODE_TAKEN", codeOf(() -> catalogue.saveLocation(null, waco("ACT", "Waco", null))));
        assertEquals("LOCATION_CODE_TAKEN", codeOf(() -> catalogue.saveLocation("5", waco("DFW", "X", null))));
        assertEquals("LOCATION_NOT_FOUND", codeOf(() -> catalogue.saveLocation("6", waco("ACT", "Waco", null))));
        assertEquals("Waco", data.location("5").getName());
        assertEquals(5, data.locations().size());
        catalogue.saveLocation("5", waco("ACT", "Waco", " Daily "));
        assertEquals("Daily", data.location("5").getOpeningHours(), "its own code is no conflict");
        catalogue.saveLocation("5", waco("ACT", "Waco", null));
        assertEquals(null, data.location("5").getOpeningHours());
    }

    @ParameterizedTest
    @CsvSource({"A, x, x", "ABCDEFGHI, x, x", "abc, x, x", "AB , '', x", "' AB', x, x", "AB, x, ''", "AB, x, 'a\tb'"})
    void aLocationKeepsItsRules(String code, String name, String hours) {
        assertEquals("INVALID_LOCATION", codeOf(() -> waco(code, name, hours)));
    }

    // --- class rates: one place computes the price (card D3). Vehicles 3 and 4 are the SUVs of location 1 ---

    /** What GraphQL shows and what gRPC GetVehicle answers; the test fails when they differ. */
    int rate(String vehicleId) {
        int shown = graphql.executeAndExtractJsonPath("{ vehicle(id: \"" + vehicleId + "\") { dailyRateCents } }", "data.vehicle.dailyRateCents");
        GetVehicleResponse[] reply = new GetVehicleResponse[1];
        grpc.getVehicle(GetVehicleRequest.newBuilder().setVehicleId(vehicleId).build(), new StreamObserver<>() {
            @Override
            public void onNext(GetVehicleResponse value) {
                reply[0] = value;
            }

            @Override
            public void onError(Throwable t) {
                throw new AssertionError(t);
            }

            @Override
            public void onCompleted() {}
        });
        assertEquals(shown, reply[0].getDailyRateCents());
        return shown;
    }

    @Test
    void theClassRateGoesBeforeTheOwnRateEverywhere() {
        catalogue.setRate("1", "SUV", 7000);
        assertEquals(List.of(7000, 7000, 5200, 7200), List.of(rate("3"), rate("4"), rate("2"), rate("9")));
        assertEquals(11500, data.vehicle("4").getOwnDailyRateCents());
        catalogue.setRate("1", "SUV", 100);
        assertEquals(100, rate("4"));
        assertEquals(List.of("3", "4"), ids("sort: PRICE_ASC").subList(0, 2), "the sort uses it too");
        assertEquals("INVALID_RATE", codeOf(() -> catalogue.setRate("999", "SUV", 99)));
        assertEquals("LOCATION_NOT_FOUND", codeOf(() -> catalogue.setRate("999", "SUV", 100)));
        catalogue.setRate("1", "ECONOMY", 200);
        catalogue.setRate("4", "TRUCK", 300);
        assertEquals(List.of("AUS", "DFW", "DFW"), data.classRates().stream().map(r -> r.getLocation().getCode()).toList());
        assertEquals(List.of("TRUCK", "ECONOMY", "SUV"), data.classRates().stream().map(ClassRate::getVehicleClass).toList());
        assertEquals(List.of(true, false), List.of(catalogue.clearRate("1", "SUV"), catalogue.clearRate("1", "SUV")));
        assertEquals(11500, rate("4"));
    }

    // --- maintenance ---

    /** Review PR #13, finding 1: SQLite gives the highest row id out again. */
    @Test
    void theIdOfAnEndedMaintenanceNeverEndsAnother() {
        long old = holds.addMaintenance(1, NOW, day(1));
        assertEquals(true, holds.endMaintenance(old));
        long now = holds.addMaintenance(1, NOW, day(1));
        assertEquals(List.of(false, false, false, false), List.of(holds.endMaintenance(old), holds.endMaintenance(0), holds.endMaintenance(1L << 60),
                holds.endMaintenance(Long.MAX_VALUE)));
        assertThrows(Holds.HoldOverlapException.class, () -> holds.create(1, NOW, day(1), "r1", "", "", null, null));
        assertEquals(true, holds.endMaintenance(now));
    }

    @Test
    void maintenanceIsAHoldThatOnlyEndMaintenanceRemoves() {
        long m = holds.addMaintenance(1, NOW, day(1));
        assertThrows(Holds.HoldOverlapException.class, () -> holds.create(1, NOW, day(1), "r1", "", "", null, null));
        holds.release(jdbc.queryForObject("select reservation_id from vehicle_holds", String.class));
        assertThrows(Holds.HoldOverlapException.class, () -> holds.create(1, NOW, day(1), "r1", "", "", null, null));
        assertEquals(List.of(String.valueOf(m)), data.maintenance(day(1).minusSeconds(1)).stream().map(FleetData.Maintenance::id).toList());
        assertEquals(List.of(), data.maintenance(day(1)), "it is over");
        assertEquals(List.of(true, false), List.of(holds.endMaintenance(m), holds.endMaintenance(m)));
        holds.create(1, NOW, day(1), "r1", "", "", null, null);
        long booked = jdbc.queryForObject("select id from vehicle_holds where reservation_id = 'r1'", Long.class);
        assertEquals(false, holds.endMaintenance(booked), "a reservation's hold is not maintenance");
        assertThrows(Holds.VehicleNotFoundException.class, () -> holds.addMaintenance(999, NOW, day(1)));
    }

    /** Vehicle 1 is a COMPACT at location 1; 12 is a COMPACT at 3, and 2 a MIDSIZE at 1. */
    @Test
    void aHoldReplacesOnlyOneOfTheSameClassAndLocation() {
        holds.create(1, NOW, day(2), "r1", "", "", null, null);
        assertThrows(Holds.HoldOverlapException.class, () -> holds.create(1, day(1), day(4), "r1#x", "", "", null, null));
        holds.create(1, day(1), day(4), "r1#x", "", "r1", null, null); // both, until the caller releases the old one
        assertThrows(Holds.HoldOverlapException.class, () -> holds.create(1, day(1), day(2), "r1#y", "", "r1", null, null), "only its own is no overlap");
        for (long other : new long[] {2, 12}) {
            assertThrows(Holds.NotAllowedException.class, () -> holds.create(other, NOW, day(1), "r1#y", "", "r1", null, null));
        }
        assertThrows(Holds.NotAllowedException.class, () -> holds.create(1, day(5), day(6), "r1#y", "", "no such hold", null, null));
        jdbc.update("update vehicle_holds set kind = 'MAINTENANCE' where reservation_id = 'r1'");
        assertThrows(Holds.NotAllowedException.class, () -> holds.create(1, day(5), day(6), "r1#y", "", "r1", null, null), "maintenance is never replaced");
    }

    @Test
    void theConflictListsTheCodesByStartAndTheKeyOfAnOldHold() {
        holds.create(1, day(4), day(5), "late", "SQ-LATE", "", null, null);
        holds.create(1, NOW, day(1), "early", "SQ-FIRST", "", null, null);
        holds.create(1, NOW, day(1), "early", "SQ-AGAIN", "", null, null); // drawn again by booking
        holds.create(1, NOW, day(1), "early", "", "", null, null); // a retry from before P6 keeps it
        holds.create(1, day(2), day(3), "from-before-p6", "", "", null, null);
        assertEquals(List.of("SQ-AGAIN", "from-before-p6", "SQ-LATE"),
                assertThrows(Holds.MaintenanceConflictException.class, () -> holds.addMaintenance(1, NOW, day(9))).codes);
        holds.addMaintenance(1, day(1), day(2)); // touching is no conflict
        assertEquals(List.of(), assertThrows(Holds.MaintenanceConflictException.class, () -> holds.addMaintenance(1, day(1), day(2))).codes);
        ExecutionResult r = FleetBaseTest.ask(graphql, "mutation { addMaintenance(vehicleId: \"1\", startAt: \"2030-06-01T10:00:00Z\","
                + " endAt: \"2030-06-02T10:00:00Z\") { id } }", "ADMIN");
        assertEquals(Map.of("code", "MAINTENANCE_CONFLICT", "confirmationCodes", List.of("SQ-AGAIN")), r.getErrors().get(0).getExtensions());
    }

    // --- P7: one-way rentals and the airport fee ---

    private void oneWay(int first, int last, String key, Long to) {
        holds.create(1, day(first), day(last), key, "", "", null, to);
    }

    @Test
    void nothingAfterAOneWayHoldUntilTheVehicleHasMoved() {
        oneWay(4, 6, "r1", 2L);
        oneWay(4, 6, "r1", 2L); // the same again: no change
        assertThrows(Holds.HoldOverlapException.class, () -> oneWay(6, 7, "r2", null));
        assertThrows(Holds.HoldOverlapException.class, () -> oneWay(100, 101, "r2", null));
        assertThrows(Holds.HoldOverlapException.class, () -> oneWay(2, 3, "r2", 2L));
        assertThrows(Holds.MaintenanceConflictException.class, () -> holds.addMaintenance(1, day(50), day(51)));
        assertThrows(Holds.UnknownDropoffException.class, () -> oneWay(0, 1, "r2", 99L));
        assertThrows(Holds.NotAllowedException.class, () -> holds.create(1, day(0), day(1), "r2", "", "", 2L, null), "it is at location 1");
        oneWay(2, 4, "before", 1L); // its own location: not one-way
        holds.moveVehicle("r1");
        holds.moveVehicle("r1");
        holds.moveVehicle("nobody");
        oneWay(6, 7, "r2", null);
        assertEquals(2L, data.vehicle("1").getLocation().getId());
        assertThrows(Holds.HoldOverlapException.class, () -> oneWay(5, 6, "r3", null), "the hold itself is still there");
    }

    /**
     * PR #15 round 2 finding 2: an Admin cannot move a host vehicle to a branch, nor a company vehicle to a host's place. Retiring a
     * host vehicle stays an Admin's right (fleet.graphqls).
     */
    @Test
    void theCompanyFleetOperationsLeaveHostVehiclesAndTheirPlacesAlone() {
        String host = catalogue.listHostVehicle("7", camry("vehicleClass", "COMPACT"), new Catalogue.HostPlace("Plano", "TX", "1200 Main St"), true);
        String place = String.valueOf(data.vehicle(host).getLocation().getId());
        assertEquals("VEHICLE_NOT_FOUND", codeOf(() -> catalogue.updateVehicle(host, camry("locationId", "1"), NOW)));
        assertEquals("INVALID_VEHICLE", codeOf(() -> catalogue.updateVehicle("2", camry("locationId", place), NOW)));
        assertEquals("INVALID_VEHICLE", codeOf(() -> catalogue.addVehicle(camry("locationId", place))));
        assertEquals(List.of(Long.valueOf(place), 1L), List.of(data.vehicle(host).getLocation().getId(), data.vehicle("2").getLocation().getId()));
        catalogue.setRetired(host, NOW);
    }

    /** PR #15 round 2 finding 1: a host's pick-up point (code "H-<id>") is not a branch, so no one-way rental ends there. */
    @Test
    void aPrivatePickUpPointIsNoDropOff() {
        jdbc.update("insert into locations (id, code, name, city, state, airport_fee_cents) values (77, 'H-77', 'Plano', 'Plano', 'TX', 0)");
        assertThrows(Holds.UnknownDropoffException.class, () -> oneWay(0, 1, "r1", 77L));
        assertThrows(Holds.UnknownDropoffException.class, () -> data.oneWayTo(1, 77L)); // the class offer and hold ask it first
        assertEquals(io.grpc.Status.Code.NOT_FOUND, locationAnswer("77"));
        assertEquals(io.grpc.Status.Code.OK, locationAnswer("2")); // a branch is there
    }

    private io.grpc.Status.Code locationAnswer(String locationId) {
        io.grpc.Status.Code[] code = {null};
        grpc.getLocation(com.sequoiadrive.fleet.v1.GetLocationRequest.newBuilder().setLocationId(locationId).build(), new StreamObserver<>() {
            @Override
            public void onNext(com.sequoiadrive.fleet.v1.GetLocationResponse value) {
                code[0] = io.grpc.Status.Code.OK;
            }

            @Override
            public void onError(Throwable t) {
                code[0] = io.grpc.Status.fromThrowable(t).getCode();
            }

            @Override
            public void onCompleted() {}
        });
        return code[0];
    }

    @Test
    void aClassOfferForOneWaySkipsVehiclesThatAreNeededLater() { // the MIDSIZE at location 1 is vehicle 2
        holds.create(2, day(8), day(9), "later", "", "", null, null);
        assertEquals(2, data.classOffer(1, "MIDSIZE", day(0), day(1), null).orElseThrow().vehicleId());
        assertTrue(data.classOffer(1, "MIDSIZE", day(0), day(1), 2L).isEmpty());
    }
}
