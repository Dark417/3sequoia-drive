package com.sequoiadrive.booking;

import io.grpc.Deadline;
import jakarta.persistence.EntityManager;
import jakarta.persistence.Query;
import java.time.Duration;
import java.time.Instant;
import java.util.HashMap;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.TimeUnit;
import java.util.function.BooleanSupplier;
import java.util.stream.Collectors;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

/**
 * Give a CONFIRMED reservation another hold (P6): other dates, or another vehicle at the counter; the same as 2python's changes.py.
 *
 * <p>Three steps, so that a live reservation always has a hold (docs/proposals/P6 Plan.md 2.1): take the new hold, change the row,
 * release the old hold. Stopping after any step leaves one hold too many, never one too few; the clean-up (P6-F9) takes it away.
 * P7: a new total is authorized after the new hold, and the old authorization is given back with the old hold, by the same rule.
 */
@Service
public class Changes {
    static final Duration AUTHORIZE = Duration.ofSeconds(3); // the bank's time, of a booking too

    private final EntityManager em;
    private final TransactionTemplate tx;
    private final FleetClient fleet;
    private final Undo undo;

    Changes(EntityManager em, TransactionTemplate tx, FleetClient fleet, Undo undo) {
        this.em = em;
        this.tx = tx;
        this.fleet = fleet;
        this.undo = undo;
    }

    /** As below, without a further condition in the UPDATE and at the same price. */
    public Optional<Reservation> replaceHold(Reservation row, String vehicleId, Instant startAt, Instant endAt, Deadline holdBy,
            Deadline commitBy, Map<String, Object> values, BooleanSupplier stillAllowed) {
        return replaceHold(row, vehicleId, startAt, endAt, holdBy, commitBy, values, "", stillAllowed, null);
    }

    /**
     * The changed row; empty when the reservation is not CONFIRMED with `row`'s hold any more, or `onlyIf` does not
     * hold, or `stillAllowed` says no once the write lock is there (nothing is changed then). The exceptions of {@link FleetClient#createHold} are passed on.
     *
     * @param holdBy the limit of CreateHold
     * @param commitBy after this nothing is committed
     * @param onlyIf JPQL that the UPDATE also needs, e.g. {@code " and ..."}; `:vehicle` and the names in `values` can be used
     * @param values property of {@link Reservation} to its new value, besides the vehicle, the hold and the price
     * @param price P7: the new one, which is also authorized; a reservation from before P7 has no card, and stays without an
     *     authorization. Null: it stays. {@link Undo#authorize} passes on its exceptions
     */
    public Optional<Reservation> replaceHold(Reservation row, String vehicleId, Instant startAt, Instant endAt, Deadline holdBy,
            Deadline commitBy, Map<String, Object> values, String onlyIf, BooleanSupplier stillAllowed, Pricing.Price price) {
        return replaceHold(row, vehicleId, startAt, endAt, holdBy, commitBy, values, onlyIf, stillAllowed, price, () -> { });
    }

    /** As above. `held` (P9, PR #15 round 6) runs once the new hold is written; what it throws is passed on, and the new hold is released. */
    public Optional<Reservation> replaceHold(Reservation row, String vehicleId, Instant startAt, Instant endAt, Deadline holdBy,
            Deadline commitBy, Map<String, Object> values, String onlyIf, BooleanSupplier stillAllowed, Pricing.Price price, Runnable held) {
        String attempt = UUID.randomUUID().toString(); // new for every attempt: two at the same time must never share a hold
        String newHold = row.getId() + "#" + attempt;
        try {
            fleet.createHold(vehicleId, startAt, endAt, newHold, row.getConfirmationCode(), row.getHold(), "", row.oneWayTo(), holdBy);
        } catch (FleetClient.FleetException e) {
            if (e.isUnreachable()) { // no answer: fleet may have written the hold all the same
                undo.release(newHold);
            }
            throw e;
        }
        try {
            held.run();
        } catch (RuntimeException e) {
            undo.release(newHold);
            throw e;
        }
        String newKey = price == null || row.getAuthorizationKey() == null ? null : row.getId() + ":auth:" + attempt;
        Map<String, Object> all = new HashMap<>(values);
        if (price != null) {
            all.putAll(Map.of("days", price.days(), "subtotalCents", price.subtotalCents(), "taxCents", price.taxCents(), "totalCents", price.totalCents()));
        }
        if (newKey != null) {
            try {
                long left = commitBy.timeRemaining(TimeUnit.MILLISECONDS);
                if (left <= 0) {
                    throw CommitBy.tooLong("changed", null);
                }
                undo.authorize(newKey, row.getId(), price.totalCents(), row.getPaymentMethod(), Duration.ofMillis(Math.min(left, AUTHORIZE.toMillis())));
            } catch (RuntimeException e) {
                undo.release(newHold);
                throw e;
            }
            all.put("authorizationKey", newKey);
        }
        Reservation[] changed = {null};
        try {
            tx.executeWithoutResult(status -> {
                Reservation now = update(row, newHold, vehicleId, all, onlyIf);
                if (now != null && !stillAllowed.getAsBoolean()) {
                    status.setRollbackOnly();
                    return;
                }
                if (now != null) {
                    if (price != null) {
                        now.setLineItems(price.items());
                        em.flush();
                    }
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
                undo.both(newHold, newKey, row.getId());
            }
        }
        if (changed[0] != null) {
            undo.both(row.getHold(), newKey == null ? null : row.getAuthorizationKey(), row.getId());
        }
        return Optional.ofNullable(changed[0]);
    }

    /** One UPDATE that names the status and the hold it starts from, then the row as it wrote it; null when no row matched. */
    private Reservation update(Reservation row, String newHold, String vehicleId, Map<String, Object> values, String onlyIf) {
        if (!onlyIf.isEmpty()) {
            CommitBy.lockVehicle(em, "id = ?", row.getId(), vehicleId);
        }
        String sets = values.keySet().stream().map(name -> ", r." + name + " = :" + name).collect(Collectors.joining());
        Query update = em.createQuery("update Reservation r set r.holdKey = :newHold, r.vehicleId = :vehicle" + sets
                        + " where r.id = :id and r.status = :confirmed and coalesce(r.holdKey, r.id) = :oldHold" + onlyIf)
                .setParameter("newHold", newHold).setParameter("vehicle", vehicleId).setParameter("id", row.getId())
                .setParameter("confirmed", ReservationStatus.CONFIRMED).setParameter("oldHold", row.getHold());
        values.forEach(update::setParameter);
        return update.executeUpdate() == 1 ? em.find(Reservation.class, row.getId()) : null;
    }
}
