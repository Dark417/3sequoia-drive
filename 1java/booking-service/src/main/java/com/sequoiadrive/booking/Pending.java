package com.sequoiadrive.booking;

import java.sql.PreparedStatement;
import java.sql.SQLException;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.SmartLifecycle;
import org.springframework.dao.DataAccessException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.sqlite.SQLiteConnection;

/**
 * What fleet and payment still have to hear about a reservation that has ended (P7); the same as 2python's pending.py. The status
 * change writes the pending flags in the same UPDATE, so a call that gets lost is made again: at once by the request, then every
 * minute by the job. Every call is idempotent.
 */
@Service
public class Pending implements SmartLifecycle {
    private static final Logger log = LoggerFactory.getLogger(Pending.class);
    static final Duration CALL_TIMEOUT = Duration.ofSeconds(3);
    static final int NOTE_MILLIS = 1000; // the wait for SQLite's lock
    static final Duration ROUND_TIME = Duration.ofSeconds(30); // what is left then waits for the next minute

    private final Reservations reservations;
    private final JdbcTemplate jdbc;
    private final FleetClient fleet;
    private final PaymentClient payments;
    private final Undo undo;
    private final long everySeconds;
    private volatile ScheduledExecutorService job;
    /**
     * Where the next round begins: after the reservation the last round began last (PR #14 finding 1). Without it, calls that keep
     * timing out at the lowest ids used up every round, and the reservations after them were never settled.
     */
    private volatile String after = "";

    Pending(Reservations reservations, JdbcTemplate jdbc, FleetClient fleet, PaymentClient payments, Undo undo,
            @Value("${pending.every-seconds}") long everySeconds) {
        this.reservations = reservations;
        this.jdbc = jdbc;
        this.fleet = fleet;
        this.payments = payments;
        this.undo = undo;
        this.everySeconds = everySeconds;
    }

    /** Make the calls `row` still waits for, and note which are done. The same row with the flags as they are then; a flag stays when its call fails. */
    public Reservation settle(Reservation row) {
        boolean[] done = new boolean[2];
        Undo.atOnce(() -> done[0] = move(row), () -> done[1] = pay(row));
        if ((done[0] || done[1]) && note(row.getId(), done[0], done[1])) {
            row.settled(done[0], done[1]);
        }
        return row;
    }

    /** A one-way rental is back: the vehicle belongs to the drop-off location, and is free again. */
    private boolean move(Reservation row) {
        if (!row.isMovePending()) {
            return false;
        }
        try {
            fleet.moveVehicle(row.getHold(), CALL_TIMEOUT);
        } catch (FleetClient.FleetException e) {
            log.warn("MoveVehicle failed for reservation {}; next try within a minute", row.getId(), e);
            return false;
        }
        undo.release(row.getHold()); // card P10-L1: fleet knows where the vehicle is, so the hold ends with the return
        return true;
    }

    /**
     * P10, card D3: the share base of the host, the rent before tax plus the late fee; 0 for a company vehicle. The same numbers on every
     * try, so a capture made again is the same capture.
     */
    static long shareBase(Reservation row) {
        return row.getHostId() == null ? 0 : row.getSubtotalCents() + (row.getLateFeeCents() == null ? 0 : row.getLateFeeCents());
    }

    /** Returned: take the final total. Cancelled or never picked up: give the authorization back. */
    private boolean pay(Reservation row) {
        if (!row.isPaymentPending()) {
            return false;
        }
        try {
            if (row.getStatus() == ReservationStatus.COMPLETED) {
                payments.capture(row.getId() + ":capture", row.getId(), row.getAuthorizationKey(), row.getFinalTotalCents(), row.getHostId(),
                        shareBase(row));
            } else {
                payments.voidAuthorization(row.getAuthorizationKey(), row.getId(), CALL_TIMEOUT);
            }
            return true;
        } catch (PaymentClient.PaymentException e) {
            // An unexpected answer is an error: the next tries will most likely get it, too.
            String text = "the payment of reservation {} ({}) is not settled; next try within a minute";
            if (e.isUnreachable()) {
                log.warn(text, row.getId(), row.getStatus(), e);
            } else {
                log.error(text, row.getId(), row.getStatus(), e);
            }
            return false;
        }
    }

    /** A no-show that {@link NoShows} has just marked: give its authorization back. */
    void giveBack(String reservationId, String authorizationKey) {
        try {
            payments.voidAuthorization(authorizationKey, reservationId, CALL_TIMEOUT);
        } catch (PaymentClient.PaymentException e) {
            log.warn("Void failed for no-show reservation {}; next try within a minute", reservationId, e);
            return;
        }
        note(reservationId, false, true);
    }

    /** False when it could not be noted: the calls are made again then, which changes nothing. */
    private boolean note(String id, boolean moved, boolean paid) {
        List<String> sets = new ArrayList<>();
        if (moved) {
            sets.add("move_pending = 0");
        }
        if (paid) {
            sets.add("payment_pending = 0");
        }
        try {
            // Java/Spring-specific: plain JDBC, so that its wait for the lock can be set.
            jdbc.execute((java.sql.Connection connection) -> {
                SQLiteConnection sqlite = connection.unwrap(SQLiteConnection.class);
                int usual = sqlite.getBusyTimeout();
                sqlite.setBusyTimeout(NOTE_MILLIS);
                try (PreparedStatement update = connection.prepareStatement("UPDATE reservations SET " + String.join(", ", sets) + " WHERE id = ?")) {
                    update.setString(1, id);
                    return update.executeUpdate();
                } finally { // the connection goes back to the pool
                    sqlite.setBusyTimeout(usual);
                }
            });
            return true;
        } catch (DataAccessException e) {
            log.warn("could not note what is done for reservation {}", id, e);
            return false;
        }
    }

    /** One round of the job: how many reservations wait for nothing any more. */
    int settleAll(Duration roundTime) {
        long stopAt = System.nanoTime() + roundTime.toNanos();
        int done = 0;
        for (Reservation row : reservations.pending(after)) {
            if (System.nanoTime() - stopAt >= 0) {
                break;
            }
            after = row.getId();
            settle(row);
            done += row.isMovePending() || row.isPaymentPending() ? 0 : 1;
        }
        return done;
    }

    /** One round of the job. It must not throw: a ScheduledExecutorService drops a task that does. */
    void round() {
        try {
            int done = settleAll(ROUND_TIME);
            if (done > 0) {
                log.info("settled {} reservation(s)", done);
            }
        } catch (RuntimeException e) {
            log.error("settling failed; next try in {} s", everySeconds, e);
        }
    }

    @Override
    public void start() {
        job = Executors.newSingleThreadScheduledExecutor(Thread.ofPlatform().name("pending").daemon().factory());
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
