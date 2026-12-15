package com.sequoiadrive.fleet;

import static org.junit.jupiter.api.Assertions.assertEquals;

import com.netflix.graphql.dgs.DgsQueryExecutor;
import java.util.List;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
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
}
