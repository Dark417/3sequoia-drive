package com.sequoiadrive.fleet;

import jakarta.persistence.Convert;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.Table;
import java.time.Instant;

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
    private int dailyRateCents;
    @ManyToOne(optional = false)
    @JoinColumn(name = "location_id")
    private Location location;

    @Convert(converter = UtcDateTimeText.class)
    private Instant retiredAt; // P6; null: in use

    protected Vehicle() {}

    public Vehicle(long id, String make, String model, int year, String vehicleClass, int seats, String transmission,
            int dailyRateCents, Location location) {
        this.id = id;
        this.make = make;
        this.model = model;
        this.year = year;
        this.vehicleClass = vehicleClass;
        this.seats = seats;
        this.transmission = transmission;
        this.dailyRateCents = dailyRateCents;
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
        this.dailyRateCents = v.dailyRateCents();
        this.location = location;
    }

    void setRetiredAt(Instant retiredAt) { this.retiredAt = retiredAt; }

    public Long getId() { return id; }
    public String getMake() { return make; }
    public String getModel() { return model; }
    public int getYear() { return year; }
    public String getVehicleClass() { return vehicleClass; }
    public int getSeats() { return seats; }
    public String getTransmission() { return transmission; }
    public int getDailyRateCents() { return dailyRateCents; }
    public int getOwnDailyRateCents() { return dailyRateCents; }
    public Location getLocation() { return location; }
    public Instant getRetiredAt() { return retiredAt; }
}
