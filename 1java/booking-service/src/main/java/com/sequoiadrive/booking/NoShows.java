package com.sequoiadrive.booking;

import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.Clock;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.Semaphore;
import java.util.concurrent.TimeUnit;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.SmartLifecycle;
import org.springframework.jdbc.CannotGetJdbcConnectionException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.sqlite.SQLiteConnection;
import org.sqlite.SQLiteErrorCode;

/**
 * Nobody came for the vehicle (P5, cards D4 and D5): CONFIRMED to NO_SHOW after the grace period, then release the hold;
 * the same as 2python's booking_service/no_show.py. Runs by itself every minute, and when Staff ask (markNoShows).
 * P9: the same job ends a request the host did not answer by its expiresAt: PENDING to EXPIRED ({@link #expire}).
 */
@Service
public class NoShows implements SmartLifecycle {
    private static final Logger log = LoggerFactory.getLogger(NoShows.class);
    static final Duration MARK_TIME = Duration.ofSeconds(4); // with RELEASE_TIMEOUT and Pending.NOTE_MILLIS at most about 8 s, below the gateway's 10 s
    static final Duration RELEASE_TIMEOUT = Duration.ofSeconds(3);
    static final int RELEASES_AT_ONCE = 10;
    static final int MOST_AT_ONCE = 1000; // reservations read by one call, the longest overdue first

    private final JdbcTemplate jdbc;
    private final FleetClient fleet;
    private final Pending pending;
    private final Clock clock;
    private final Duration grace;
    private final long everySeconds;
    private volatile ScheduledExecutorService job;

    NoShows(JdbcTemplate jdbc, FleetClient fleet, Pending pending, Clock clock,
            @Value("${NO_SHOW_GRACE_HOURS:}") String graceHours, @Value("${no-show.every-seconds}") long everySeconds) {
        this.jdbc = jdbc;
        this.fleet = fleet;
        this.pending = pending;
        this.clock = clock;
        this.grace = grace(graceHours);
        this.everySeconds = everySeconds;
    }

    /** NO_SHOW_GRACE_HOURS, default 24: a whole number from 0 on; anything else refuses to start. */
    static Duration grace(String value) {
        String text = value.isBlank() ? "24" : value.strip();
        if (!text.matches("[0-9]{1,6}")) {
            throw new IllegalStateException("NO_SHOW_GRACE_HOURS must be a whole number of hours from 0 on, not '" + text + "'");
        }
        return Duration.ofHours(Long.parseLong(text));
    }

    /**
     * How many this call marked. A pick-up or cancel at the same moment wins or loses on the status in the UPDATE.
     *
     * <p>Bounded, so that Staff get an answer before the gateway's 10 s are over: MARK_TIME from the start of the call no
     * further reservation is marked, waits for a pooled connection and for SQLite's lock included (the next call or the next minute takes the rest), and
     * everything this call marked is released before it returns.
     */
    public int mark() {
        return mark(grace, MARK_TIME);
    }

    /** What a round ends: `from` to `to` where `due` (SQL with one `?`, the time) holds, the oldest by `oldestFirst` first. */
    private record Rule(String from, String due, String oldestFirst, String to, String what) {}

    private static final Rule NO_SHOW = new Rule("CONFIRMED", "pickup_at < ?", "pickup_at", "NO_SHOW", "no-show");
    private static final Rule EXPIRED = new Rule("PENDING", "expires_at <= ?", "expires_at", "EXPIRED", "expired");

    int mark(Duration after, Duration markTime) {
        return end(NO_SHOW, clock.instant().minus(after), markTime);
    }

    /**
     * P9: how many requests this call marked EXPIRED. An accept, a decline or a cancel at the same moment wins or loses on the status
     * in the UPDATE; an accept after expiresAt is refused whether this job has run or not (P9 Plan section 2).
     */
    public int expire() {
        return end(EXPIRED, clock.instant(), MARK_TIME);
    }

    private int end(Rule rule, java.time.Instant time, Duration markTime) {
        long stopAt = System.nanoTime() + markTime.toNanos();
        String before = new UtcDateTimeText().convertToDatabaseColumn(time);
        // Java/Spring-specific: plain JDBC, one connection for the whole round, so that its wait for the lock can be set.
        try {
            return jdbc.execute((Connection connection) -> {
                SQLiteConnection sqlite = connection.unwrap(SQLiteConnection.class);
                int usual = sqlite.getBusyTimeout();
                try {
                    return mark(rule, connection, sqlite, before, stopAt);
                } finally { // the connection goes back to the pool
                    sqlite.setBusyTimeout(usual);
                }
            });
        } catch (CannotGetJdbcConnectionException e) { // after hikari.connection-timeout, which is MARK_TIME: nothing is marked yet
            log.warn("the {} round stopped early: no free database connection", rule.what());
            return 0;
        }
    }

