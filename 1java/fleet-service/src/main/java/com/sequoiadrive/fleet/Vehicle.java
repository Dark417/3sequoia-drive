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
    @Formula("coalesce((select r.daily_rate_cents from class_rates r where r.location_id = location_id and r.vehicle_class = vehicle_class),"
            + " daily_rate_cents)")
    private int dailyRateCents;
    @ManyToOne(optional = false)
    @JoinColumn(name = "location_id")
    private Location location;

    @Convert(converter = UtcDateTimeText.class)
    private Instant retiredAt; // P6; null: in use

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
}
