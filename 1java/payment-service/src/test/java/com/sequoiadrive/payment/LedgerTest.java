package com.sequoiadrive.payment;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.sequoiadrive.payment.v1.AuthorizeRequest;
import com.sequoiadrive.payment.v1.CaptureRequest;
import com.sequoiadrive.payment.v1.CaptureResponse;
import com.sequoiadrive.payment.v1.ListEntriesRequest;
import com.sequoiadrive.payment.v1.ListOpenAuthorizationsRequest;
import com.sequoiadrive.payment.v1.ListOpenAuthorizationsResponse;
import com.sequoiadrive.payment.v1.PaymentServiceGrpc;
import com.sequoiadrive.payment.v1.TestCard;
import com.sequoiadrive.payment.v1.VoidRequest;
import io.grpc.Grpc;
import io.grpc.InsecureChannelCredentials;
import io.grpc.ManagedChannel;
import io.grpc.Status;
import io.grpc.StatusRuntimeException;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;
import java.util.concurrent.Callable;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.TestInstance;
import org.junit.jupiter.api.function.Executable;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Primary;
import org.springframework.dao.DataAccessException;
import org.springframework.jdbc.core.JdbcTemplate;

/** The ledger through the real gRPC server of the context, on a SQLite file. Mirrors 2python/tests/unit/test_ledger.py. */
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT, properties = {
    "spring.datasource.url=jdbc:sqlite:build/test-db/${random.uuid}.db", "payment.grpc.port=0", "payment.timeout-card=300ms"})
@TestInstance(TestInstance.Lifecycle.PER_CLASS)
class LedgerTest {
    static final Instant NOON = Instant.parse("2030-01-01T12:00:00Z");
    static volatile Instant now;

    @TestConfiguration
    static class FixedClock {
        @Bean
        @Primary
        Clock testClock() {
            return new Clock() {
                @Override public java.time.ZoneId getZone() { return ZoneOffset.UTC; }
                @Override public Clock withZone(java.time.ZoneId zone) { return this; }
                @Override public Instant instant() { return now; }
            };
        }
    }

    @Autowired PaymentGrpcServer server;
    @Autowired JdbcTemplate jdbc;
    @Autowired org.springframework.boot.test.web.client.TestRestTemplate http;

    ManagedChannel channel;
    PaymentServiceGrpc.PaymentServiceBlockingStub bank;

    @BeforeAll
    void connect() {
        channel = Grpc.newChannelBuilder("localhost:" + server.port(), InsecureChannelCredentials.create()).build();
        bank = PaymentServiceGrpc.newBlockingStub(channel).withDeadlineAfter(2, TimeUnit.MINUTES);
    }

    @AfterAll
    void disconnect() throws InterruptedException {
        channel.shutdownNow().awaitTermination(5, TimeUnit.SECONDS);
    }

    @BeforeEach
    void empty() {
        jdbc.update("delete from ledger_entries");
        now = NOON;
    }

    static AuthorizeRequest auth(String key, TestCard card, int cents, String reservation) {
        return AuthorizeRequest.newBuilder().setIdempotencyKey(key).setReservationId(reservation).setAmountCents(cents).setCard(card).build();
    }

    static AuthorizeRequest auth(String key) {
        return auth(key, TestCard.TEST_APPROVED, 100, "r");
    }

    static CaptureRequest capture(String key, String authorization, int cents) {
        return CaptureRequest.newBuilder().setIdempotencyKey(key).setReservationId("r").setAuthorizationKey(authorization).setAmountCents(cents).build();
    }

    static VoidRequest voidOf(String key, String reservation) {
        return VoidRequest.newBuilder().setAuthorizationKey(key).setReservationId(reservation).build();
    }

    List<String> rows() {
        return bank.listEntries(ListEntriesRequest.newBuilder().setReservationId("r").build()).getEntriesList().stream()
                .map(e -> e.getKey() + " " + e.getKind() + " " + e.getAmountCents() + " " + e.getCreatedAt()).toList();
    }

    static void refused(Status.Code code, Executable call) {
        assertEquals(code, assertThrows(StatusRuntimeException.class, call).getStatus().getCode());
    }

    static <T> List<T> atOnce(int n, Callable<T> call) throws Exception {
        ExecutorService pool = Executors.newFixedThreadPool(n);
        try {
            List<T> answers = new ArrayList<>();
            for (Future<T> f : pool.invokeAll(Collections.nCopies(n, call))) {
                answers.add(f.get());
            }
            return answers;
        } finally {
            pool.shutdownNow();
        }
    }

    @Test
    void schemaEqualsWhatPythonCreates() {
        Map<String, String> got = new TreeMap<>();
        jdbc.query("select name, sql from sqlite_master where sql is not null",
                rs -> { got.put(rs.getString(1), rs.getString(2).replaceAll("\\s+", " ").trim()); });
        assertEquals(new TreeMap<>(Map.of(
                "ledger_entries", "CREATE TABLE ledger_entries ( id INTEGER NOT NULL, entry_key VARCHAR NOT NULL, reservation_id VARCHAR NOT NULL,"
                        + " kind VARCHAR NOT NULL, amount_cents INTEGER NOT NULL, authorization_key VARCHAR, created_at DATETIME NOT NULL,"
                        + " PRIMARY KEY (id), UNIQUE (entry_key) )",
                "ix_ledger_entries_reservation_id", "CREATE INDEX ix_ledger_entries_reservation_id ON ledger_entries (reservation_id)",
                "ux_ledger_entries_end", "CREATE UNIQUE INDEX ux_ledger_entries_end ON ledger_entries (authorization_key) WHERE kind IN ('CAPTURE', 'VOID')")),
                got);
    }

