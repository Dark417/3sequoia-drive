package com.sequoiadrive.booking;

import com.sequoiadrive.common.BusinessException;
import io.grpc.Deadline;
import jakarta.persistence.EntityManager;
import jakarta.persistence.Query;
import java.time.Duration;
import java.time.Instant;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.TimeUnit;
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
    // The calls and the commit of a swap (P6), as createReservation: below the gateway's 10 s.
    static final Duration SWAP_HOLD = Duration.ofSeconds(4);
    static final Duration SWAP = Duration.ofSeconds(8); // with the release of the old hold (1 s) below the gateway's 10 s

    private final EntityManager em;
    private final TransactionTemplate tx;
    private final Changes changes;

    Counter(EntityManager em, TransactionTemplate tx, Changes changes) {
        this.em = em;
        this.tx = tx;
        this.changes = changes;
    }

    /** Any customer's reservation with that code. */
    public Optional<Reservation> find(String confirmationCode) {
        return em.createQuery("select r from Reservation r where r.confirmationCode = :c", Reservation.class)
                .setParameter("c", confirmationCode).getResultList().stream().findFirst();
    }

    /**
     * @param vehicleId P6: hand over this vehicle; null, or the assigned one, is no swap. A swap also passes on the exceptions of
     *     {@link FleetClient#createHold}. P7, card PR14-R2-1: an early pick-up of a one-way rental throws
     *     {@link FleetClient.VehicleUnavailableException} while another CONFIRMED reservation of the vehicle starts before it and ends after now.
     */
    public Reservation pickUp(String code, int odometer, int fuel, Instant now, String vehicleId) {
        checkReadings(odometer, fuel);
        Deadline commitBy = Deadline.after(SWAP.toMillis(), TimeUnit.MILLISECONDS); // before the first read: it may wait for a connection, too
        Deadline holdBy = Deadline.after(SWAP_HOLD.toMillis(), TimeUnit.MILLISECONDS);
        Reservation row = read(code, ReservationStatus.CONFIRMED);
        // Card PR14-R2-1: a one-way vehicle picked up early leaves now, so no booking before this one may still need it here.
        boolean inTime = !row.oneWayTo().isEmpty() && now.isBefore(row.getPickupAt());
        if (vehicleId != null && !vehicleId.equals(row.getVehicleId())) {
            return swap(row, vehicleId, inTime, now, holdBy, commitBy,
                    Map.of("status", ReservationStatus.ACTIVE, "pickedUpAt", now, "odometerOut", odometer, "fuelOut", fuel));
        }
        try {
            return change(code, ReservationStatus.CONFIRMED, () -> {
                CommitBy.lockVehicle(em, "confirmation_code = ?", code, null); // the conditions below read the vehicle's other reservations
                return em.createQuery("update Reservation r set r.status = :to, r.pickedUpAt = :now,"
                            + " r.odometerOut = :odometer, r.fuelOut = :fuel where r.confirmationCode = :c and r.status = :from"
                            + " and not exists (select 1 from Reservation o where o.vehicleId = r.vehicleId and o.status = :to)" // VEHICLE_NOT_RETURNED
                            + (inTime ? NO_BOOKING_BEFORE.formatted("r.vehicleId", ":from", ":now") : ""))
                    .setParameter("to", ReservationStatus.ACTIVE);
            }, odometer, fuel, now);
        } catch (BusinessException e) {
            if (inTime && "VEHICLE_NOT_RETURNED".equals(e.getExtensions().get("code")) && bookedBefore(row, row.getVehicleId(), now)) {
                throw new FleetClient.VehicleUnavailableException(row.getVehicleId()); // VEHICLE_UNAVAILABLE comes first (the contract's order)
            }
            throw e;
        }
    }

    /** P7, card PR14-R2-1: no other CONFIRMED reservation of the vehicle starts before r and ends after now; as 2python's no_booking_before. */
    static final String NO_BOOKING_BEFORE = " and not exists (select 1 from Reservation b where b.vehicleId = %s and b.status = %s and b.id <> r.id"
            + " and b.pickupAt < r.pickupAt and b.returnAt > %s)";

    private boolean bookedBefore(Reservation row, String vehicleId, Instant now) {
        return em.createQuery("select count(b) from Reservation b where b.vehicleId = :v and b.status = :confirmed and b.id <> :id"
                        + " and b.pickupAt < :pickup and b.returnAt > :now", Long.class)
                .setParameter("v", vehicleId).setParameter("confirmed", ReservationStatus.CONFIRMED).setParameter("id", row.getId())
                .setParameter("pickup", row.getPickupAt()).setParameter("now", now).getSingleResult() > 0;
    }

    private Reservation swap(Reservation row, String vehicleId, boolean inTime, Instant now, Deadline holdBy, Deadline commitBy,
            Map<String, Object> values) {
        if (row.getBookedClass() == null) {
            throw invalidSwap();
        }
        try {
            return changes.replaceHold(row, vehicleId, row.getPickupAt(), row.getReturnAt(),
                            holdBy, commitBy, values,
                            " and not exists (select 1 from Reservation o where o.vehicleId = :vehicle and o.status = :status)"
                                    + (inTime ? NO_BOOKING_BEFORE.formatted(":vehicle", ":confirmed", ":pickedUpAt") : ""), () -> true, null)
                    // booked before; not back; or cancelled, handed over or given other dates at the same moment
                    .orElseThrow(() -> inTime && bookedBefore(row, vehicleId, now) ? new FleetClient.VehicleUnavailableException(vehicleId)
                            : isOut(vehicleId) ? notReturned() : invalidTransition());
        } catch (FleetClient.HoldNotAllowedException | FleetClient.VehicleNotFoundException e) {
            throw invalidSwap();
        }
    }

    /** Another reservation has this vehicle and is still ACTIVE. */
    private boolean isOut(String vehicleId) {
        return em.createQuery("select count(r) from Reservation r where r.vehicleId = :v and r.status = :active", Long.class)
                .setParameter("v", vehicleId).setParameter("active", ReservationStatus.ACTIVE).getSingleResult() > 0;
    }

    private Reservation read(String code, ReservationStatus status) {
        Reservation row = find(code).orElseThrow(() -> notFound(code));
        if (row.getStatus() != status) {
            throw invalidTransition();
        }
        return row;
    }

    public Reservation returnVehicle(String code, int odometer, int fuel, Instant now) {
        checkReadings(odometer, fuel);
        Reservation row = read(code, ReservationStatus.ACTIVE);
        if (odometer < row.getOdometerOut()) { // fixed since pick-up, so reading it before the UPDATE is safe
            throw invalidReading();
        }
        long lateFee = LateFee.cents(row.getReturnAt(), now, row.getDailyRateCents());
        return change(code, ReservationStatus.ACTIVE, () -> em.createQuery("update Reservation r set r.status = :to, r.returnedAt = :now,"
                        + " r.odometerIn = :odometer, r.fuelIn = :fuel, r.lateFeeCents = :late, r.finalTotalCents = :total,"
                        + " r.movePending = :moves, r.paymentPending = true"
                        + " where r.confirmationCode = :c and r.status = :from")
                .setParameter("to", ReservationStatus.COMPLETED)
                .setParameter("moves", !row.oneWayTo().isEmpty()) // one-way: fleet has to hear it too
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
                throw row.getStatus() == from ? notReturned() : invalidTransition(); // the status fits, so it is the vehicle (pickUp)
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

    private static BusinessException invalidSwap() {
        return new BusinessException("INVALID_SWAP", "this vehicle cannot be handed over for this reservation");
    }

    private static BusinessException notFound(String code) {
        return new BusinessException("RESERVATION_NOT_FOUND", "no reservation '" + code + "'");
    }

    private static BusinessException notReturned() {
        return new BusinessException("VEHICLE_NOT_RETURNED", "another reservation still has this vehicle");
    }

    private static BusinessException invalidTransition() {
        return new BusinessException("INVALID_TRANSITION", "the reservation's status does not allow this");
    }
}
