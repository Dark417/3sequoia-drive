package com.sequoiadrive.fleet;

import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.IdClass;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.Table;
import java.io.Serializable;

/** GraphQL type {@code ClassRate} (P6): the daily rate of a class at a location; it goes before the vehicles' own rates (card D3). */
@Entity
@Table(name = "class_rates")
@IdClass(ClassRate.Key.class)
public class ClassRate {
    public record Key(Long location, String vehicleClass) implements Serializable {}

    @Id
    @ManyToOne(optional = false)
    @JoinColumn(name = "location_id")
    private Location location;
    @Id
    private String vehicleClass;
    private int dailyRateCents;

    protected ClassRate() {}

    ClassRate(Location location, String vehicleClass, int dailyRateCents) {
        this.location = location;
        this.vehicleClass = vehicleClass;
        this.dailyRateCents = dailyRateCents;
    }

    public Location getLocation() { return location; }
    public String getVehicleClass() { return vehicleClass; }
    public int getDailyRateCents() { return dailyRateCents; }

    void setDailyRateCents(int dailyRateCents) { this.dailyRateCents = dailyRateCents; }
}
