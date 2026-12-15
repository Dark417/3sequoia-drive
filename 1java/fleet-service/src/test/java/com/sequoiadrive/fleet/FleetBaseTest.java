package com.sequoiadrive.fleet;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.netflix.graphql.dgs.DgsQueryExecutor;
import com.sequoiadrive.common.Tokens;
import graphql.ExecutionResult;
import graphql.schema.GraphQLFieldDefinition;
import graphql.schema.GraphQLSchema;
import graphql.schema.GraphQLTypeUtil;
import java.nio.file.Path;
import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.stream.Collectors;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.builder.SpringApplicationBuilder;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.graphql.execution.GraphQlSource;
import org.springframework.http.HttpHeaders;
import org.springframework.jdbc.core.JdbcTemplate;
import org.sqlite.SQLiteDataSource;

/** P6-F0: who may call the Admin operations, and a fleet database from before P6 (2python: test_fleet_base.py). */
@SpringBootTest(properties = {FleetTestDb.URL, FleetTestDb.GRPC_PORT, FleetTestDb.SECRET, "test.database-of=FleetBaseTest"})
class FleetBaseTest {
    static final String SECRET = FleetTestDb.SECRET.substring("JWT_SECRET=".length());

    @Autowired DgsQueryExecutor graphql;
    @Autowired GraphQlSource source;

    /** With a token of that role, or with no Authorization header when it is null. */
    static ExecutionResult ask(DgsQueryExecutor graphql, String query, String role) {
        HttpHeaders headers = new HttpHeaders();
        if (role != null) {
            headers.add("Authorization", "Bearer " + new Tokens(SECRET).issue("7", role, Instant.now()));
        }
        return graphql.execute(query, Map.of(), null, headers);
    }

    static Object code(ExecutionResult r) {
        Map<String, Object> extensions = r.getErrors().isEmpty() ? null : r.getErrors().get(0).getExtensions();
        return extensions == null ? null : extensions.get("code");
    }

    /** Every operation the contract marks "Admin only", called by each role. */
    @Test
    void everyAdminOperationChecksTheRoleFirst() {
        Map<String, String> values = Map.of("ID!", "\"999\"", "VehicleClass!", "SUV", "Int!", "5000", "DateTime!", "\"2040-01-01T00:00:00Z\"",
                "VehicleInput!", "{make: \"a\", model: \"b\", year: 2000, vehicleClass: SUV, seats: 4, transmission: MANUAL, dailyRateCents: 5000, locationId: \"1\"}",
                "LocationInput!", "{code: \"A\", name: \"a\", city: \"b\", state: \"TX\"}");
        GraphQLSchema schema = source.schema();
        int seen = 0;
        for (var type : List.of(schema.getQueryType(), schema.getMutationType())) {
            for (GraphQLFieldDefinition field : type.getFieldDefinitions()) {
                if (field.getDescription() == null || !field.getDescription().startsWith("Admin only")) {
                    continue;
                }
                String args = field.getArguments().stream()
                        .map(a -> a.getName() + ": " + values.get(GraphQLTypeUtil.simplePrint(a.getType()))).collect(Collectors.joining(", "));
                String leaf = GraphQLTypeUtil.simplePrint(field.getType()).equals("Boolean!") ? "" : " { __typename }";
                String query = (type == schema.getQueryType() ? "query" : "mutation") + " { " + field.getName()
                        + (args.isEmpty() ? "" : "(" + args + ")") + leaf + " }";
                assertEquals("UNAUTHENTICATED", code(ask(graphql, query, null)), query);
                assertEquals("FORBIDDEN", code(ask(graphql, query, "CUSTOMER")), query);
                assertEquals("FORBIDDEN", code(ask(graphql, query, "STAFF")), query);
                Object admin = code(ask(graphql, query, "ADMIN"));
                assertTrue(!"UNAUTHENTICATED".equals(admin) && !"FORBIDDEN".equals(admin), query);
                seen++;
            }
        }
        assertEquals(13, seen);
        assertEquals(null, code(ask(graphql, "{ vehicles { id } }", null)));
    }

