package com.sequoiadrive.booking;

import jakarta.persistence.Convert;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.Instant;

/** A customer's booking of one vehicle for [pickupAt, returnAt), with the price fixed at booking time. */
@Entity
@Table(name = "reservations")
public class Reservation {
    @Id
    private String id; // UUID, chosen before CreateHold
    private String confirmationCode;
    private String vehicleId; // fleet's id; booking never reads fleet's tables
    private String customerId; // the token's sub
    @Convert(converter = UtcDateTimeText.class)
    private Instant pickupAt;
    @Convert(converter = UtcDateTimeText.class)
    private Instant returnAt;
    @Enumerated(EnumType.STRING)
    private ReservationStatus status;
    private int days;
    private long dailyRateCents;
    private long subtotalCents;
    private long taxCents;
    private long totalCents;
    @Convert(converter = UtcDateTimeText.class)
    private Instant createdAt;
    // P5, the counter: null until pick-up and until return. Fuel is in eighths of a tank.
    @Convert(converter = UtcDateTimeText.class)
    private Instant pickedUpAt;
    @Convert(converter = UtcDateTimeText.class)
    private Instant returnedAt;
    private Integer odometerOut;
    private Integer odometerIn;
    private Integer fuelOut;
    private Integer fuelIn;
    private Long lateFeeCents;
    private Long finalTotalCents;
    private String holdKey; // P6: the key of the hold in fleet this reservation relies on; null: its own id, as at booking time
    private String bookedClass; // P6: a VehicleClass; null: the customer chose this very vehicle

    protected Reservation() {}

    Reservation(String id, String confirmationCode, String vehicleId, String customerId, Instant pickupAt,
            Instant returnAt, Pricing.Price price, Instant createdAt, String bookedClass) {
        this.id = id;
        this.confirmationCode = confirmationCode;
        this.vehicleId = vehicleId;
        this.customerId = customerId;
        this.pickupAt = pickupAt;
        this.returnAt = returnAt;
        this.status = ReservationStatus.CONFIRMED;
        this.days = price.days();
        this.dailyRateCents = price.dailyRateCents();
        this.subtotalCents = price.subtotalCents();
        this.taxCents = price.taxCents();
        this.totalCents = price.totalCents();
        this.createdAt = createdAt;
        this.bookedClass = bookedClass;
    }

    void setConfirmationCode(String confirmationCode) { this.confirmationCode = confirmationCode; }

    /** Only a CONFIRMED reservation can be cancelled or get other dates, and only before pickup. */
    public boolean canChange(Instant now) {
        return status == ReservationStatus.CONFIRMED && now.isBefore(pickupAt);
    }

    public String getId() { return id; }
    public String getConfirmationCode() { return confirmationCode; }
    public String getVehicleId() { return vehicleId; }
    public String getCustomerId() { return customerId; }
    public Instant getPickupAt() { return pickupAt; }
    public Instant getReturnAt() { return returnAt; }
    public ReservationStatus getStatus() { return status; }
    public int getDays() { return days; }
    public long getDailyRateCents() { return dailyRateCents; }
    public long getSubtotalCents() { return subtotalCents; }
    public long getTaxCents() { return taxCents; }
    public long getTotalCents() { return totalCents; }
    public Instant getCreatedAt() { return createdAt; }
    public Instant getPickedUpAt() { return pickedUpAt; }
    public Instant getReturnedAt() { return returnedAt; }
    public Integer getOdometerOut() { return odometerOut; }
    public Integer getOdometerIn() { return odometerIn; }
    public Integer getFuelOut() { return fuelOut; }
    public Integer getFuelIn() { return fuelIn; }
    public Long getLateFeeCents() { return lateFeeCents; }
    public Long getFinalTotalCents() { return finalTotalCents; }

    public String getBookedClass() { return bookedClass; }
    public String getHold() { return holdKey == null ? id : holdKey; }
}
