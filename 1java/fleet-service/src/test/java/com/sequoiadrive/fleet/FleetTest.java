package com.sequoiadrive.fleet;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.netflix.graphql.dgs.DgsQueryExecutor;
import jakarta.persistence.EntityManager;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.support.TransactionTemplate;

@SpringBootTest(properties = {FleetTestDb.URL, FleetTestDb.GRPC_PORT, FleetTestDb.SECRET})
class FleetTest {
    static final String VEHICLE = "id make model year vehicleClass seats transmission dailyRateCents"
            + " location { id code name city state }";

    @Autowired DgsQueryExecutor graphql;
    @Autowired JdbcTemplate jdbc;
    @Autowired SeedLoader seedLoader;
    @Autowired TransactionTemplate transaction;
    @Autowired EntityManager em;
    @Autowired ObjectMapper json;

    // The `sql` column of sqlite_master as SQLAlchemy writes it for 2python/fleet_service/models.py
    // (read from a database created by 2python on 2026-12-15; vehicles again on 2026-12-25, P9); only the whitespace is normalised.
    static final Map<String, String> PYTHON_SQL = Map.of(
            "class_rates", "CREATE TABLE class_rates ( location_id INTEGER NOT NULL, vehicle_class VARCHAR NOT NULL,"
                    + " daily_rate_cents INTEGER NOT NULL, PRIMARY KEY (location_id, vehicle_class),"
                    + " FOREIGN KEY(location_id) REFERENCES locations (id) )",
            "locations", "CREATE TABLE locations ( id INTEGER NOT NULL, code VARCHAR NOT NULL, name VARCHAR NOT NULL,"
                    + " city VARCHAR NOT NULL, state VARCHAR NOT NULL, opening_hours VARCHAR,"
                    + " airport_fee_cents INTEGER DEFAULT 0 NOT NULL, PRIMARY KEY (id), UNIQUE (code) )",
            "vehicles", "CREATE TABLE vehicles ( id INTEGER NOT NULL, make VARCHAR NOT NULL, model VARCHAR NOT NULL,"
                    + " year INTEGER NOT NULL, vehicle_class VARCHAR NOT NULL, seats INTEGER NOT NULL,"
                    + " transmission VARCHAR NOT NULL, daily_rate_cents INTEGER NOT NULL, location_id INTEGER NOT NULL,"
                    + " retired_at DATETIME, owner_id VARCHAR, instant_book BOOLEAN DEFAULT 1 NOT NULL, pickup_address VARCHAR,"
                    + " PRIMARY KEY (id), FOREIGN KEY(location_id) REFERENCES locations (id) )",
            "vehicle_holds", "CREATE TABLE vehicle_holds ( id INTEGER NOT NULL, vehicle_id INTEGER NOT NULL,"
                    + " start_at DATETIME NOT NULL, end_at DATETIME NOT NULL, reservation_id VARCHAR NOT NULL,"
                    + " kind VARCHAR DEFAULT 'RESERVATION' NOT NULL, created_at DATETIME, confirmation_code VARCHAR,"
                    + " dropoff_location_id INTEGER, daily_rate_cents INTEGER, airport_fee_cents INTEGER, PRIMARY KEY (id), FOREIGN KEY(vehicle_id) REFERENCES vehicles (id), UNIQUE (reservation_id),"
                    + " FOREIGN KEY(dropoff_location_id) REFERENCES locations (id) )",
            "ix_vehicle_holds_vehicle_id", "CREATE INDEX ix_vehicle_holds_vehicle_id ON vehicle_holds (vehicle_id)");

    @Test
    void schemaEqualsWhatPythonCreates() {
        Map<String, String> got = new java.util.TreeMap<>();
        jdbc.query("select name, sql from sqlite_master where sql is not null",
                rs -> { got.put(rs.getString(1), rs.getString(2).replaceAll("\\s+", " ").trim()); });
        assertEquals(new java.util.TreeMap<>(PYTHON_SQL), got);
    }

    @Test
    void seedMatchesTheContractFileAndLoadsOnce() throws Exception {
        JsonNode seed = json.readTree(Files.readString(Path.of("../../contracts/seed/fleet.json")));
        assertEquals(seed.get("locations").size(), count("locations"));
        assertEquals(seed.get("vehicles").size(), count("vehicles"));
        seedLoader.afterSingletonsInstantiated(); // a second start
        assertEquals(seed.get("locations").size(), count("locations"));
        assertEquals(seed.get("vehicles").size(), count("vehicles"));
        JsonNode first = seed.get("vehicles").get(0);
        Map<String, Object> row = jdbc.queryForMap("select * from vehicles where id = ?", first.get("id").asInt());
        assertEquals(first.get("dailyRateCents").asInt(), row.get("daily_rate_cents"));
        assertEquals(first.get("vehicleClass").asText(), row.get("vehicle_class"));
    }

