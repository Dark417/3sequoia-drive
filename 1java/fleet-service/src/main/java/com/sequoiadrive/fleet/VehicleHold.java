package com.sequoiadrive.fleet;

import jakarta.persistence.Convert;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.Instant;
import java.util.UUID;

/** A vehicle is taken for [startAt, endAt). Written only by {@link Holds}. */
@Entity
@Table(name = "vehicle_holds")
public class VehicleHold {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;
    private Long vehicleId;
    @Convert(converter = UtcDateTimeText.class)
    private Instant startAt;
    @Convert(converter = UtcDateTimeText.class)
    private Instant endAt;
    private String reservationId; // the hold's key: see fleet.proto, "Holds (P6)"
    private String kind; // P6: RESERVATION or MAINTENANCE; P9: OWNER_BLOCK
    @Convert(converter = UtcDateTimeText.class)
    private Instant createdAt; // P6; null: from before P6

    private String confirmationCode; // P6; null: from before P6, or maintenance

    // P7: a one-way rental to this location; until Holds.moveVehicle the hold counts as if it had no end. Null: back where it was, or moved.
    private Long dropoffLocationId;

    // PR13-4 (card = A): a class hold's answer, so that a retry gives the same one. Null: not by class, or from before.
    private Integer dailyRateCents;
    private Integer airportFeeCents;

    protected VehicleHold() {}

    /** A reservation's hold; an empty code is none. */
    public VehicleHold(long vehicleId, Instant startAt, Instant endAt, String reservationId, String confirmationCode, Long dropoffLocationId) {
        this(vehicleId, startAt, endAt, reservationId);
        this.dropoffLocationId = dropoffLocationId;
        setConfirmationCode(confirmationCode);
    }

    /** P6: the vehicle is out of service. */
    static VehicleHold maintenance(long vehicleId, Instant startAt, Instant endAt) {
        VehicleHold hold = new VehicleHold(vehicleId, startAt, endAt, "maintenance:" + UUID.randomUUID());
        hold.kind = "MAINTENANCE";
        return hold;
    }

    /** P9: the host blocked the day [startAt, endAt); {@code key} is one per vehicle and day. */
    static VehicleHold ownerBlock(long vehicleId, Instant startAt, Instant endAt, String key) {
        VehicleHold hold = new VehicleHold(vehicleId, startAt, endAt, key);
        hold.kind = "OWNER_BLOCK";
        return hold;
    }

    private VehicleHold(long vehicleId, Instant startAt, Instant endAt, String reservationId) {
        this.vehicleId = vehicleId;
        this.startAt = startAt;
        this.endAt = endAt;
        this.reservationId = reservationId;
        this.kind = "RESERVATION";
        this.createdAt = Instant.now();
    }

    void setConfirmationCode(String code) { this.confirmationCode = code.isEmpty() ? null : code; }

    /** PR13-4: what CreateClassHold answered. */
    void answered(int dailyRateCents, int airportFeeCents) {
        this.dailyRateCents = dailyRateCents;
        this.airportFeeCents = airportFeeCents;
    }

    /** The vehicle is at its drop-off location: the hold ends at endAt like any other. */
    void moved() { this.dropoffLocationId = null; }

    public Long getDropoffLocationId() { return dropoffLocationId; }
    public Integer getDailyRateCents() { return dailyRateCents; }
    public Integer getAirportFeeCents() { return airportFeeCents; }
    public Long getId() { return id; }
    public String getReservationId() { return reservationId; }
    public String getConfirmationCode() { return confirmationCode; }
    public boolean isReservation() { return kind.equals("RESERVATION"); }
    public long getVehicleId() { return vehicleId; }
    public Instant getStartAt() { return startAt; }
    public Instant getEndAt() { return endAt; }
}
