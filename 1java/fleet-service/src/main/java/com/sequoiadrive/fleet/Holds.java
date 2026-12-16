package com.sequoiadrive.fleet;

import io.grpc.Context;
import io.grpc.Status;
import jakarta.persistence.EntityManager;
import jakarta.persistence.PersistenceContext;
import java.time.Instant;
import java.util.List;
import java.util.Optional;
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
    private final FleetData data;

    Holds(FleetData data) {
        this.data = data;
    }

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
        VehicleHold same = find(reservationId);
        checkCallerIsThere();
        if (same != null) {
            if (same.getVehicleId() == vehicleId && same.getStartAt().equals(startAt) && same.getEndAt().equals(endAt)) {
                if (!confirmationCode.isEmpty()) { // booking had to draw another one
                    same.setConfirmationCode(confirmationCode);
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

    /**
     * P6: pick and hold in one write transaction, so twenty at once never get the same vehicle. Answers as
     * {@link FleetData#classOffer}; the same reservation_id and window again: the vehicle already held.
     */
    @Transactional
    public Optional<FleetData.Offer> createClass(long locationId, String vehicleClass, Instant startAt, Instant endAt, String reservationId,
            String confirmationCode) {
        VehicleHold same = find(reservationId);
        checkCallerIsThere();
        if (same != null) {
            if (!same.getStartAt().equals(startAt) || !same.getEndAt().equals(endAt)) {
                throw new HoldOverlapException("reservation " + reservationId + " already holds another window");
            }
            Integer rate = data.classDailyRate(locationId, vehicleClass);
            return Optional.of(new FleetData.Offer(same.getVehicleId(), rate == null ? 0 : rate)); // idempotent retry
        }
        Optional<FleetData.Offer> offer = data.classOffer(locationId, vehicleClass, startAt, endAt);
        offer.ifPresent(o -> em.persist(new VehicleHold(o.vehicleId(), startAt, endAt, reservationId, confirmationCode)));
        return offer;
    }

    /**
     * Call it with the write lock held. A caller whose deadline passed during the wait for the lock has sent its ReleaseHold, which may
     * have gone first and found nothing: the hold would stay (review PR #12, round 5). From here on a ReleaseHold waits for this transaction.
     */
    private static void checkCallerIsThere() {
        if (Context.current().isCancelled()) { // also true once the deadline of the call is over
            throw Status.CANCELLED.withDescription("the caller gave up; nothing is held").asRuntimeException();
        }
    }

    private VehicleHold find(String reservationId) {
        return em.createQuery("select h from VehicleHold h where h.reservationId = :r", VehicleHold.class)
                .setParameter("r", reservationId).getResultStream().findFirst().orElse(null);
    }

    /** The holds in the way, by start. Half-open windows: back to back is not an overlap. */
    private List<VehicleHold> overlapping(long vehicleId, Instant startAt, Instant endAt) {
        return em.createQuery("select h from VehicleHold h where h.vehicleId = :v and h.startAt < :endAt and h.endAt > :startAt"
                        + " order by h.startAt, h.id", VehicleHold.class)
                .setParameter("v", vehicleId).setParameter("startAt", startAt).setParameter("endAt", endAt).getResultList();
    }

    static final int HOLDS_PER_PAGE = 500;

    /** Hold keys in the order they were created; {@code next}: {@code after} of the next page, null on the last. */
    record Page(List<String> keys, Long next) {}

    /** P6, for booking's clean-up: one page of the reservation holds created before that time, or of unknown age (from before P6). */
    @Transactional(readOnly = true)
    public Page reservationHolds(Instant createdBefore, long after) {
        List<VehicleHold> rows = em.createQuery("select h from VehicleHold h where h.id > :after and h.kind = 'RESERVATION'"
                        + " and (h.createdAt is null or h.createdAt < :before) order by h.id", VehicleHold.class)
                .setParameter("after", after).setParameter("before", createdBefore).setMaxResults(HOLDS_PER_PAGE).getResultList();
        return new Page(rows.stream().map(VehicleHold::getReservationId).toList(),
                rows.size() == HOLDS_PER_PAGE ? rows.get(rows.size() - 1).getId() : null);
    }

    /** P6, card D4: the same overlap check and the same lock as {@link #create}. Its {@link #maintenanceId}. */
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
        return maintenanceId(row.getReservationId());
    }

    private static final int ID_DIGITS = 15; // hexadecimal, 60 bits: within the ids Ids.parse accepts

    /**
     * The id of a maintenance for the API, from the random UUID in its key. Not the row's id: SQLite gives the highest one out
     * again after a delete, and an old id would then end a new maintenance (review PR #13, finding 1).
     */
    static long maintenanceId(String key) {
        return Long.parseLong(key.substring("maintenance:".length()).replace("-", "").substring(0, ID_DIGITS), 16);
    }

    /** False when there is none with this id; the hold of a reservation is never one. */
    @Transactional
    public boolean endMaintenance(long id) {
        String digits = String.format("%0" + ID_DIGITS + "x", id);
        if (digits.length() > ID_DIGITS) {
            return false;
        }
        String key = "maintenance:" + digits.substring(0, 8) + "-" + digits.substring(8, 12) + "-" + digits.substring(12);
        return em.createQuery("delete from VehicleHold h where h.reservationId like :key and h.kind = 'MAINTENANCE'").setParameter("key", key + "%")
                .executeUpdate() == 1;
    }

    /** Delete the reservation's hold; no hold is also success. */
    @Transactional
    public void release(String reservationId) {
        em.createQuery("delete from VehicleHold h where h.reservationId = :r and h.kind = 'RESERVATION'").setParameter("r", reservationId)
                .executeUpdate();
    }
}
