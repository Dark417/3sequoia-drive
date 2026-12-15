package com.sequoiadrive.user;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.Mockito.doAnswer;

import com.netflix.graphql.dgs.DgsQueryExecutor;
import com.sequoiadrive.common.SqliteColumns;
import com.sequoiadrive.common.Tokens;
import graphql.ExecutionResult;
import io.jsonwebtoken.Jwts;
import io.jsonwebtoken.security.Keys;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.sql.DriverManager;
import java.sql.SQLException;
import java.time.Instant;
import java.util.Date;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.HttpHeaders;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.bean.override.mockito.MockitoSpyBean;
import org.sqlite.SQLiteDataSource;
import org.sqlite.SQLiteErrorCode;

/** P5-F2-T3: the same cases as 2python's test_user_profile.py and the role tests of test_auth.py. */
@SpringBootTest(properties = {UserTestProps.DB, UserTestProps.SECRET, UserTestProps.GRPC_PORT})
class UserProfileTest {
    private static final String SECRET = UserTestProps.SECRET.substring("JWT_SECRET=".length());
    private static final String UPDATE = "mutation($i: ProfileInput!) { updateProfile(input: $i) { id profile { fullName phone licenseNumber licenseExpiresOn } } }";
    private static final Map<String, Object> JANE = Map.of("fullName", "Jane", "phone", "555", "licenseNumber", "TX-1", "licenseExpiresOn", "2031-02-28");

    @Autowired DgsQueryExecutor graphql;
    @Autowired JdbcTemplate jdbc;
    @Autowired Tokens tokens;
    @Autowired UserStartup startup;
    @MockitoSpyBean Users users;

    private ExecutionResult run(String query, Map<String, Object> variables, String token) {
        HttpHeaders headers = new HttpHeaders();
        if (token != null) {
            headers.add("Authorization", "Bearer " + token);
        }
        return graphql.execute(query, variables, null, headers);
    }

    @SuppressWarnings("unchecked")
    private static <T> T at(ExecutionResult r, String... path) {
        assertTrue(r.getErrors().isEmpty(), r.getErrors().toString());
        Object v = r.getData();
        for (String p : path) {
            v = ((Map<String, Object>) v).get(p);
        }
        return (T) v;
    }

    private static String code(ExecutionResult r) {
        return String.valueOf(r.getErrors().get(0).getExtensions().get("code"));
    }

    private ExecutionResult sign(String operation, String email) {
        return run("mutation($e: String!) { " + operation + "(email: $e, password: \"longenough\") { token user { id profile { phone } } } }", Map.of("e", email), null);
    }

    private static String email() {
        return "p-" + UUID.randomUUID().toString().substring(0, 12) + "@example.com";
    }

    private String roleInToken(ExecutionResult r, String operation) {
        return tokens.identity(at(r, operation, "token"), Instant.now()).role();
    }

    @Test
    void textIsTrimmedOfSpacesOnlyAndCountedInCodePoints() {
        assertEquals("a b", ProfileRules.cleanText("  a b ", 10));
        assertEquals("😀".repeat(5), ProfileRules.cleanText("😀".repeat(5), 5));
        assertEquals("\u00a0a", ProfileRules.cleanText("\u00a0a", 5));
        for (String bad : List.of("", "   ", "abcdef", "a\tb", "a\u007f", "a\u0085", "a\ud800")) {
            assertThrows(IllegalArgumentException.class, () -> ProfileRules.cleanText(bad, 5), bad);
        }
    }

    @Test
    void datesAreExactlyIsoAndReal() {
        for (String good : List.of("2032-02-29", "1900-01-01", "9999-12-31")) {
            assertEquals(good, ProfileRules.checkDate(good));
        }
        for (String bad : List.of("", "2031-02-29", "20310201", "2031-2-1", "2031-W05-1", "1899-12-31", "0000-01-01", " 2031-02-01", "2031-02-01\n", "٢٠٣١-02-01")) {
            assertThrows(IllegalArgumentException.class, () -> ProfileRules.checkDate(bad), bad);
        }
    }

    /** Review PR #12 (2026-12-15), finding 4: another tab saves as soon as it can. */
    @Test
    void updateAnswersWhatItWroteEvenWhenAnotherSaveFollowsAtOnce() {
        String email = "w" + email();
        ExecutionResult made = sign("register", email);
        String file = jdbc.queryForObject("select file from pragma_database_list where name = 'main'", String.class);
        doAnswer(read -> { // just before this request reads its answer
            try (var other = DriverManager.getConnection("jdbc:sqlite:" + file + "?busy_timeout=100");
                    var save = other.prepareStatement("UPDATE users SET full_name = 'Other tab' WHERE email = ?")) {
                save.setString(1, email);
                save.executeUpdate();
            } catch (SQLException e) { // it has to wait until this request is done, which is the point
                assertEquals(SQLiteErrorCode.SQLITE_BUSY.code, e.getErrorCode());
            }
            return users.findByEmail(email);
        }).when(users).findById(anyLong());
        assertEquals(JANE, at(run(UPDATE, Map.of("i", JANE), at(made, "register", "token")), "updateProfile", "profile"));
    }

