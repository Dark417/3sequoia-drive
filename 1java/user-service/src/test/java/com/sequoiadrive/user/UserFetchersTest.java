package com.sequoiadrive.user;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.netflix.graphql.dgs.DgsQueryExecutor;
import graphql.ExecutionResult;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.HttpHeaders;
import org.springframework.jdbc.core.JdbcTemplate;

/** register, login and me through DGS, with the rules and error codes of user.graphqls (P4-F3-T2). */
@SpringBootTest(properties = {UserTestProps.DB, UserTestProps.SECRET, UserTestProps.GRPC_PORT})
class UserFetchersTest {
    private static final String REGISTER = "mutation($e: String!, $p: String!) { register(email: $e, password: $p) { token user { id email } } }";
    private static final String LOGIN = "mutation($e: String!, $p: String!) { login(email: $e, password: $p) { token user { id email } } }";
    private static final String PASSWORD = "correct horse battery";

    @Autowired DgsQueryExecutor graphql;
    @Autowired JdbcTemplate jdbc;

    private static String email() {
        return "u-" + UUID.randomUUID().toString().substring(0, 12) + "@example.com";
    }

    private ExecutionResult run(String query, Map<String, Object> variables, String authorization) {
        HttpHeaders headers = new HttpHeaders();
        if (authorization != null) {
            headers.add("Authorization", authorization);
        }
        return graphql.execute(query, variables, null, headers);
    }

    private static String code(ExecutionResult r) {
        assertEquals(1, r.getErrors().size(), r.getErrors().toString());
        return String.valueOf(r.getErrors().get(0).getExtensions().get("code"));
    }

    @SuppressWarnings("unchecked")
    private static Map<String, Object> field(ExecutionResult r, String name) {
        assertTrue(r.getErrors().isEmpty(), r.getErrors().toString());
        return (Map<String, Object>) ((Map<String, Object>) r.getData()).get(name);
    }

    @SuppressWarnings("unchecked")
    private static String userId(Map<String, Object> payload) {
        return (String) ((Map<String, Object>) payload.get("user")).get("id");
    }

    @Test
    void schemaEqualsWhatPythonCreates() {
        Map<String, String> got = new TreeMap<>();
        jdbc.query("select name, sql from sqlite_master where sql is not null and name not like 'sqlite_%'",
                rs -> { got.put(rs.getString(1), rs.getString(2).replaceAll("\\s+", " ").trim()); });
        // sqlite_master.sql as SQLAlchemy writes it for 2python/user_service/models.py; only the whitespace is normalised.
        assertEquals(Map.of("users", "CREATE TABLE users ( id INTEGER NOT NULL, email VARCHAR NOT NULL, password_hash VARCHAR"
                + " NOT NULL, created_at DATETIME NOT NULL, role VARCHAR DEFAULT 'CUSTOMER' NOT NULL, full_name VARCHAR, phone VARCHAR,"
                + " license_number VARCHAR, license_expires_on DATE, PRIMARY KEY (id), UNIQUE (email) )"), got);
    }

    @Test
    void registerSignsInAndMeReturnsTheUser() {
        String email = email();
        Map<String, Object> made = field(run(REGISTER, Map.of("e", "  " + email.toUpperCase() + " ", "p", PASSWORD), null), "register");
        @SuppressWarnings("unchecked")
        Map<String, Object> user = (Map<String, Object>) made.get("user");
        assertEquals(email, user.get("email"));
        assertTrue(((String) user.get("id")).matches("[1-9][0-9]*"));
        Map<String, Object> me = field(run("{ me { id email } }", Map.of(), "Bearer " + made.get("token")), "me");
        assertEquals(user, me);
        assertNull(field(run("{ me { id } }", Map.of(), "Bearer not-a-token"), "me"), "bad token");
        assertNull(field(run("{ me { id } }", Map.of(), null), "me"), "no header");
        Map<String, Object> row = jdbc.queryForMap("select * from users where email = ?", email);
        assertTrue(((String) row.get("password_hash")).startsWith("$argon2id$"));
        assertTrue(((String) row.get("created_at")).matches("\\d{4}-\\d{2}-\\d{2} \\d{2}:\\d{2}:\\d{2}\\.\\d{6}"));
    }