    @Test
    void onlyHealthzIsServed() {
        assertEquals("{\"status\":\"ok\"}", http.getForObject("/healthz", String.class));
        assertEquals(404, http.getForEntity("/graphql", String.class).getStatusCode().value());
    }

    @Test
    void theDatabaseRefusesASecondEndOfAnAuthorization() {
        String insert = "insert into ledger_entries (entry_key, reservation_id, kind, amount_cents, authorization_key, created_at) values (?, 'r', ?, 1, ?, '2030-01-01 12:00:00.000000')";
        jdbc.update(insert, "a", "AUTHORIZE", null);
        jdbc.update(insert, "c", "CAPTURE", "a");
        jdbc.update(insert, "c:charge", "CHARGE", "a");
        assertThrows(DataAccessException.class, () -> jdbc.update(insert, "a:void", "VOID", "a"));
        assertThrows(DataAccessException.class, () -> jdbc.update(insert, "a", "AUTHORIZE", null));
    }

    @Test
    void oneKeyTwentyTimesAtOnceIsOneRow() throws Exception {
        assertEquals(Collections.nCopies(20, true), atOnce(20, () -> bank.authorize(auth("a")).getApproved()));
        CaptureResponse taken = CaptureResponse.newBuilder().setCapturedCents(100).setChargedCents(50).build();
        assertEquals(Collections.nCopies(20, taken), atOnce(20, () -> bank.capture(capture("c", "a", 150))));
        String at = " 2030-01-01T12:00:00Z";
        assertEquals(List.of("a AUTHORIZE 100" + at, "c CAPTURE 100" + at, "c:charge CHARGE 50" + at), rows());
    }

    @Test
    void aReplayKeepsTheFirstTime() {
        bank.authorize(auth("a"));
        now = NOON.plus(Duration.ofDays(1));
        assertTrue(bank.authorize(auth("a")).getApproved());
        assertEquals(List.of("a AUTHORIZE 100 2030-01-01T12:00:00Z"), rows());
    }

    @Test
    void theTimeoutCardComesAfterTheVoid() throws Exception {
        ExecutorService pool = Executors.newSingleThreadExecutor();
        try {
            Future<?> late = pool.submit(() -> refused(Status.Code.FAILED_PRECONDITION, () -> bank.authorize(auth("a", TestCard.TEST_TIMEOUT, 100, "r"))));
            Thread.sleep(100);
            bank.void_(voidOf("a", "r"));
            late.get();
        } finally {
            pool.shutdownNow();
        }
        assertEquals(List.of(), rows());
        assertTrue(bank.authorize(auth("b", TestCard.TEST_TIMEOUT, 100, "r")).getApproved(), "without a void it is approved in the end");
        assertFalse(bank.authorize(auth("d", TestCard.TEST_DECLINED, 100, "r")).getApproved());
        assertEquals(1, rows().size());
    }

    @Test
    void aKeyOfAnotherReservationOrKind() {
        bank.authorize(auth("a"));
        bank.capture(capture("c", "a", 150));
        Status.Code exists = Status.Code.ALREADY_EXISTS;
        refused(exists, () -> bank.void_(voidOf("a", "other")));
        refused(exists, () -> bank.void_(voidOf("c", "r")));
        refused(exists, () -> bank.authorize(auth("c")));
        refused(exists, () -> bank.capture(capture("a", "", 100)));
        refused(exists, () -> bank.capture(capture("c", "", 150)));
        assertEquals(3, rows().size());
    }

    /** PR #14 round 3 finding 1: such a Capture writes only "<key>:charge", and the key itself is used all the same. */
    @Test
    void aCaptureWithoutAnAuthorizationClaimsItsKey() {
        bank.capture(capture("k", "", 150));
        Status.Code exists = Status.Code.ALREADY_EXISTS;
        refused(exists, () -> bank.authorize(auth("k", TestCard.TEST_APPROVED, 100, "other")));
        refused(exists, () -> bank.authorize(auth("k")));
        refused(exists, () -> bank.void_(voidOf("k", "r")));
        assertEquals(List.of("k:charge CHARGE 150 2030-01-01T12:00:00Z"), rows());
        assertTrue(bank.listEntries(ListEntriesRequest.newBuilder().setReservationId("other").build()).getEntriesList().isEmpty());
    }

