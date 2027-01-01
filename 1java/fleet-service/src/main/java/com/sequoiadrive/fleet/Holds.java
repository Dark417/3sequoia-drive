package com.sequoiadrive.fleet;

import com.sequoiadrive.common.SqlErrors;
import io.grpc.Context;
import io.grpc.Status;
import jakarta.persistence.EntityManager;
import jakarta.persistence.PersistenceContext;
import jakarta.persistence.TypedQuery;
import java.time.Instant;
import java.time.ZoneOffset;
import java.time.format.DateTimeFormatter;
import java.time.temporal.ChronoUnit;
import java.util.HashSet;
import java.util.List;
import java.util.Objects;
import java.util.Optional;
import org.hibernate.Session;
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

    /** P7: dropoff_location_id names no location. */
    public static class UnknownDropoffException extends NotAllowedException {
        UnknownDropoffException(long locationId) {
            super("location " + locationId + " does not exist");
        }
    }

    /** JPQL, to be followed by a time and ")": the hold `h` ends after it. A one-way hold (P7) has no end until the vehicle has moved. */
    static final String ENDS_AFTER = "(h.dropoffLocationId is not null or h.endAt > ";

    /** P6. {@code codes}: the confirmation codes of the reservations in the way, by start; empty when it is only maintenance. */
    public static class MaintenanceConflictException extends RuntimeException {
        final List<String> codes;

        MaintenanceConflictException(List<String> codes) {
            super("the vehicle is taken during that window");
            this.codes = codes;
        }
    }

    /** P9: a reservation holds the vehicle on these days (00:00Z, ascending). */
    public static class DaysBookedException extends RuntimeException {
        final List<Instant> days;

        DaysBookedException(List<Instant> days) {
            super("a reservation holds the vehicle on some of these days");
            this.days = days;
        }
    }

    @PersistenceContext
    private EntityManager em;
    private final FleetData data;

    Holds(FleetData data) {
        this.data = data;
    }

    /**
     * [SWITCH: HOLD_LOCK] Call it first in a write transaction: until it ends nobody else holds or moves these vehicles. local
     * SQLite: nothing to do, BEGIN IMMEDIATE made this the one writer. dev Postgres (P8): the rows of these vehicles are locked, in
     * the order of their ids (no deadlock), so the writers of one vehicle queue; the constraint on vehicle_holds stays behind it.
     * The same as 2python's db.begin_write.
     *
     * @param where SQL over the columns of `vehicles`, with ? for each of `parameters`
     */
    static void lockVehicles(EntityManager em, String where, Object... parameters) {
        em.unwrap(Session.class).doWork(connection -> SqlErrors.onPostgres(connection,
                "select id from vehicles where " + where + " order by id for update", parameters));
    }

    /** Postgres only: a release of this hold at the same moment is over before the transaction reads it, or waits for it. */
    private void lockHold(String reservationId) {
        em.unwrap(Session.class).doWork(connection -> SqlErrors.onPostgres(connection,
                "select id from vehicle_holds where reservation_id = ? for update", reservationId));
    }

    /**
     * Check and insert in one transaction. {@code replaces} (P6): the key of the hold the caller will release next; it is no
     * overlap. Same vehicle, or same class and location. [SWITCH: HOLD_LOCK] local SQLite: every connection begins its transaction
     * with BEGIN IMMEDIATE (transaction_mode=IMMEDIATE in application.properties), so writers are serialised across
     * threads and processes before the check. dev Postgres (P8): an exclusion constraint rejects the overlapping row.
     *
     * @param locationId P7: where the caller thinks the vehicle is; it may have moved since the price was asked for. Null: not checked
     * @param dropoffLocationId P7: a one-way rental, unless it is null or the vehicle is there already
     */
    @Transactional
    public void create(long vehicleId, Instant startAt, Instant endAt, String reservationId, String confirmationCode, String replaces,
            Long locationId, Long dropoffLocationId) {
        if (!endAt.isAfter(startAt)) {
            throw new IllegalArgumentException("end_at must be after start_at");
        }
        lockVehicles(em, "id = ?", vehicleId);
        lockHold(reservationId);
        VehicleHold same = find(reservationId);
        checkCallerIsThere();
        if (same != null) {
            if (same.getVehicleId() == vehicleId && same.getStartAt().equals(startAt) && same.getEndAt().equals(endAt)
                    && Objects.equals(same.getDropoffLocationId(),
                            data.oneWayTo(em.find(Vehicle.class, vehicleId).getLocation().getId(), dropoffLocationId))) {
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
        if (locationId != null && !locationId.equals(vehicle.getLocation().getId())) {
            throw new NotAllowedException("vehicle " + vehicleId + " is not at location " + locationId + " any more");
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
        Long oneWayTo = data.oneWayTo(vehicle.getLocation().getId(), dropoffLocationId);
        if (overlapping(vehicleId, startAt, oneWayTo == null ? endAt : null).stream().anyMatch(h -> !h.getReservationId().equals(replaces))) {
            throw new HoldOverlapException("vehicle " + vehicleId + " is held during that window");
        }
        em.persist(new VehicleHold(vehicleId, startAt, endAt, reservationId, confirmationCode, oneWayTo));
    }

    /**
     * P7, the return of a one-way rental: the vehicle belongs to the drop-off location, and the hold ends like any other. The two in
     * one transaction, so no booking sees only one of them. Nothing to do when there is no such hold or it was done before.
     */
    @Transactional
    public void moveVehicle(String reservationId) {
        lockVehicles(em, "id = (select vehicle_id from vehicle_holds where reservation_id = ?)", reservationId);
        VehicleHold hold = find(reservationId);
        if (hold != null && hold.getDropoffLocationId() != null) {
            em.find(Vehicle.class, hold.getVehicleId()).moveTo(em.find(Location.class, hold.getDropoffLocationId()));
            hold.moved();
        }
    }

    /**
     * P6: pick and hold in one write transaction, so twenty at once never get the same vehicle. Answers as
     * {@link FleetData#classOffer}; the same reservation_id and window again: the vehicle already held.
     */
    @Transactional
    public Optional<FleetData.Offer> createClass(long locationId, String vehicleClass, Instant startAt, Instant endAt, String reservationId,
            String confirmationCode, Long dropoffLocationId) {
        // Every company vehicle of the class there: the next caller, and a retry of this key, read what this one wrote.
        lockVehicles(em, "location_id = ? and vehicle_class = ? and owner_id is null", locationId, vehicleClass);
        VehicleHold same = find(reservationId);
        checkCallerIsThere();
        if (same != null) {
            if (!same.getStartAt().equals(startAt) || !same.getEndAt().equals(endAt)
                    || !Objects.equals(same.getDropoffLocationId(), data.oneWayTo(locationId, dropoffLocationId))) {
                throw new HoldOverlapException("reservation " + reservationId + " already holds another window");
            }
            if (same.getDailyRateCents() != null) { // idempotent retry: the first answer (PR13-4)
                return Optional.of(new FleetData.Offer(same.getVehicleId(), same.getDailyRateCents(), same.getAirportFeeCents()));
            }
            return Optional.of(data.offer(same.getVehicleId(), locationId, vehicleClass)); // a hold from before PR13-4
        }
        Long oneWayTo = data.oneWayTo(locationId, dropoffLocationId);
        Optional<FleetData.Offer> offer = data.classOffer(locationId, vehicleClass, startAt, endAt, oneWayTo);
        offer.ifPresent(o -> {
            VehicleHold hold = new VehicleHold(o.vehicleId(), startAt, endAt, reservationId, confirmationCode, oneWayTo);
            hold.answered(o.dailyRateCents(), o.airportFeeCents());
            em.persist(hold);
        });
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

    /** The holds in the way, by start. Half-open windows: back to back is not an overlap. {@code endAt} null (P7): without an end. */
    private List<VehicleHold> overlapping(long vehicleId, Instant startAt, Instant endAt) {
        TypedQuery<VehicleHold> query = em.createQuery("select h from VehicleHold h where h.vehicleId = :v"
                        + (endAt == null ? "" : " and h.startAt < :endAt") + " and " + ENDS_AFTER + ":startAt) order by h.startAt, h.id", VehicleHold.class)
                .setParameter("v", vehicleId).setParameter("startAt", startAt);
        return (endAt == null ? query : query.setParameter("endAt", endAt)).getResultList();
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
        lockVehicles(em, "id = ?", vehicleId);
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

    private static final DateTimeFormatter DAY = DateTimeFormatter.ISO_LOCAL_DATE.withZone(ZoneOffset.UTC);

    /** P9: one key per vehicle and day, so the same day is never blocked twice. The same as 2python's _block_key. */
    static String blockKey(long vehicleId, Instant day) {
        return "block:" + vehicleId + ":" + DAY.format(day);
    }

    /** P9: the vehicle, when {@code ownerId} owns it; else VehicleNotFoundException (it does not say whose it is). */
    private void hostVehicle(long vehicleId, String ownerId) {
        Vehicle vehicle = em.find(Vehicle.class, vehicleId);
        if (vehicle == null || !ownerId.equals(vehicle.getOwnerId())) {
            throw new VehicleNotFoundException(vehicleId);
        }
    }

    /**
     * P9: an OWNER_BLOCK hold for [day, day + 1) each, under the same lock as {@link #create}, so a booking of the same day and the block
     * never both win. Refused as a whole when a reservation overlaps one of the days; a day blocked already stays as it is.
     *
     * @param days distinct days at 00:00Z, ascending
     */
    @Transactional
    public void blockDays(long vehicleId, String ownerId, List<Instant> days) {
        lockVehicles(em, "id = ?", vehicleId);
        hostVehicle(vehicleId, ownerId);
        List<Instant> booked = days.stream().filter(day -> !em.createQuery("select h.id from VehicleHold h where h.vehicleId = :v"
                        + " and h.kind = 'RESERVATION' and h.startAt < :endAt and " + ENDS_AFTER + ":startAt)", Long.class)
                .setParameter("v", vehicleId).setParameter("startAt", day).setParameter("endAt", day.plus(1, ChronoUnit.DAYS))
                .setMaxResults(1).getResultList().isEmpty()).toList();
        if (!booked.isEmpty()) {
            throw new DaysBookedException(booked);
        }
        List<String> keys = days.stream().map(day -> blockKey(vehicleId, day)).toList();
        var have = new HashSet<>(em.createQuery("select h.reservationId from VehicleHold h where h.reservationId in :keys", String.class)
                .setParameter("keys", keys).getResultList());
        for (Instant day : days) {
            if (!have.contains(blockKey(vehicleId, day))) {
                em.persist(VehicleHold.ownerBlock(vehicleId, day, day.plus(1, ChronoUnit.DAYS), blockKey(vehicleId, day)));
            }
        }
    }

    /** P9: the days can be booked again; a day that is not blocked changes nothing. */
    @Transactional
    public void unblockDays(long vehicleId, String ownerId, List<Instant> days) {
        lockVehicles(em, "id = ?", vehicleId);
        hostVehicle(vehicleId, ownerId);
        em.createQuery("delete from VehicleHold h where h.kind = 'OWNER_BLOCK' and h.reservationId in :keys")
                .setParameter("keys", days.stream().map(day -> blockKey(vehicleId, day)).toList()).executeUpdate();
    }
}
