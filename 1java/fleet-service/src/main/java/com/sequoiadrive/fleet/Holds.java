package com.sequoiadrive.fleet;

import jakarta.persistence.EntityManager;
import jakarta.persistence.PersistenceContext;
import java.time.Instant;
import java.util.List;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** The only place that writes vehicle_holds (Design Doc 4.3, invariant I3). Same rules as 2python's holds.py. */
@Service
public class Holds {
    public static class VehicleNotFoundException extends RuntimeException {
        VehicleNotFoundException(long vehicleId) {
            super(Long.toString(vehicleId));
        }
    }

    /** Another hold overlaps the window, or the reservation_id already holds a different window. */
    public static class HoldOverlapException extends RuntimeException {
        HoldOverlapException(String message) {
            super(message);
        }
    }

    /** P6: the vehicle is retired, or it cannot take the place of the hold it should replace. */
    public static class NotAllowedException extends RuntimeException {
        NotAllowedException(String message) {
            super(message);
        }
    }

    @PersistenceContext
    private EntityManager em;

    /**
     * Check and insert in one transaction. [SWITCH: HOLD_LOCK] local SQLite: every connection begins its transaction
     * with BEGIN IMMEDIATE (transaction_mode=IMMEDIATE in application.properties), so writers are serialised across
     * threads and processes before the check. dev Postgres (P8): an exclusion constraint rejects the overlapping row.
     */
    @Transactional
    public void create(long vehicleId, Instant startAt, Instant endAt, String reservationId) {
        if (!endAt.isAfter(startAt)) {
            throw new IllegalArgumentException("end_at must be after start_at");
        }
        List<VehicleHold> same = em.createQuery("select h from VehicleHold h where h.reservationId = :r", VehicleHold.class)
                .setParameter("r", reservationId).getResultList();
        if (!same.isEmpty()) {
            VehicleHold h = same.get(0);
            if (h.getVehicleId() == vehicleId && h.getStartAt().equals(startAt) && h.getEndAt().equals(endAt)) {
                return; // idempotent retry
            }
            throw new HoldOverlapException("reservation " + reservationId + " already holds another window");
        }
        Vehicle vehicle = em.find(Vehicle.class, vehicleId);
        if (vehicle == null) {
            throw new VehicleNotFoundException(vehicleId);
        }
        if (vehicle.getRetiredAt() != null) {
            throw new NotAllowedException("vehicle " + vehicleId + " is retired");
        }
        // half-open windows: back to back is not an overlap
        boolean taken = !em.createQuery("select h.id from VehicleHold h where h.vehicleId = :v"
                        + " and h.startAt < :endAt and h.endAt > :startAt", Long.class)
                .setParameter("v", vehicleId).setParameter("startAt", startAt).setParameter("endAt", endAt)
                .setMaxResults(1).getResultList().isEmpty();
        if (taken) {
            throw new HoldOverlapException("vehicle " + vehicleId + " is held during that window");
        }
        em.persist(new VehicleHold(vehicleId, startAt, endAt, reservationId));
    }

    /** Delete the reservation's hold; no hold is also success. */
    @Transactional
    public void release(String reservationId) {
        em.createQuery("delete from VehicleHold h where h.reservationId = :r").setParameter("r", reservationId)
                .executeUpdate();
    }
}
