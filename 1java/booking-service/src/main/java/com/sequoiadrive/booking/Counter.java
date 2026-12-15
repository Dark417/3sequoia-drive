package com.sequoiadrive.booking;

import com.sequoiadrive.common.BusinessException;
import jakarta.persistence.EntityManager;
import jakarta.persistence.Query;
import java.time.Instant;
import java.util.Optional;
import java.util.function.Supplier;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

/**
 * What Staff do to a reservation (P5): find, pick-up and return; the same as 2python's booking_service/counter.py.
 * Every status change is one UPDATE that names the status it starts from, so of two at the same time only one changes a row.
 */
@Service
public class Counter {
    static final int MAX_FUEL = 8;

    private final EntityManager em;
    private final TransactionTemplate tx;

    Counter(EntityManager em, TransactionTemplate tx) {
        this.em = em;
        this.tx = tx;
    }

    /** Any customer's reservation with that code. */
    public Optional<Reservation> find(String confirmationCode) {
        return em.createQuery("select r from Reservation r where r.confirmationCode = :c", Reservation.class)
                .setParameter("c", confirmationCode).getResultList().stream().findFirst();
    }

    public Reservation pickUp(String code, int odometer, int fuel, Instant now) {
        checkReadings(odometer, fuel);
        return change(code, ReservationStatus.CONFIRMED, () -> em.createQuery("update Reservation r set r.status = :to, r.pickedUpAt = :now,"
                        + " r.odometerOut = :odometer, r.fuelOut = :fuel where r.confirmationCode = :c and r.status = :from")
                .setParameter("to", ReservationStatus.ACTIVE), odometer, fuel, now);
    }

    public Reservation returnVehicle(String code, int odometer, int fuel, Instant now) {
        checkReadings(odometer, fuel);
        Reservation row = find(code).orElseThrow(() -> notFound(code));
        if (row.getStatus() != ReservationStatus.ACTIVE) {
            throw invalidTransition();
        }
        if (odometer < row.getOdometerOut()) { // fixed since pick-up, so reading it before the UPDATE is safe
            throw invalidReading();
        }
        long lateFee = LateFee.cents(row.getReturnAt(), now, row.getDailyRateCents());
        return change(code, ReservationStatus.ACTIVE, () -> em.createQuery("update Reservation r set r.status = :to, r.returnedAt = :now,"
                        + " r.odometerIn = :odometer, r.fuelIn = :fuel, r.lateFeeCents = :late, r.finalTotalCents = :total"
                        + " where r.confirmationCode = :c and r.status = :from")
                .setParameter("to", ReservationStatus.COMPLETED)
                .setParameter("late", lateFee).setParameter("total", row.getTotalCents() + lateFee), odometer, fuel, now);
    }

    private Reservation change(String code, ReservationStatus from, Supplier<Query> update, int odometer, int fuel, Instant now) {
        // Java/Spring-specific: the query is made inside the transaction, or it belongs to an EntityManager without one.
        return tx.execute(status -> {
            int updated = update.get().setParameter("c", code).setParameter("from", from)
                    .setParameter("odometer", odometer).setParameter("fuel", fuel).setParameter("now", now).executeUpdate();
            // Read before the commit, as 2python's UPDATE ... RETURNING: afterwards another Staff member may have changed it again.
            Reservation row = find(code).orElseThrow(() -> notFound(code));
            if (updated != 1) {
                throw invalidTransition();
            }
            return row;
        });
    }

    private static void checkReadings(int odometer, int fuel) {
        if (odometer < 0 || fuel < 0 || fuel > MAX_FUEL) {
            throw invalidReading();
        }
    }

    private static BusinessException invalidReading() {
        return new BusinessException("INVALID_READING", "the odometer or fuel reading is not possible");
    }

    private static BusinessException notFound(String code) {
        return new BusinessException("RESERVATION_NOT_FOUND", "no reservation '" + code + "'");
    }

    private static BusinessException invalidTransition() {
        return new BusinessException("INVALID_TRANSITION", "the reservation's status does not allow this");
    }
}
