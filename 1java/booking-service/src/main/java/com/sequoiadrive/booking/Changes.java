package com.sequoiadrive.booking;

import io.grpc.Deadline;
import jakarta.persistence.EntityManager;
import jakarta.persistence.Query;
import java.time.Duration;
import java.time.Instant;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import java.util.function.BooleanSupplier;
import java.util.stream.Collectors;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

/**
 * Give a CONFIRMED reservation another hold (P6): other dates, or another vehicle at the counter; the same as 2python's changes.py.
 *
 * <p>Three steps, so that a live reservation always has a hold (docs/proposals/P6 Plan.md 2.1): take the new hold, change the row,
 * release the old hold. Stopping after any step leaves one hold too many, never one too few; the clean-up (P6-F9) takes it away.
 */
@Service
public class Changes {
    private static final Logger log = LoggerFactory.getLogger(Changes.class);
    static final Duration UNDO = Duration.ofSeconds(1);

    private final EntityManager em;
    private final TransactionTemplate tx;
    private final FleetClient fleet;

    Changes(EntityManager em, TransactionTemplate tx, FleetClient fleet) {
        this.em = em;
        this.tx = tx;
        this.fleet = fleet;
    }

    /** As below, without a further condition in the UPDATE. */
    public Optional<Reservation> replaceHold(Reservation row, String vehicleId, Instant startAt, Instant endAt, Deadline holdBy,
            Deadline commitBy, Map<String, Object> values, BooleanSupplier stillAllowed) {
        return replaceHold(row, vehicleId, startAt, endAt, holdBy, commitBy, values, "", stillAllowed);
    }

    /**
     * The changed row; empty when the reservation is not CONFIRMED with `row`'s hold any more, or `onlyIf` does not
     * hold, or `stillAllowed` says no once the write lock is there (nothing is changed then). The exceptions of {@link FleetClient#createHold} are passed on.
     *
     * @param holdBy the limit of CreateHold
     * @param commitBy after this nothing is committed
     * @param onlyIf JPQL that the UPDATE also needs, e.g. {@code " and ..."}; `:vehicle` and the names in `values` can be used
     * @param values property of {@link Reservation} to its new value, besides the vehicle and the hold
     */
    public Optional<Reservation> replaceHold(Reservation row, String vehicleId, Instant startAt, Instant endAt, Deadline holdBy,
            Deadline commitBy, Map<String, Object> values, String onlyIf, BooleanSupplier stillAllowed) {
        String newHold = row.getId() + "#" + UUID.randomUUID(); // new for every attempt: two at the same time must never share a hold
        try {
            fleet.createHold(vehicleId, startAt, endAt, newHold, row.getConfirmationCode(), row.getHold(), holdBy);
        } catch (FleetClient.FleetException e) {
            if (e.isUnreachable()) { // no answer: fleet may have written the hold all the same
                release(newHold);
            }
            throw e;
        }
        Reservation[] changed = {null};
        try {
            tx.executeWithoutResult(status -> {
                Reservation now = update(row, newHold, vehicleId, values, onlyIf);
                if (now != null && !stillAllowed.getAsBoolean()) {
                    status.setRollbackOnly();
                    return;
                }
                if (now != null) {
                    CommitBy.limit(em, commitBy, "changed");
                }
                changed[0] = now;
            });
        } catch (RuntimeException e) {
            if (CommitBy.gaveUp(e)) {
                changed[0] = null; // nothing is written
                throw CommitBy.tooLong("changed", e);
            }
            throw e;
        } finally {
            if (changed[0] == null) { // a commit that failed keeps both holds: the row may be written
                release(newHold);
            }
        }
        if (changed[0] != null) {
            release(row.getHold());
        }
        return Optional.ofNullable(changed[0]);
    }

    /** One UPDATE that names the status and the hold it starts from, then the row as it wrote it; null when no row matched. */
    private Reservation update(Reservation row, String newHold, String vehicleId, Map<String, Object> values, String onlyIf) {
        String sets = values.keySet().stream().map(name -> ", r." + name + " = :" + name).collect(Collectors.joining());
        Query update = em.createQuery("update Reservation r set r.holdKey = :newHold, r.vehicleId = :vehicle" + sets
                        + " where r.id = :id and r.status = :confirmed and coalesce(r.holdKey, r.id) = :oldHold" + onlyIf)
                .setParameter("newHold", newHold).setParameter("vehicle", vehicleId).setParameter("id", row.getId())
                .setParameter("confirmed", ReservationStatus.CONFIRMED).setParameter("oldHold", row.getHold());
        values.forEach(update::setParameter);
        return update.executeUpdate() == 1 ? em.find(Reservation.class, row.getId()) : null;
    }

    private void release(String hold) {
        try {
            fleet.releaseHold(hold, UNDO);
        } catch (FleetClient.FleetException e) { // an orphan hold, never a double booking
            log.warn("ReleaseHold failed for {}", hold, e);
        }
    }
}
