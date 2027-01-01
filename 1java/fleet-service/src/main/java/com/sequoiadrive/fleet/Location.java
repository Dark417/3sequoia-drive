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
    private int airportFeeCents; // P7, card D2: once per rental picked up here

    protected Location() {}

    Location(long id) {
        this.id = id;
    }

    public Location(long id, String code, String name, String city, String state) {
        this.id = id;
        this.code = code;
        this.name = name;
        this.city = city;
        this.state = state;
    }

    /** P9: a host's pick-up place; the code is set once the id is known ({@link Catalogue#HOST_CODE}). */
    static Location hostPlace(long id, String city, String state) {
        Location row = new Location(id, Catalogue.HOST_CODE + id, city, city, state);
        return row;
    }

    /** P9: a host's place moves. */
    void setHostPlace(String city, String state) {
        this.name = city;
        this.city = city;
        this.state = state;
    }

    /** Every field an Admin can change (P6). */
    void set(Catalogue.LocationValues v) {
        this.code = v.code();
        this.name = v.name();
        this.city = v.city();
        this.state = v.state();
        this.openingHours = v.openingHours();
        this.airportFeeCents = v.airportFeeCents();
    }

    public Long getId() { return id; }
    public String getCode() { return code; }
    public String getName() { return name; }
    public String getCity() { return city; }
    public String getState() { return state; }
    public String getOpeningHours() { return openingHours; }
    public int getAirportFeeCents() { return airportFeeCents; }
}
