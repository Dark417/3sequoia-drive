package com.sequoiadrive.payment;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.sequoiadrive.payment.v1.AuthorizeRequest;
import com.sequoiadrive.payment.v1.CaptureRequest;
import com.sequoiadrive.payment.v1.CaptureResponse;
import com.sequoiadrive.payment.v1.ListEntriesRequest;
import com.sequoiadrive.payment.v1.ListHostEarningsRequest;
import com.sequoiadrive.payment.v1.ListHostEarningsResponse;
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
                        + " host_id VARCHAR, PRIMARY KEY (id), UNIQUE (entry_key) )",
                "ix_ledger_entries_reservation_id", "CREATE INDEX ix_ledger_entries_reservation_id ON ledger_entries (reservation_id)",
                "ix_ledger_entries_host_id", "CREATE INDEX ix_ledger_entries_host_id ON ledger_entries (host_id)",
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
    void theEntriesOfAReservationComeInPages() {
        // Review of merged PR #14, finding 1 (card PR14-R8-1 = A): nothing is cut off after the first page. 2python: test_ledger.py
        Ledger.perPage = 2;
        try {
            for (int n = 0; n < 5; n++) {
                bank.authorize(auth("k" + n));
            }
            bank.void_(voidOf("nothing", "r")); // amount 0: left out, and it fills no page
            List<String> found = new ArrayList<>();
            String page = "";
            int pages = 0;
            do {
                var r = bank.listEntries(ListEntriesRequest.newBuilder().setReservationId("r").setPageToken(page).build());
                assertTrue(r.getEntriesCount() <= 2);
                r.getEntriesList().forEach(e -> found.add(e.getKey()));
                page = r.getNextPageToken();
                pages++;
            } while (!page.isEmpty());
            assertEquals(List.of("k0", "k1", "k2", "k3", "k4"), found);
            assertEquals(3, pages);
            refused(Status.Code.INVALID_ARGUMENT, () -> bank.listEntries(ListEntriesRequest.newBuilder().setReservationId("r").setPageToken("x").build()));
        } finally {
            Ledger.perPage = 500;
        }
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

    // --- P10-F4-T1/T2: the host's share, written with the capture (cards D2, D3); mirrors 2python/tests/unit/test_ledger.py ---------------

    static CaptureRequest share(String key, String authorization, int cents, String host, int base, String reservation) {
        return CaptureRequest.newBuilder().setIdempotencyKey(key).setReservationId(reservation).setAuthorizationKey(authorization)
                .setAmountCents(cents).setHostId(host).setShareBaseCents(base).build();
    }

    @Test
    void aCaptureWritesTheHostsShareInTheSameCall() {
        bank.authorize(auth("a", TestCard.TEST_APPROVED, 10000, "r"));
        CaptureResponse done = bank.capture(share("c", "a", 12000, "h1", 8006, "r"));
        assertEquals(List.of(10000, 2000, 1601, 6405),
                List.of(done.getCapturedCents(), done.getChargedCents(), done.getPlatformFeeCents(), done.getHostEarningCents()));
        assertEquals(List.of("a AUTHORIZE 10000", "c CAPTURE 10000", "c:charge CHARGE 2000", "c:fee PLATFORM_FEE 1601", "c:host HOST_EARNING 6405"),
                rows().stream().map(r -> r.substring(0, r.lastIndexOf(' '))).toList());
        CaptureResponse again = bank.capture(share("c", "a", 12000, "h1", 8006, "r"));
        assertEquals(List.of(1601, 6405), List.of(again.getPlatformFeeCents(), again.getHostEarningCents()), "a replay writes nothing");
        assertEquals(5, rows().size());
        refused(Status.Code.ALREADY_EXISTS, () -> bank.capture(share("c", "a", 12000, "h2", 8006, "r")));
        refused(Status.Code.ALREADY_EXISTS, () -> bank.capture(share("c", "a", 12000, "h1", 8000, "r")));
        refused(Status.Code.ALREADY_EXISTS, () -> bank.capture(share("c", "a", 12000, "", 0, "r")));
    }

    @Test
    void noShareForACompanyVehicleAndTheSharesBounds() {
        bank.authorize(auth("a"));
        refused(Status.Code.INVALID_ARGUMENT, () -> bank.capture(share("c", "a", 100, "h1", 101, "r")));
        refused(Status.Code.INVALID_ARGUMENT, () -> bank.capture(share("c", "a", 100, "h1", -1, "r")));
        refused(Status.Code.INVALID_ARGUMENT, () -> bank.capture(share("c", "a", 100, "", 1, "r")));
        CaptureResponse done = bank.capture(share("c", "a", 100, "h1", 0, "r"));
        assertEquals(List.of(0, 0), List.of(done.getPlatformFeeCents(), done.getHostEarningCents()));
        assertEquals(2, rows().size());
        assertEquals(0, bank.listHostEarnings(ListHostEarningsRequest.newBuilder().setHostId("h1").build()).getEntriesCount());
    }

    @Test
    void theFeeRoundsHalfUpAndTheEarningIsTheRest() {
        assertEquals(List.of(1601, 0, 1, 0, 1), java.util.stream.Stream.of(8006, 2, 3, 0, 7).map(b -> Ledger.platformFee(b, 20)).toList());
        assertEquals(List.of(0, 1, 2, 5), java.util.stream.Stream.of(0, 10, 30, 100).map(p -> Ledger.platformFee(5, p)).toList());
        assertEquals(List.of(20, 20, 15, 0, 100, 12), java.util.stream.Stream.of("", " ", " 15 ", "0", "100", "012")
                .map(PaymentGrpcService::feePercentFrom).toList());
        for (String bad : List.of("-1", "101", "12.5", "x")) {
            assertThrows(IllegalStateException.class, () -> PaymentGrpcService.feePercentFrom(bad));
        }
    }

    @Test
    void aDerivedShareKeyIsNeverACallersKey() {
        bank.authorize(auth("a"));
        bank.capture(share("c", "a", 100, "h1", 50, "r"));
        refused(Status.Code.ALREADY_EXISTS, () -> bank.authorize(auth("c:host")));
        refused(Status.Code.ALREADY_EXISTS, () -> bank.authorize(auth("c:fee")));
        bank.authorize(auth("x:fee", TestCard.TEST_APPROVED, 100, "s"));
        bank.authorize(auth("b", TestCard.TEST_APPROVED, 100, "s"));
        refused(Status.Code.ALREADY_EXISTS, () -> bank.capture(share("x", "b", 100, "h1", 50, "s")));
    }

    @Test
    void earningPlusFeeIsTheBaseFor1000RandomAmounts() {
        // P10 exit (Plan section 7): through the ledger, and read back in pages. The seed is fixed, so a red run can be repeated.
        java.util.Random random = new java.util.Random(10);
        Map<String, Integer> bases = new TreeMap<>();
        for (int n = 0; n < 1000; n++) {
            int base = 1 + random.nextInt(2_000_000);
            bases.put("r" + n, base);
            CaptureResponse done = bank.capture(share("c" + n, "", base + 825, "h1", base, "r" + n));
            assertEquals(base, done.getPlatformFeeCents() + done.getHostEarningCents());
            assertEquals((int) (((long) base * 20 + 50) / 100), done.getPlatformFeeCents());
            assertTrue(done.getHostEarningCents() >= 0);
        }
        Map<String, Integer> read = new TreeMap<>();
        String page = "";
        do {
            ListHostEarningsResponse r = bank.listHostEarnings(ListHostEarningsRequest.newBuilder().setHostId("h1").setPageToken(page).build());
            r.getEntriesList().forEach(e -> read.put(e.getReservationId(), e.getPlatformFeeCents() + e.getHostEarningCents()));
            page = r.getNextPageToken();
        } while (!page.isEmpty());
        assertEquals(bases, read);
    }

    @Test
    void hostEarningsNewestFirstInPages() {
        Ledger.perPage = 2;
        try {
            for (int n = 0; n < 3; n++) {
                bank.authorize(auth("a" + n, TestCard.TEST_APPROVED, 100, "r" + n));
                now = now.plus(Duration.ofHours(1));
                bank.capture(share("c" + n, "a" + n, 100, "h1", 10 * (n + 1), "r" + n));
            }
            bank.authorize(auth("z", TestCard.TEST_APPROVED, 100, "other"));
            bank.capture(share("cz", "z", 100, "h9", 100, "other"));
            ListHostEarningsResponse first = bank.listHostEarnings(ListHostEarningsRequest.newBuilder().setHostId("h1").build());
            assertEquals(List.of("r2 6 24", "r1 4 16"), first.getEntriesList().stream()
                    .map(e -> e.getReservationId() + " " + e.getPlatformFeeCents() + " " + e.getHostEarningCents()).toList());
            assertEquals("2030-01-01T15:00:00Z", first.getEntries(0).getCreatedAt());
            assertFalse(first.getNextPageToken().isEmpty());
            ListHostEarningsResponse last = bank.listHostEarnings(ListHostEarningsRequest.newBuilder().setHostId("h1")
                    .setPageToken(first.getNextPageToken()).build());
            assertEquals(List.of("r0 2 8"), last.getEntriesList().stream()
                    .map(e -> e.getReservationId() + " " + e.getPlatformFeeCents() + " " + e.getHostEarningCents()).toList());
            assertTrue(last.getNextPageToken().isEmpty());
            refused(Status.Code.INVALID_ARGUMENT, () -> bank.listHostEarnings(ListHostEarningsRequest.getDefaultInstance()));
            refused(Status.Code.INVALID_ARGUMENT, () -> bank.listHostEarnings(ListHostEarningsRequest.newBuilder().setHostId("h1").setPageToken("x").build()));
        } finally {
            Ledger.perPage = 500;
        }
    }

    @Test
    void aLedgerFromP7GetsTheHostColumnAndKeepsItsRows(@org.junit.jupiter.api.io.TempDir java.nio.file.Path dir) {
        org.sqlite.SQLiteDataSource old = new org.sqlite.SQLiteDataSource();
        old.setUrl("jdbc:sqlite:" + dir.resolve("old.db"));
        JdbcTemplate db = new JdbcTemplate(old);
        db.execute("CREATE TABLE ledger_entries (id INTEGER NOT NULL PRIMARY KEY, entry_key VARCHAR NOT NULL UNIQUE, reservation_id VARCHAR NOT NULL,"
                + " kind VARCHAR NOT NULL, amount_cents INTEGER NOT NULL, authorization_key VARCHAR, created_at DATETIME NOT NULL)");
        db.update("INSERT INTO ledger_entries VALUES (1, 'a', 'r', 'AUTHORIZE', 100, NULL, '2030-01-01 00:00:00.000000')");
        new PaymentStartup(old).run();
        new PaymentStartup(old).run(); // a second start changes nothing
        assertEquals(Collections.singletonMap("host_id", null), db.queryForMap("SELECT host_id FROM ledger_entries"));
    }
}
