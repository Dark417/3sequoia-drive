package com.sequoiadrive.fleet;

import jakarta.persistence.Column;
import jakarta.persistence.Convert;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.Table;
import java.time.Instant;
import org.hibernate.annotations.Formula;

/** GraphQL type {@code Vehicle}. {@code vehicleClass} and {@code transmission} hold the enum names, as in 2python. */
@Entity
@Table(name = "vehicles")
public class Vehicle {
    @Id
    private Long id;
    private String make;
    private String model;
    private int year;
    private String vehicleClass;
    private int seats;
    private String transmission;
    @Column(name = "daily_rate_cents")
    private int ownDailyRateCents;
    /**
     * The one place that says what a vehicle costs per day (P6, card D3): the class rate when one is set, else its own rate.
     * GraphQL, gRPC, and the price sort all read this property.
     */
    // Java/Spring-specific: Hibernate puts this SQL in every query that reads the property; a saved entity keeps its old value.
    // P9: class rates never apply to a host's vehicle (owner_id is not null).
    @Formula("coalesce((select r.daily_rate_cents from class_rates r where r.location_id = location_id and r.vehicle_class = vehicle_class"
            + " and owner_id is null), daily_rate_cents)")
    private int dailyRateCents;
    @ManyToOne(optional = false)
    @JoinColumn(name = "location_id")
    private Location location;

    @Convert(converter = UtcDateTimeText.class)
    private Instant retiredAt; // P6; null: in use

    // P9: a host's vehicle. ownerId is the host's user id; null: a company vehicle. Its location is its own (code H-<id>).
    private String ownerId;
    private boolean instantBook = true; // always true for a company vehicle
    private String pickupAddress; // card D1: never on the Location; booking shows it on confirmed reservations only

    protected Vehicle() {}

    public Vehicle(long id, String make, String model, int year, String vehicleClass, int seats, String transmission,
            int ownDailyRateCents, Location location) {
        this.id = id;
        this.make = make;
        this.model = model;
        this.year = year;
        this.vehicleClass = vehicleClass;
        this.seats = seats;
        this.transmission = transmission;
        this.ownDailyRateCents = ownDailyRateCents;
        this.location = location;
    }

    /** Every field an Admin can change (P6). */
    void set(Catalogue.VehicleValues v, Location location) {
        this.make = v.make();
        this.model = v.model();
        this.year = v.year();
        this.vehicleClass = v.vehicleClass();
        this.seats = v.seats();
        this.transmission = v.transmission();
        this.ownDailyRateCents = v.dailyRateCents();
        this.location = location;
    }

    /** P9: a host lists a vehicle; the location is its own. */
    static Vehicle hosted(long id, Catalogue.VehicleValues v, Location location, String ownerId, boolean instantBook, String pickupAddress) {
        Vehicle row = new Vehicle(id, v.make(), v.model(), v.year(), v.vehicleClass(), v.seats(), v.transmission(), v.dailyRateCents(), location);
        row.ownerId = ownerId;
        row.instantBook = instantBook;
        row.pickupAddress = pickupAddress;
        return row;
    }

    /** P9: every field a host can change; the location row stays the vehicle's own. */
    void setHosted(Catalogue.VehicleValues v, boolean instantBook, String pickupAddress) {
        set(v, this.location);
        this.instantBook = instantBook;
        this.pickupAddress = pickupAddress;
    }

    /** P7: a one-way rental is back. */
    void moveTo(Location location) { this.location = location; }

    void setRetiredAt(Instant retiredAt) { this.retiredAt = retiredAt; }

    public Long getId() { return id; }
    public String getMake() { return make; }
    public String getModel() { return model; }
    public int getYear() { return year; }
    public String getVehicleClass() { return vehicleClass; }
    public int getSeats() { return seats; }
    public String getTransmission() { return transmission; }
    public int getDailyRateCents() { return dailyRateCents; }
    public int getOwnDailyRateCents() { return ownDailyRateCents; }
    public Location getLocation() { return location; }
    public Instant getRetiredAt() { return retiredAt; }
    public String getOwnerId() { return ownerId; }
    public String getPickupAddress() { return pickupAddress; }

    /** GraphQL type {@code User} of fleet.graphqls: fleet knows only the id (P9). */
    public record User(String id) {}

    public String getOwnerType() { return ownerId == null ? "COMPANY" : "HOST"; }
    public User getOwner() { return ownerId == null ? null : new User(ownerId); }
    public boolean getInstantBook() { return instantBook || ownerId == null; }
}
