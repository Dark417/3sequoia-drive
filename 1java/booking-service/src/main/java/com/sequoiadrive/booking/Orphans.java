package com.sequoiadrive.booking;

import com.sequoiadrive.payment.v1.OpenAuthorization;
import java.time.Clock;
import java.time.Duration;
import java.util.Set;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;
import java.util.function.IntSupplier;
import java.util.stream.Collectors;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.SmartLifecycle;
import org.springframework.stereotype.Service;

/**
 * The hourly clean-up (P6, card D8): release the holds in fleet that no live reservation relies on; the same as 2python's
 * booking_service/orphans.py. booking writes the hold before the row and releases it after the row (Design Doc 4.4), so a stop in
 * between leaves a hold too many. Maintenance is never in the list fleet gives. P7: it also gives back the authorizations in payment
 * that no reservation relies on.
 */
@Service
public class Orphans implements SmartLifecycle {
    private static final Logger log = LoggerFactory.getLogger(Orphans.class);
    static final Duration OLDER_THAN = Duration.ofMinutes(10); // far more than any booking or change takes between the hold and the row
    static final Duration ROUND_TIME = Duration.ofSeconds(60); // what is left then waits for the next hour
    static final Duration CALL_TIMEOUT = Duration.ofSeconds(3);

    private final Reservations reservations;
    private final FleetClient fleet;
    private final PaymentClient payments;
    private final Clock clock;
    private final long everySeconds;
    private volatile ScheduledExecutorService job;
    /**
     * Where the next round of {@link #voidAuthorizations} begins: the page it was at when the last one stopped, "" after the end (PR #14
     * round 7). Without it, the authorizations still in use at the start of the list used up every round, and the orphans after them stayed.
     */
    private volatile String voidPage = "";

    Orphans(Reservations reservations, FleetClient fleet, PaymentClient payments, Clock clock, @Value("${orphans.every-seconds}") long everySeconds) {
        this.reservations = reservations;
        this.fleet = fleet;
        this.payments = payments;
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

    /** P7: how many authorizations were given back. As {@link #release}; a PaymentException ends the round. */
    int voidAuthorizations(Duration roundTime) {
        long stopAt = System.nanoTime() + roundTime.toNanos();
        int voided = 0;
        String page = voidPage;
        do {
            // payment first, then our own rows, for the same reason as above
            voidPage = page; // a stop inside this page lists it again: what was given back is no longer in it
            PaymentClient.OpenPage found = payments.openAuthorizations(clock.instant().minus(OLDER_THAN), page);
            Set<String> reliedOn = reservations.reliedOnAuthorizations(
                    found.authorizations().stream().map(OpenAuthorization::getReservationId).collect(Collectors.toSet()));
            for (OpenAuthorization a : found.authorizations()) {
                if (reliedOn.contains(a.getAuthorizationKey())) {
                    continue;
                }
                if (System.nanoTime() - stopAt >= 0) {
                    return voided;
                }
                payments.voidAuthorization(a.getAuthorizationKey(), a.getReservationId(), CALL_TIMEOUT);
                voided++;
            }
            page = found.next();
            voidPage = page; // "" after the end: the next round starts again from the beginning
        } while (!page.isEmpty() && System.nanoTime() - stopAt < 0);
        return voided;
    }

    /** One round of the job; fleet can be down and payment not, so they are two. */
    void round() {
        round("hold", () -> release(ROUND_TIME));
        if (!Thread.currentThread().isInterrupted()) {
            round("authorization", () -> voidAuthorizations(ROUND_TIME));
        }
    }

    /** It must not throw: a ScheduledExecutorService drops a task that does. */
    private void round(String what, IntSupplier cleanUp) {
        try {
            int released = cleanUp.getAsInt();
            if (released > 0) {
                log.info("released {} orphan {}(s)", released, what);
            }
        } catch (RuntimeException e) {
            if (Thread.currentThread().isInterrupted()) {
                log.info("the orphan clean-up stopped with the service");
                return;
            }
            log.error("the orphan clean-up failed ({}s); next try in {} s", what, everySeconds, e);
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
