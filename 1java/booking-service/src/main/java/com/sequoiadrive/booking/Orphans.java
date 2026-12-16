package com.sequoiadrive.booking;

import java.time.Clock;
import java.time.Duration;
import java.util.Set;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;
import java.util.stream.Collectors;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.SmartLifecycle;
import org.springframework.stereotype.Service;

/**
 * The hourly clean-up (P6, card D8): release the holds in fleet that no live reservation relies on; the same as 2python's
 * booking_service/orphans.py. booking writes the hold before the row and releases it after the row (Design Doc 4.4), so a stop in
 * between leaves a hold too many. Maintenance is never in the list fleet gives.
 */
@Service
public class Orphans implements SmartLifecycle {
    private static final Logger log = LoggerFactory.getLogger(Orphans.class);
    static final Duration OLDER_THAN = Duration.ofMinutes(10); // far more than any booking or change takes between the hold and the row
    static final Duration ROUND_TIME = Duration.ofSeconds(60); // what is left then waits for the next hour
    static final Duration CALL_TIMEOUT = Duration.ofSeconds(3);

    private final Reservations reservations;
    private final FleetClient fleet;
    private final Clock clock;
    private final long everySeconds;
    private volatile ScheduledExecutorService job;

    Orphans(Reservations reservations, FleetClient fleet, Clock clock, @Value("${orphans.every-seconds}") long everySeconds) {
        this.reservations = reservations;
        this.fleet = fleet;
        this.clock = clock;
        this.everySeconds = everySeconds;
    }

    /** How many were released. A FleetException ends the round; releasing is idempotent, so the next one starts again. */
    int release(Duration roundTime) {
        long stopAt = System.nanoTime() + roundTime.toNanos();
        int released = 0;
        String page = "";
        do {
            // fleet first, then our own rows: a hold in this list is old, so its reservation is written, or never will be
            FleetClient.HoldPage found = fleet.listReservationHolds(clock.instant().minus(OLDER_THAN), page, CALL_TIMEOUT);
            Set<String> live = reservations.liveHolds(found.holds().stream().map(h -> h.split("#", 2)[0]).collect(Collectors.toSet()));
            for (String hold : found.holds()) {
                if (live.contains(hold)) {
                    continue;
                }
                if (System.nanoTime() - stopAt >= 0) {
                    return released;
                }
                fleet.releaseHold(hold, CALL_TIMEOUT);
                released++;
            }
            page = found.next();
        } while (!page.isEmpty() && System.nanoTime() - stopAt < 0);
        return released;
    }

    /** One round of the job. It must not throw: a ScheduledExecutorService drops a task that does. */
    void round() {
        try {
            int released = release(ROUND_TIME);
            if (released > 0) {
                log.info("released {} orphan hold(s)", released);
            }
        } catch (RuntimeException e) {
            if (Thread.currentThread().isInterrupted()) {
                log.info("the orphan clean-up stopped with the service");
                return;
            }
            log.error("the orphan clean-up failed; next try in {} s", everySeconds, e);
        }
    }

    @Override
    public void start() {
        job = Executors.newSingleThreadScheduledExecutor(Thread.ofPlatform().name("orphans").daemon().factory());
        job.scheduleWithFixedDelay(this::round, everySeconds, everySeconds, TimeUnit.SECONDS);
    }

    /** A round in progress is interrupted, not finished: it may take a minute, and the next one starts again. */
    @Override
    public void stop() {
        ScheduledExecutorService running = job;
        if (running == null) {
            return;
        }
        running.shutdownNow();
        try {
            running.awaitTermination(5, TimeUnit.SECONDS);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
        job = null;
    }

    @Override
    public boolean isRunning() {
        return job != null;
    }
}