    @Test
    void vehiclesAreOrderedByIdAndFilteredWithAnd() {
        List<Map<String, Object>> all = graphql.executeAndExtractJsonPath("{ vehicles { id } }", "data.vehicles");
        assertEquals(20, all.size());
        assertEquals("1", all.get(0).get("id"));
        assertEquals("20", all.get(19).get("id"));
        List<Map<String, Object>> plano = graphql.executeAndExtractJsonPath(
                "{ locations { id code } }", "data.locations");
        assertEquals(List.of("AUS", "DAL", "DFW", "PLN"), plano.stream().map(l -> l.get("code")).toList());
        List<Object> suvAtDfw = graphql.executeAndExtractJsonPath(
                "{ vehicles(locationId: \"1\", vehicleClass: SUV) { id } }", "data.vehicles[*].id");
        assertEquals(List.of("3", "4"), suvAtDfw);
        assertEquals(List.of(), graphql.executeAndExtractJsonPath(
                "{ vehicles(locationId: \"3\", vehicleClass: LUXURY) { id } }", "data.vehicles"));
        assertEquals(List.of(), graphql.executeAndExtractJsonPath(
                "{ vehicles(locationId: \"007\") { id } }", "data.vehicles"));
    }

    @Test
    void oneVehicleAndEntities() {
        assertEquals("Camry", graphql.executeAndExtractJsonPath("{ vehicle(id: \"2\") { " + VEHICLE + " } }",
                "data.vehicle.model"));
        for (String bad : List.of("999999", "abc", "-1", "")) {
            assertNull(graphql.executeAndExtractJsonPath("{ vehicle(id: \"" + bad + "\") { id } }", "data.vehicle"), bad);
        }
        List<Object> entities = graphql.executeAndExtractJsonPath(
                "{ _entities(representations: [{__typename: \"Vehicle\", id: \"2\"}, {__typename: \"Vehicle\", id: \"x\"},"
                        + " {__typename: \"Location\", id: \"3\"}, {__typename: \"Location\", id: \"99\"}])"
                        + " { ... on Vehicle { id make } ... on Location { id code } } }", "data._entities");
        assertEquals(List.of(Map.of("id", "2", "make", "Toyota"), Map.of("id", "3", "code", "PLN")),
                entities.stream().filter(java.util.Objects::nonNull).toList());
        assertEquals(4, entities.size());
        assertNull(entities.get(1));
        assertNull(entities.get(3));
    }

    @Test
    void datesGoTogetherAndHoldsHideVehicles() {
        for (String args : List.of("pickupAt: \"2040-05-01T10:00:00Z\"", "returnAt: \"2040-05-01T10:00:00Z\"",
                "pickupAt: \"2040-05-02T10:00:00Z\", returnAt: \"2040-05-01T10:00:00Z\"",
                "pickupAt: \"2040-05-01T10:00:00Z\", returnAt: \"2040-05-01T10:00:00Z\"",
                "pickupAt: \"2040-05-01T10:00:00\", returnAt: \"2040-05-02T10:00:00Z\"")) {
            var result = graphql.execute("{ vehicles(" + args + ") { id } }");
            assertEquals("INVALID_DATES", result.getErrors().get(0).getExtensions().get("code"), args);
        }
        transaction.executeWithoutResult(s -> em.persist(new VehicleHold(1,
                Instant.parse("2040-05-02T10:00:00Z"), Instant.parse("2040-05-04T10:00:00Z"), "res-1", "", null)));
        String free = "{ vehicles(locationId: \"1\", pickupAt: \"%s\", returnAt: \"%s\") { id } }";
        assertEquals(List.of("2", "3", "4", "5", "6"), graphql.executeAndExtractJsonPath(
                free.formatted("2040-05-03T10:00:00Z", "2040-05-05T10:00:00Z"), "data.vehicles[*].id"));
        // back to back is not an overlap, either side
        assertEquals(6, ((List<?>) graphql.executeAndExtractJsonPath(
                free.formatted("2040-05-04T10:00:00Z", "2040-05-06T10:00:00Z"), "data.vehicles")).size());
        assertEquals(6, ((List<?>) graphql.executeAndExtractJsonPath(
                free.formatted("2040-05-01T10:00:00Z", "2040-05-02T10:00:00Z"), "data.vehicles")).size());
        // an offset in the input is converted to UTC: 2040-05-03T12:00+02:00 is 10:00Z, inside the hold
        assertEquals(5, ((List<?>) graphql.executeAndExtractJsonPath(
                free.formatted("2040-05-03T12:00:00+02:00", "2040-05-03T14:00:00+02:00"), "data.vehicles")).size());
    }

    long count(String table) {
        return jdbc.queryForObject("select count(*) from " + table, Long.class);
    }
}