    /** Each statement is its own transaction and waits for SQLite's lock until `stopAt` at the latest, not for the usual 5 s. */
    private int mark(Rule rule, Connection connection, SQLiteConnection sqlite, String before, long stopAt) throws SQLException {
        Semaphore slots = new Semaphore(RELEASES_AT_ONCE);
        int marked = 0;
        // close() waits for every release, also when an UPDATE fails: what is marked is released.
        try (ExecutorService releases = Executors.newVirtualThreadPerTaskExecutor();
                PreparedStatement update = connection.prepareStatement("UPDATE reservations SET status = '" + rule.to() + "',"
                        + " payment_pending = authorization_key IS NOT NULL WHERE id = ?"
                        + " AND status = '" + rule.from() + "' AND " + rule.due() + " RETURNING coalesce(hold_key, id), authorization_key")) {
            sqlite.setBusyTimeout(millisUntil(stopAt));
            for (String id : late(rule, connection, before)) {
                slots.acquireUninterruptibly();
                int left = millisUntil(stopAt);
                if (left == 0) {
                    break;
                }
                sqlite.setBusyTimeout(left);
                update.setString(1, id);
                update.setString(2, before);
                String hold; // as they are now: the customer may have changed the dates meanwhile (P6)
                String authorization;
                try (ResultSet row = update.executeQuery()) {
                    if (!row.next()) {
                        slots.release();
                        continue;
                    }
                    hold = row.getString(1);
                    authorization = row.getString(2);
                }
                marked++;
                releases.execute(() -> {
                    try {
                        Undo.atOnce(() -> release(hold, rule), () -> {
                            if (authorization != null) { // null: from before P7
                                pending.giveBack(id, authorization);
                            }
                        });
                    } finally {
                        slots.release();
                    }
                });
            }
        } catch (SQLException e) {
            if (e.getErrorCode() != SQLiteErrorCode.SQLITE_BUSY.code) {
                throw e;
            }
            log.warn("the {} round stopped early: another writer held the database; marked {}", rule.what(), marked);
        }
        return marked;
    }

    private static int millisUntil(long stopAt) {
        return (int) Math.max(0, TimeUnit.NANOSECONDS.toMillis(stopAt - System.nanoTime()));
    }

    private static List<String> late(Rule rule, Connection connection, String before) throws SQLException {
        try (PreparedStatement select = connection.prepareStatement("SELECT id FROM reservations WHERE status = '" + rule.from() + "' AND "
                + rule.due() + " ORDER BY " + rule.oldestFirst() + " LIMIT " + MOST_AT_ONCE)) {
            select.setString(1, before);
            List<String> ids = new ArrayList<>();
            try (ResultSet rows = select.executeQuery()) {
                while (rows.next()) {
                    ids.add(rows.getString(1));
                }
            }
            return ids;
        }
    }

    /** Design Doc 4.4: the status is committed first, then the hold is released. */
    private void release(String hold, Rule rule) {
        try {
            fleet.releaseHold(hold, RELEASE_TIMEOUT);
        } catch (FleetClient.FleetException e) {
            // Not retried: the reservation is no longer CONFIRMED (or PENDING). The hold is an orphan, never a double booking.
            log.error("ReleaseHold failed for {} reservation {}", rule.what(), hold, e);
        }
    }

    /** One round of the job. It must not throw: a ScheduledExecutorService drops a task that does. */
    void round() {
        round("no-show", this::mark);
        round("expired", this::expire); // P9; one failing does not stop the other
    }

    private void round(String what, java.util.function.IntSupplier marking) {
        try {
            int marked = marking.getAsInt();
            if (marked > 0) {
                log.info("marked {} {} reservation(s)", marked, what);
            }
        } catch (RuntimeException e) {
            log.error("the {} job failed; next try in {} s", what, everySeconds, e);
        }
    }

    @Override
    public void start() {
        job = Executors.newSingleThreadScheduledExecutor(Thread.ofPlatform().name("no-show").daemon().factory());
        job.scheduleWithFixedDelay(this::round, everySeconds, everySeconds, TimeUnit.SECONDS);
    }

    @Override
    public void stop() {
        ScheduledExecutorService running = job;
        if (running == null) {
            return;
        }
        running.shutdown();
        try {
            if (!running.awaitTermination(5, TimeUnit.SECONDS)) {
                running.shutdownNow();
            }
        } catch (InterruptedException e) {
            running.shutdownNow();
            Thread.currentThread().interrupt();
        }
        job = null;
    }

    @Override
    public boolean isRunning() {
        return job != null;
    }
}