    @Test
    void profileIsSavedReplacedAndShownToItsOwnerAndStaffOnly() {
        ExecutionResult made = sign("register", "a" + email());
        String token = at(made, "register", "token");
        String id = at(made, "register", "user", "id");
        assertNull(at(made, "register", "user", "profile"));
        assertEquals(JANE, at(run(UPDATE, Map.of("i", JANE), token), "updateProfile", "profile"));
        assertEquals("INVALID_PROFILE", code(run(UPDATE, Map.of("i", Map.of("fullName", " ", "phone", "1")), token)));
        assertEquals("UNAUTHENTICATED", code(run(UPDATE, Map.of("i", JANE), null)));
        assertEquals("UNAUTHENTICATED", code(run(UPDATE, Map.of("i", JANE), tokens.issue("999999", Instant.now()))));

        String entity = "query($r: [_Any!]!) { _entities(representations: $r) { ... on User { profile { phone } } } }";
        Map<String, Object> ref = Map.of("r", List.of(Map.of("__typename", "User", "id", id)));
        Map<String, Object> seen = Map.of("profile", Map.of("phone", "555"));
        Map<String, Object> hidden = new HashMap<>();
        hidden.put("profile", null);
        assertEquals(List.of(seen), at(run(entity, ref, token), "_entities"));
        assertEquals(List.of(seen), at(run(entity, ref, tokens.issue("999999", "STAFF", Instant.now())), "_entities"));
        assertEquals(List.of(hidden), at(run(entity, ref, tokens.issue("999999", Instant.now())), "_entities"));
        assertEquals(List.of(hidden), at(run(entity, ref, null), "_entities"));

        Map<String, Object> cleared = new HashMap<>(Map.of("fullName", "J", "phone", "1"));
        cleared.put("licenseNumber", null);
        cleared.put("licenseExpiresOn", null);
        assertEquals(cleared, at(run(UPDATE, Map.of("i", Map.of("fullName", "J", "phone", "1")), token), "updateProfile", "profile"));
    }

    @Test
    void theRoleTravelsInTheTokenAndAnUnknownOneIsNobody() {
        Instant now = Instant.now();
        for (String role : List.of("CUSTOMER", "STAFF", "ADMIN")) {
            Tokens.Identity who = tokens.identity(tokens.issue("7", role, now), now);
            assertEquals(new Tokens.Identity("7", role), who);
            assertEquals(!role.equals("CUSTOMER"), who.isStaff());
        }
        assertEquals(new Tokens.Identity("7", "CUSTOMER"), tokens.identity(withRole(now, false, null), now), "a token from before P5");
        for (Object role : new Object[] {"", "staff", "OWNER", 1, true, List.of("STAFF"), Map.of("a", 1)}) {
            String token = withRole(now, true, role);
            assertNull(tokens.identity(token, now), String.valueOf(role));
            assertEquals("7", tokens.verify(token, now), "the edge does not look at the role");
            assertNull(at(run("{ me { id } }", Map.of(), token), "me"));
        }
    }

    private static String withRole(Instant now, boolean set, Object role) {
        var b = Jwts.builder().subject("7").issuedAt(Date.from(now)).expiration(Date.from(now.plusSeconds(60)));
        if (set) {
            b.claim("role", role);
        }
        return b.signWith(Keys.hmacShaKeyFor(SECRET.getBytes(StandardCharsets.UTF_8)), Jwts.SIG.HS256).compact();
    }

    @Test
    void seedStaffPromotesARegisteredAccountInLocalOnly() {
        String email = email();
        startup.seedStaff(email, "local"); // not registered yet: nothing is created
        assertEquals(0, jdbc.queryForObject("SELECT count(*) FROM users WHERE email = ?", Integer.class, email));
        ExecutionResult made = sign("register", email);
        assertEquals("CUSTOMER", roleInToken(made, "register"));
        startup.seedStaff(email, "dev");
        startup.seedStaff(email, null);
        assertEquals("CUSTOMER", roleInToken(sign("login", email), "login"));
        startup.seedStaff("  " + email.toUpperCase() + " ", "local");
        assertEquals("STAFF", roleInToken(sign("login", email), "login"));
        jdbc.update("UPDATE users SET role = 'ADMIN' WHERE email = ?", email);
        startup.seedStaff(email, "local");
        assertEquals("ADMIN", roleInToken(sign("login", email), "login"));
        String oldToken = at(made, "register", "token");
        assertEquals("ADMIN", at(run("{ me { role } }", Map.of(), oldToken), "me", "role"), "the stored role, also while the token still says CUSTOMER");
    }

    @Test
    void seedAdminPromotesCustomersAndStaffInLocalOnly() { // P6, card D6
        for (String before : List.of("CUSTOMER", "STAFF", "ADMIN")) {
            String email = email();
            startup.seedAdmin(email, "local"); // not registered yet: nothing is created
            sign("register", email);
            jdbc.update("UPDATE users SET role = ? WHERE email = ?", before, email);
            startup.seedAdmin(email, "dev");
            assertEquals(before, roleInToken(sign("login", email), "login"));
            startup.seedAdmin(" " + email.toUpperCase(), "local");
            assertEquals("ADMIN", roleInToken(sign("login", email), "login"));
            startup.seedStaff(email, "local");
            assertEquals("ADMIN", roleInToken(sign("login", email), "login"));
        }
    }

    @Test
    void aDatabaseFromBeforeP5GetsTheColumnsAndKeepsItsRows(@TempDir Path dir) {
        SQLiteDataSource old = new SQLiteDataSource();
        old.setUrl("jdbc:sqlite:" + dir.resolve("old.db"));
        JdbcTemplate db = new JdbcTemplate(old);
        db.execute("CREATE TABLE users (id INTEGER NOT NULL, email VARCHAR NOT NULL, PRIMARY KEY (id))");
        db.update("INSERT INTO users VALUES (1, 'old@example.com')");
        SqliteColumns.addMissing(old, "users", UserStartup.ADDED_COLUMNS);
        SqliteColumns.addMissing(old, "users", UserStartup.ADDED_COLUMNS); // a second start changes nothing
        Map<String, Object> row = db.queryForMap("SELECT * FROM users");
        assertEquals("CUSTOMER", row.get("role"));
        assertTrue(row.containsKey("license_expires_on"));
    }
}