    @Test
    void aDatabaseFromBeforeP6StartsAndKeepsItsRows(@TempDir Path dir) {
        String url = "jdbc:sqlite:" + dir.resolve("fleet.db");
        SQLiteDataSource old = new SQLiteDataSource();
        old.setUrl(url);
        JdbcTemplate db = new JdbcTemplate(old);
        for (String sql : List.of(
                "CREATE TABLE locations (id INTEGER NOT NULL, code VARCHAR NOT NULL, name VARCHAR NOT NULL, city VARCHAR NOT NULL,"
                        + " state VARCHAR NOT NULL, PRIMARY KEY (id), UNIQUE (code))",
                "CREATE TABLE vehicles (id INTEGER NOT NULL, make VARCHAR NOT NULL, model VARCHAR NOT NULL, year INTEGER NOT NULL,"
                        + " vehicle_class VARCHAR NOT NULL, seats INTEGER NOT NULL, transmission VARCHAR NOT NULL, daily_rate_cents INTEGER NOT NULL,"
                        + " location_id INTEGER NOT NULL, PRIMARY KEY (id), FOREIGN KEY(location_id) REFERENCES locations (id))",
                "CREATE TABLE vehicle_holds (id INTEGER NOT NULL, vehicle_id INTEGER NOT NULL, start_at DATETIME NOT NULL, end_at DATETIME NOT NULL,"
                        + " reservation_id VARCHAR NOT NULL, PRIMARY KEY (id), FOREIGN KEY(vehicle_id) REFERENCES vehicles (id), UNIQUE (reservation_id))",
                "INSERT INTO locations VALUES (1, 'OLD', 'Old Branch', 'Waco', 'TX')",
                "INSERT INTO vehicles VALUES (1, 'Ford', 'T', 2020, 'TRUCK', 2, 'MANUAL', 5000, 1)",
                "INSERT INTO vehicle_holds VALUES (1, 1, '2040-01-01 00:00:00.000000', '2040-01-03 00:00:00.000000', 'r-old')")) {
            db.execute(sql);
        }
        String query = "{ vehicles { id dailyRateCents ownDailyRateCents retiredAt location { code openingHours } }"
                + " taken: vehicles(pickupAt: \"2040-01-02T00:00:00Z\", returnAt: \"2040-01-04T00:00:00Z\") { id } }";
        for (int start = 0; start < 2; start++) { // a second start changes nothing
            try (var context = new SpringApplicationBuilder(FleetApplication.class)
                    .run("--server.port=0", "--fleet.grpc.port=0", "--" + FleetTestDb.SECRET, "--spring.datasource.url=" + url)) {
                ExecutionResult r = ask(context.getBean(DgsQueryExecutor.class), query, null);
                assertEquals("{vehicles=[{id=1, dailyRateCents=5000, ownDailyRateCents=5000, retiredAt=null,"
                        + " location={code=OLD, openingHours=null}}], taken=[]}", r.getData().toString());
            }
        }
        Map<String, Object> hold = db.queryForMap("SELECT kind, created_at, confirmation_code FROM vehicle_holds");
        assertEquals("{kind=RESERVATION, created_at=null, confirmation_code=null}", hold.toString());
        assertEquals(0, db.queryForObject("SELECT count(*) FROM class_rates", Integer.class));
    }

    @Test
    void noSecretNoStart(@TempDir Path dir) {
        Exception e = assertThrows(Exception.class, () -> new SpringApplicationBuilder(FleetApplication.class).run("--server.port=0",
                "--fleet.grpc.port=0", "--JWT_SECRET=", "--spring.datasource.url=jdbc:sqlite:" + dir.resolve("x.db")).close());
        Throwable cause = e;
        while (cause.getCause() != null) {
            cause = cause.getCause();
        }
        assertTrue(cause.getMessage().startsWith("JWT_SECRET must be set"), cause.toString());
    }
}