    @Test
    void registerErrorsInOrder() {
        assertEquals("INVALID_EMAIL", code(run(REGISTER, Map.of("e", "not an email", "p", "short"), null)));
        assertEquals("WEAK_PASSWORD", code(run(REGISTER, Map.of("e", email(), "p", "seven77"), null)));
        assertEquals("WEAK_PASSWORD", code(run(REGISTER, Map.of("e", email(), "p", "x".repeat(129)), null)));
        String email = email();
        field(run(REGISTER, Map.of("e", email, "p", PASSWORD), null), "register");
        assertEquals("EMAIL_TAKEN", code(run(REGISTER, Map.of("e", email.toUpperCase(), "p", PASSWORD), null)));
        field(run(REGISTER, Map.of("e", email(), "p", "😀".repeat(8)), null), "register"); // 8 characters
    }

    @Test
    void loginRightWrongAndUnknown() {
        String email = email();
        String id = userId(field(run(REGISTER, Map.of("e", email, "p", PASSWORD), null), "register"));
        assertEquals(id, userId(field(run(LOGIN, Map.of("e", email.toUpperCase(), "p", PASSWORD), null), "login")));
        assertEquals("INVALID_CREDENTIALS", code(run(LOGIN, Map.of("e", email, "p", "wrong password"), null)));
        assertEquals("INVALID_CREDENTIALS", code(run(LOGIN, Map.of("e", email(), "p", PASSWORD), null)));
        assertEquals("INVALID_CREDENTIALS", code(run(LOGIN, Map.of("e", "nope", "p", PASSWORD), null)));
    }

    @Test
    void the11thLoginWithin60SecondsIsRefusedEvenWithTheRightPassword() {
        String email = email();
        field(run(REGISTER, Map.of("e", email, "p", PASSWORD), null), "register");
        for (int i = 0; i < 10; i++) {
            assertEquals("INVALID_CREDENTIALS", code(run(LOGIN, Map.of("e", email, "p", "wrong " + i), null)));
        }
        assertEquals("RATE_LIMITED", code(run(LOGIN, Map.of("e", email, "p", PASSWORD), null)));
        for (int i = 0; i < 12; i++) { // an address that cannot be an account is never limited
            assertEquals("INVALID_CREDENTIALS", code(run(LOGIN, Map.of("e", "not valid", "p", PASSWORD), null)));
        }
    }

    @Test
    @SuppressWarnings("unchecked")
    void userEntityIsResolvedById() {
        String email = email();
        String id = userId(field(run(REGISTER, Map.of("e", email, "p", PASSWORD), null), "register"));
        String q = "query($r: [_Any!]!) { _entities(representations: $r) { ... on User { id role } } }"; // P9: the email is private
        ExecutionResult r = run(q, Map.of("r", List.of(Map.of("__typename", "User", "id", id),
                Map.of("__typename", "User", "id", "999999999"), Map.of("__typename", "User", "id", "007"))), null);
        assertTrue(r.getErrors().isEmpty(), r.getErrors().toString());
        List<Object> got = (List<Object>) ((Map<String, Object>) r.getData()).get("_entities");
        assertEquals(Map.of("id", id, "role", "CUSTOMER"), got.get(0));
        assertNull(got.get(1));
        assertNull(got.get(2));
        assertNotNull(got);
        ExecutionResult anonymous = run("query($r: [_Any!]!) { _entities(representations: $r) { ... on User { email } } }",
                Map.of("r", List.of(Map.of("__typename", "User", "id", id))), null);
        assertTrue(anonymous.getErrors().toString().contains("FORBIDDEN"), "P9: nobody else sees the email");
    }

    @Test
    @SuppressWarnings("unchecked")
    void userEntityTakesAnIntegerIdAsItsDecimalText() { // review PR #2 round 3: 2python does str(id)
        String email = email();
        String id = userId(field(run(REGISTER, Map.of("e", email, "p", PASSWORD), null), "register"));
        String q = "query($r: [_Any!]!) { _entities(representations: $r) { ... on User { id role } } }"; // P9: the email is private
        ExecutionResult r = run(q, Map.of("r", List.of(Map.of("__typename", "User", "id", Long.parseLong(id)),
                Map.of("__typename", "User", "id", Integer.parseInt(id)), Map.of("__typename", "User", "id", 999999999),
                Map.of("__typename", "User", "id", 1.5))), null);
        assertTrue(r.getErrors().isEmpty(), r.getErrors().toString());
        List<Object> got = (List<Object>) ((Map<String, Object>) r.getData()).get("_entities");
        assertEquals(Map.of("id", id, "role", "CUSTOMER"), got.get(0));
        assertEquals(Map.of("id", id, "role", "CUSTOMER"), got.get(1));
        assertNull(got.get(2));
        assertNull(got.get(3));
    }
}
