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
    private String kind; // P6: RESERVATION or MAINTENANCE
    @Convert(converter = UtcDateTimeText.class)
    private Instant createdAt; // P6; null: from before P6

    private String confirmationCode; // P6; null: from before P6, or maintenance

    protected VehicleHold() {}

    /** A reservation's hold; an empty code is none. */
    public VehicleHold(long vehicleId, Instant startAt, Instant endAt, String reservationId, String confirmationCode) {
        this(vehicleId, startAt, endAt, reservationId);
        setConfirmationCode(confirmationCode);
    }

    /** P6: the vehicle is out of service. */
    static VehicleHold maintenance(long vehicleId, Instant startAt, Instant endAt) {
        VehicleHold hold = new VehicleHold(vehicleId, startAt, endAt, "maintenance:" + UUID.randomUUID());
        hold.kind = "MAINTENANCE";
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

    public Long getId() { return id; }
    public String getReservationId() { return reservationId; }
    public String getConfirmationCode() { return confirmationCode; }
    public boolean isReservation() { return kind.equals("RESERVATION"); }
    public long getVehicleId() { return vehicleId; }
    public Instant getStartAt() { return startAt; }
    public Instant getEndAt() { return endAt; }
}
