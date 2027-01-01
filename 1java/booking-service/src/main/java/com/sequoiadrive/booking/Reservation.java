package com.sequoiadrive.booking;

import jakarta.persistence.CollectionTable;
import jakarta.persistence.Convert;
import jakarta.persistence.ElementCollection;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.FetchType;
import jakarta.persistence.Id;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.OrderColumn;
import jakarta.persistence.Table;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import org.hibernate.annotations.Fetch;
import org.hibernate.annotations.FetchMode;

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

    // P7. Where the vehicle was when it was booked, and where it comes back; null on rows from before P7, which have no line items either.
    private String pickupLocationId;
    private String dropoffLocationId;
    private boolean movePending; // a one-way rental is back, and fleet does not know yet where the vehicle belongs now (Pending)
    private String paymentMethod; // a PaymentMethod; null, like the next one, on rows from before P7
    private String authorizationKey; // the authorization in payment this reservation relies on; a change of dates gets a new one
    private String hostId; // P9: the vehicle's host when it was booked; null: a company vehicle
    private String pickupAddress; // P9: the host's pick-up address when it was booked (card D1: shown while CONFIRMED to COMPLETED)
    @Convert(converter = UtcDateTimeText.class)
    private Instant expiresAt; // P9: until when the host can accept a request; null: it did not wait
    private boolean cancelledByHost; // P9: hostCancelReservation (card D7)
    private boolean paymentPending; // has ended, and payment does not know yet
    @ElementCollection(fetch = FetchType.EAGER)
    @Fetch(FetchMode.SUBSELECT) // one further query for a whole list
    @CollectionTable(name = "reservation_line_items", joinColumns = @JoinColumn(name = "reservation_id"))
    @OrderColumn(name = "position")
    private List<LineItem> lineItemRows = new ArrayList<>();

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
        setLineItems(price.items());
    }

    /** P7, for a new row: the locations, the card and the authorization. */
    Reservation withRoute(String pickupLocationId, String dropoffLocationId) {
        this.pickupLocationId = pickupLocationId;
        this.dropoffLocationId = dropoffLocationId;
        return this;
    }

    Reservation withPayment(String paymentMethod, String authorizationKey) {
        this.paymentMethod = paymentMethod;
        this.authorizationKey = authorizationKey;
        return this;
    }

    /** P9, for a new row: a request waits for the host until {@code expiresAt} (cards D3, D4); it is held and authorized already. */
    Reservation asRequest(Instant expiresAt) {
        this.status = ReservationStatus.PENDING;
        this.expiresAt = expiresAt;
        return this;
    }

    /** P9: the customer may cancel a request, too (pickup not passed). */
    public boolean canCancel(Instant now) {
        return (status == ReservationStatus.CONFIRMED || status == ReservationStatus.PENDING) && now.isBefore(pickupAt);
    }

    /** P9, for a new row: the host of the vehicle and the pick-up address; "" for a company vehicle. */
    Reservation withHost(String ownerId, String pickupAddress) {
        this.hostId = ownerId == null || ownerId.isEmpty() ? null : ownerId;
        this.pickupAddress = pickupAddress == null || pickupAddress.isEmpty() ? null : pickupAddress;
        return this;
    }

    void setLineItems(List<Pricing.Item> items) {
        lineItemRows.clear();
        items.forEach(item -> lineItemRows.add(new LineItem(item)));
    }

    /** This copy of the row, after {@link Pending} noted it in the database. */
    void settled(boolean moved, boolean paid) {
        movePending &= !moved;
        paymentPending &= !paid;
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
    public String getPickupLocationId() { return pickupLocationId; }
    public String getDropoffLocationId() { return dropoffLocationId; }
    public String getPaymentMethod() { return paymentMethod; }
    public String getAuthorizationKey() { return authorizationKey; }
    public boolean isPaymentPending() { return paymentPending; }
    public String getHostId() { return hostId; }
    public String getPickupAddress() { return pickupAddress; }
    public boolean getCancelledByHost() { return cancelledByHost; }
    public Instant getExpiresAt() { return expiresAt; }
    public boolean isMovePending() { return movePending; }

    /** The lines of the price; of a row from before P7, the two it had. */
    public List<Pricing.Item> getLineItems() {
        return lineItemRows.isEmpty() ? List.of(new Pricing.Item("RENTAL", subtotalCents), new Pricing.Item("TAX", taxCents))
                : lineItemRows.stream().map(LineItem::item).toList();
    }

    /** The drop-off location of a one-way rental, else "". */
    public String oneWayTo() {
        return dropoffLocationId == null || dropoffLocationId.equals(pickupLocationId) ? "" : dropoffLocationId;
    }

    public String getHold() { return holdKey == null ? id : holdKey; }
}
