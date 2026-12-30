package com.sequoiadrive.booking;

import java.time.Duration;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

/**
 * The calls to fleet and payment that may fail: what they leave behind is an orphan for the hourly clean-up ({@link Orphans}), never a
 * double booking or money taken twice. 2python has them in changes.py.
 */
@Service
class Undo {
    private static final Logger log = LoggerFactory.getLogger(Undo.class);
    static final Duration TIMEOUT = Duration.ofSeconds(1);

    private final FleetClient fleet;
    private final PaymentClient payments;

    Undo(FleetClient fleet, PaymentClient payments) {
        this.fleet = fleet;
        this.payments = payments;
    }

    void release(String hold) {
        try {
            fleet.releaseHold(hold, TIMEOUT);
        } catch (FleetClient.FleetException e) {
            log.warn("ReleaseHold failed for {}", hold, e);
        }
    }

    void giveBack(String authorizationKey, String reservationId) {
        try {
            payments.voidAuthorization(authorizationKey, reservationId, TIMEOUT);
        } catch (PaymentClient.PaymentException e) {
            log.warn("Void failed for {}", authorizationKey, e);
        }
    }

    /** @param authorizationKey null: there is none */
    void both(String hold, String authorizationKey, String reservationId) {
        atOnce(() -> release(hold), () -> {
            if (authorizationKey != null) {
                giveBack(authorizationKey, reservationId);
            }
        });
    }

    /** DeclinedException or PaymentException: nothing stays authorized under `key`, however late the bank answers. */
    void authorize(String key, String reservationId, long amountCents, String card, Duration timeout) {
        try {
            payments.authorize(key, reservationId, amountCents, card, timeout);
        } catch (PaymentClient.PaymentException e) { // no answer, or a strange one: it may be written all the same
            giveBack(key, reservationId);
            throw e;
        }
    }

    /** Runs them at the same time and waits for both; they must not throw. */
    static void atOnce(Runnable one, Runnable other) {
        try (ExecutorService threads = Executors.newVirtualThreadPerTaskExecutor()) { // close() waits
            threads.execute(one);
            threads.execute(other);
        }
    }
}
