package com.sequoiadrive.booking;

import jakarta.persistence.EntityManager;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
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
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

/**
 * Nobody came for the vehicle (P5, cards D4 and D5): CONFIRMED to NO_SHOW after the grace period, then release the hold;
 * the same as 2python's booking_service/no_show.py. Runs by itself every minute, and when Staff ask (markNoShows).
 */
@Service
public class NoShows implements SmartLifecycle {
    private static final Logger log = LoggerFactory.getLogger(NoShows.class);
    static final Duration MARK_TIME = Duration.ofSeconds(4); // with RELEASE_TIMEOUT at most about 7 s, below the gateway's 10 s
    static final Duration RELEASE_TIMEOUT = Duration.ofSeconds(3);
    static final int RELEASES_AT_ONCE = 10;

    private final EntityManager em;
    private final TransactionTemplate tx;
    private final FleetClient fleet;
    private final Clock clock;
    private final Duration grace;
    private final long everySeconds;
    private volatile ScheduledExecutorService job;

    NoShows(EntityManager em, TransactionTemplate tx, FleetClient fleet, Clock clock,
            @Value("${NO_SHOW_GRACE_HOURS:}") String graceHours, @Value("${no-show.every-seconds}") long everySeconds) {
        this.em = em;
        this.tx = tx;
        this.fleet = fleet;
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
     * <p>Bounded, so that Staff get an answer before the gateway's 10 s are over: after MARK_TIME no further reservation
     * is marked (the next call or the next minute takes the rest), and everything this call marked is released before it returns.
     */
    public int mark() {
        return mark(grace, MARK_TIME);
    }

    int mark(Duration after, Duration markTime) {
        Instant before = clock.instant().minus(after);
        List<String> late = em.createQuery("select r.id from Reservation r where r.status = :from and r.pickupAt < :before", String.class)
                .setParameter("from", ReservationStatus.CONFIRMED).setParameter("before", before).getResultList();
        long started = System.nanoTime();
        Semaphore slots = new Semaphore(RELEASES_AT_ONCE);
        int marked = 0;
        // close() waits for every release, also when an UPDATE fails: what is marked is released.
        try (ExecutorService releases = Executors.newVirtualThreadPerTaskExecutor()) {
            for (String id : late) {
                slots.acquireUninterruptibly();
                if (System.nanoTime() - started >= markTime.toNanos()) {
                    break;
                }
                int updated = tx.execute(status -> em.createQuery("update Reservation r set r.status = :to where r.id = :id and r.status = :from")
                        .setParameter("to", ReservationStatus.NO_SHOW).setParameter("from", ReservationStatus.CONFIRMED)
                        .setParameter("id", id).executeUpdate());
                if (updated != 1) {
                    slots.release();
                    continue;
                }
                marked++;
                releases.execute(() -> {
                    try {
                        release(id);
                    } finally {
                        slots.release();
                    }
                });
            }
        }
        return marked;
    }

    /** Design Doc 4.4: the status is committed first, then the hold is released. */
    private void release(String id) {
        try {
            fleet.releaseHold(id, RELEASE_TIMEOUT);
        } catch (FleetClient.FleetException e) {
            // Not retried: the reservation is no longer CONFIRMED. The hold is an orphan, never a double booking.
            log.error("ReleaseHold failed for no-show reservation {}", id, e);
        }
    }

    /** One round of the job. It must not throw: a ScheduledExecutorService drops a task that does. */
    void round() {
        try {
            int marked = mark();
            if (marked > 0) {
                log.info("marked {} no-show reservation(s)", marked);
            }
        } catch (RuntimeException e) {
            log.error("the no-show job failed; next try in {} s", everySeconds, e);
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
