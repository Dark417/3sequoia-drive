package com.sequoiadrive.fleet;

import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.Instant;

/** A vehicle is taken for [startAt, endAt). Read here; written only by the gRPC hold path (P4-F2-T1). */
@Entity
@Table(name = "vehicle_holds")
public class VehicleHold {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;
    private Long vehicleId;
    private Instant startAt;
    private Instant endAt;
    private String reservationId;

    protected VehicleHold() {}

    public VehicleHold(long vehicleId, Instant startAt, Instant endAt, String reservationId) {
        this.vehicleId = vehicleId;
        this.startAt = startAt;
        this.endAt = endAt;
        this.reservationId = reservationId;
    }
}
