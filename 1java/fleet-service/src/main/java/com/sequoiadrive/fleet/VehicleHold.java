package com.sequoiadrive.fleet;

import jakarta.persistence.Convert;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.Instant;

/** A vehicle is taken for [startAt, endAt). Written only by {@link Holds#create} (gRPC CreateHold). */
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
    private String reservationId;

    protected VehicleHold() {}

    public VehicleHold(long vehicleId, Instant startAt, Instant endAt, String reservationId) {
        this.vehicleId = vehicleId;
        this.startAt = startAt;
        this.endAt = endAt;
        this.reservationId = reservationId;
    }

    public long getVehicleId() { return vehicleId; }
    public Instant getStartAt() { return startAt; }
    public Instant getEndAt() { return endAt; }
}