    /** PR #14 round 4 finding 1: "k:void" is the Void row of "k", so a caller may not hold it, in either order. */
    @Test
    void aCallerKeyNeverTakesADerivedVoidKey() {
        Status.Code exists = Status.Code.ALREADY_EXISTS;
        bank.authorize(auth("a:void", TestCard.TEST_APPROVED, 100, "r"));
        refused(exists, () -> bank.authorize(auth("a", TestCard.TEST_APPROVED, 200, "r")));
        refused(exists, () -> bank.void_(voidOf("a", "r")));
        bank.authorize(auth("b", TestCard.TEST_APPROVED, 300, "r"));
        refused(exists, () -> bank.authorize(auth("b:void", TestCard.TEST_APPROVED, 400, "r")));
        refused(exists, () -> bank.capture(capture("b:void", "", 400)));
        bank.void_(voidOf("b", "r"));
        bank.void_(voidOf("b", "r")); // a retry
        assertEquals(List.of("a:void AUTHORIZE", "b AUTHORIZE", "b:void VOID"),
                rows().stream().map(r -> r.split(" ")[0] + " " + r.split(" ")[1]).toList());
    }

    /** PR #14 round 4 finding 2: a Capture with key "k:charge" is no retry of the CHARGE row of "k". */
    @Test
    void aCaptureRetryMatchesKeyAndKind() {
        Status.Code exists = Status.Code.ALREADY_EXISTS;
        bank.capture(capture("k", "", 150));
        refused(exists, () -> bank.capture(capture("k:charge", "", 150)));
        CaptureResponse again = bank.capture(capture("k", "", 150));
        assertEquals(List.of(0, 150), List.of(again.getCapturedCents(), again.getChargedCents()));
        bank.authorize(auth("a"));
        bank.capture(capture("c", "a", 100));
        refused(exists, () -> bank.authorize(auth("c:charge")));
        again = bank.capture(capture("c", "a", 100));
        assertEquals(List.of(100, 0), List.of(again.getCapturedCents(), again.getChargedCents()));
        assertEquals(List.of("k:charge", "a", "c"), rows().stream().map(r -> r.split(" ")[0]).toList());
    }

    /** PR #14 round 5 finding 1: a Void before its Authorize closes the key, and a Capture without an authorization may not take it. */
    @Test
    void aCaptureNeverReusesAKeyAVoidClosed() {
        bank.void_(voidOf("k", "r"));
        refused(Status.Code.ALREADY_EXISTS, () -> bank.capture(capture("k", "", 150)));
        bank.void_(voidOf("k", "r")); // a retry still answers
        assertEquals(List.of(), rows());
    }

    /** PR #14 round 6 finding 1 (2python: test_ledger.py, the same name): "k:charge" and "k:void" may already be a caller's own key. */
    @Test
    void aDerivedKeyIsNeverAKeyACallerUsed() {
        Status.Code exists = Status.Code.ALREADY_EXISTS;
        bank.capture(capture("k:charge", "", 100)); // writes k:charge:charge
        refused(exists, () -> bank.capture(capture("k", "", 100)));
        CaptureResponse again = bank.capture(capture("k:charge", "", 100)); // a retry
        assertEquals(List.of(0, 100), List.of(again.getCapturedCents(), again.getChargedCents()));
        bank.capture(capture("v:void", "", 100)); // writes v:void:charge
        refused(exists, () -> bank.void_(voidOf("v", "r")));
        bank.void_(voidOf("w:void", "r")); // writes w:void:void
        refused(exists, () -> bank.void_(voidOf("w", "r")));
        bank.void_(voidOf("w:void", "r")); // a retry still answers
        assertEquals(List.of("k:charge:charge", "v:void:charge"), rows().stream().map(r -> r.split(" ")[0]).toList());
    }

    @Test
    void openAuthorizationsPageAndAge() {
        Ledger.perPage = 2;
        try {
            for (int n = 0; n < 5; n++) {
                bank.authorize(auth("k" + n, TestCard.TEST_APPROVED, 100, "r" + n));
            }
            bank.void_(voidOf("k1", "r1"));
            now = NOON.plus(Duration.ofMinutes(10));
            bank.authorize(auth("young"));
            assertEquals(List.of(List.of("k0 r0", "k2 r2"), List.of("k3 r3", "k4 r4"), List.of()), pages("2030-01-01T12:10:00Z"));
            assertEquals(List.of(List.of()), pages("2030-01-01T12:00:00Z"));
            for (String bad : List.of("x", "-1", "01")) {
                refused(Status.Code.INVALID_ARGUMENT, () -> bank.listOpenAuthorizations(ListOpenAuthorizationsRequest.newBuilder()
                        .setCreatedBefore("2030-01-01T12:00:00Z").setPageToken(bad).build()));
            }
        } finally {
            Ledger.perPage = 500;
        }
    }

    private List<List<String>> pages(String before) {
        List<List<String>> found = new ArrayList<>();
        String page = "";
        do {
            ListOpenAuthorizationsResponse r = bank.listOpenAuthorizations(
                    ListOpenAuthorizationsRequest.newBuilder().setCreatedBefore(before).setPageToken(page).build());
            found.add(r.getAuthorizationsList().stream().map(a -> a.getAuthorizationKey() + " " + a.getReservationId()).toList());
            page = r.getNextPageToken();
        } while (!page.isEmpty());
        return found;
    }
}
