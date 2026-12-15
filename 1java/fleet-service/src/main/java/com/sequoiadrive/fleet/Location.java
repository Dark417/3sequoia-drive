package com.sequoiadrive.fleet;

import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

/** GraphQL type {@code Location}: DGS reads the getters, so the entity is also the response object. */
@Entity
@Table(name = "locations")
public class Location {
    @Id
    private Long id;
    private String code;
    private String name;
    private String city;
    private String state;
    private String openingHours; // P6; null: not known

    protected Location() {}

    public Location(long id, String code, String name, String city, String state) {
        this.id = id;
        this.code = code;
        this.name = name;
        this.city = city;
        this.state = state;
    }

    public Long getId() { return id; }
    public String getCode() { return code; }
    public String getName() { return name; }
    public String getCity() { return city; }
    public String getState() { return state; }
    public String getOpeningHours() { return openingHours; }
}
