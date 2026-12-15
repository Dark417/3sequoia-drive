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

    /** P6. {@code codes}: the confirmation codes of the reservations in the way, by start; empty when it is only maintenance. */
    public static class MaintenanceConflictException extends RuntimeException {
        final List<String> codes;

        MaintenanceConflictException(List<String> codes) {
            super("the vehicle is taken during that window");
            this.codes = codes;
        }
    }

    @PersistenceContext
    private EntityManager em;

    /**
     * Check and insert in one transaction. {@code replaces} (P6): the key of the hold the caller will release next; it is no
     * overlap. Same vehicle, or same class and location. [SWITCH: HOLD_LOCK] local SQLite: every connection begins its transaction
     * with BEGIN IMMEDIATE (transaction_mode=IMMEDIATE in application.properties), so writers are serialised across
     * threads and processes before the check. dev Postgres (P8): an exclusion constraint rejects the overlapping row.
     */
    @Transactional
    public void create(long vehicleId, Instant startAt, Instant endAt, String reservationId, String confirmationCode, String replaces) {
        if (!endAt.isAfter(startAt)) {
            throw new IllegalArgumentException("end_at must be after start_at");
        }
        List<VehicleHold> same = em.createQuery("select h from VehicleHold h where h.reservationId = :r", VehicleHold.class)
                .setParameter("r", reservationId).getResultList();
        if (!same.isEmpty()) {
            VehicleHold h = same.get(0);
            if (h.getVehicleId() == vehicleId && h.getStartAt().equals(startAt) && h.getEndAt().equals(endAt)) {
                if (!confirmationCode.isEmpty()) { // booking had to draw another one
                    h.setConfirmationCode(confirmationCode);
                }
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
        if (!replaces.isEmpty()) {
            boolean fits = !em.createQuery("select h.id from VehicleHold h join Vehicle v on v.id = h.vehicleId where h.reservationId = :r"
                            + " and h.kind = 'RESERVATION' and v.vehicleClass = :c and v.location.id = :l", Long.class)
                    .setParameter("r", replaces).setParameter("c", vehicle.getVehicleClass()).setParameter("l", vehicle.getLocation().getId())
                    .getResultList().isEmpty();
            if (!fits) {
                throw new NotAllowedException("vehicle " + vehicleId + " cannot take the place of hold " + replaces);
            }
        }
        if (overlapping(vehicleId, startAt, endAt).stream().anyMatch(h -> !h.getReservationId().equals(replaces))) {
            throw new HoldOverlapException("vehicle " + vehicleId + " is held during that window");
        }
        em.persist(new VehicleHold(vehicleId, startAt, endAt, reservationId, confirmationCode));
    }

    /** The holds in the way, by start. Half-open windows: back to back is not an overlap. */
    private List<VehicleHold> overlapping(long vehicleId, Instant startAt, Instant endAt) {
        return em.createQuery("select h from VehicleHold h where h.vehicleId = :v and h.startAt < :endAt and h.endAt > :startAt"
                        + " order by h.startAt, h.id", VehicleHold.class)
                .setParameter("v", vehicleId).setParameter("startAt", startAt).setParameter("endAt", endAt).getResultList();
    }

    /** P6, card D4: the same overlap check and the same lock as {@link #create}. The id of the row. */
    @Transactional
    public long addMaintenance(long vehicleId, Instant startAt, Instant endAt) {
        if (em.find(Vehicle.class, vehicleId) == null) {
            throw new VehicleNotFoundException(vehicleId);
        }
        List<VehicleHold> inTheWay = overlapping(vehicleId, startAt, endAt);
        if (!inTheWay.isEmpty()) {
            throw new MaintenanceConflictException(inTheWay.stream().filter(VehicleHold::isReservation)
                    .map(h -> h.getConfirmationCode() != null ? h.getConfirmationCode() : h.getReservationId()).toList());
        }
        VehicleHold row = VehicleHold.maintenance(vehicleId, startAt, endAt);
        em.persist(row);
        return row.getId();
    }

    /** False when there is none with this id; the hold of a reservation is never one. */
    @Transactional
    public boolean endMaintenance(long id) {
        return em.createQuery("delete from VehicleHold h where h.id = :id and h.kind = 'MAINTENANCE'").setParameter("id", id)
                .executeUpdate() == 1;
    }

    /** Delete the reservation's hold; no hold is also success. */
    @Transactional
    public void release(String reservationId) {
        em.createQuery("delete from VehicleHold h where h.reservationId = :r and h.kind = 'RESERVATION'").setParameter("r", reservationId)
                .executeUpdate();
    }
}
