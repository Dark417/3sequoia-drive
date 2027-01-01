package com.sequoiadrive.fleet;

import com.sequoiadrive.common.BusinessException;
import com.sequoiadrive.common.Ids;
import com.sequoiadrive.common.SqlErrors;
import com.sequoiadrive.common.Texts;
import jakarta.persistence.EntityManager;
import jakarta.persistence.PersistenceContext;
import java.time.Instant;
import java.util.Map;
import java.util.OptionalLong;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * What an Admin changes in the catalogue (P6); the same as 2python's catalogue.py. Rules and error codes:
 * contracts/graphql/fleet.graphqls. Every change is one BEGIN IMMEDIATE transaction (transaction_mode in
 * application.properties), so it never runs between the check and the insert of a hold ({@link Holds}).
 */
@Service
public class Catalogue {
    @PersistenceContext
    private EntityManager em;

    /** A VehicleInput whose values keep their rules; only whether the location exists is not known yet. */
    record VehicleValues(String make, String model, int year, String vehicleClass, int seats, String transmission, int dailyRateCents,
            String locationId) {
        static VehicleValues of(Map<String, Object> input) {
            String make;
            String model;
            try {
                make = Texts.clean((String) input.get("make"), 50);
                model = Texts.clean((String) input.get("model"), 50);
            } catch (IllegalArgumentException e) {
                throw new BusinessException("INVALID_VEHICLE", "make and model are 1 to 50 characters");
            }
            int year = (Integer) input.get("year");
            int seats = (Integer) input.get("seats");
            int rate = (Integer) input.get("dailyRateCents");
            if (year < 1990 || year > 2100 || seats < 1 || seats > 15 || !isRate(rate)) {
                throw new BusinessException("INVALID_VEHICLE", "the year, the number of seats or the daily rate is out of range");
            }
            return new VehicleValues(make, model, year, (String) input.get("vehicleClass"), seats, (String) input.get("transmission"), rate,
                    (String) input.get("locationId"));
        }
    }

    /** A LocationInput whose values keep their rules. */
    record LocationValues(String code, String name, String city, String state, String openingHours, int airportFeeCents) {
        static LocationValues of(Map<String, Object> input) {
            String code = (String) input.get("code");
            String state = (String) input.get("state");
            String hours = (String) input.get("openingHours");
            if (!code.matches("[A-Z0-9]{2,8}") || !state.matches("[A-Z]{2}")) {
                throw new BusinessException("INVALID_LOCATION", "the code is 2 to 8 of A-Z and 0-9, the state is two letters A-Z");
            }
            Integer fee = (Integer) input.get("airportFeeCents");
            if (fee != null && (fee < 0 || fee > 100_000)) {
                throw new BusinessException("INVALID_LOCATION", "the airport fee is out of range");
            }
            try {
                return new LocationValues(code, Texts.clean((String) input.get("name"), 100), Texts.clean((String) input.get("city"), 100), state,
                        hours == null ? null : Texts.clean(hours, 200), fee == null ? 0 : fee);
            } catch (IllegalArgumentException e) {
                throw new BusinessException("INVALID_LOCATION", "name and city are 1 to 100 characters, opening hours 1 to 200");
            }
        }
    }

    private static boolean isRate(int cents) {
        return cents >= 100 && cents <= 1_000_000;
    }

    private Location location(String id) {
        OptionalLong key = Ids.parse(id);
        return key.isPresent() ? em.find(Location.class, key.getAsLong()) : null;
    }

    private Location knownLocation(String id) {
        Location location = location(id);
        if (!FleetData.isBranch(location)) { // P9: a host's place is no branch (PR #15 round 2)
            throw new BusinessException("INVALID_VEHICLE", "location '" + id + "' does not exist");
        }
        return location;
    }

    /** Before the vehicle is read: a change never runs between the check and the insert of a hold (Holds.lockVehicles). */
    private void lockVehicle(OptionalLong key) {
        if (key.isPresent()) {
            Holds.lockVehicles(em, "id = ?", key.getAsLong());
        }
    }

    private Vehicle vehicle(String id) {
        OptionalLong key = Ids.parse(id);
        lockVehicle(key);
        Vehicle row = key.isPresent() ? em.find(Vehicle.class, key.getAsLong()) : null;
        if (row == null) {
            throw new BusinessException("VEHICLE_NOT_FOUND", "vehicle '" + id + "' does not exist");
        }
        return row;
    }

    /** The id SQLite would give a new row; safe, because this transaction has the write lock already. */
    private long nextId(String entity) {
        return em.createQuery("select coalesce(max(e.id), 0) + 1 from " + entity + " e", Long.class).getSingleResult();
    }

    /** The id of the new vehicle. */
    @Transactional
    public String addVehicle(VehicleValues values) {
        Location location = knownLocation(values.locationId());
        long id = nextId("Vehicle");
        em.persist(new Vehicle(id, values.make(), values.model(), values.year(), values.vehicleClass(), values.seats(),
                values.transmission(), values.dailyRateCents(), location));
        return Ids.format(id);
    }

    @Transactional
    public void updateVehicle(String id, VehicleValues values, Instant now) {
        Vehicle row = vehicle(id);
        if (row.getOwnerId() != null) { // P9: a host vehicle is the host's to change (PR #15 round 2)
            throw new BusinessException("VEHICLE_NOT_FOUND", "vehicle '" + id + "' does not exist");
        }
        Location location = knownLocation(values.locationId());
        boolean moves = !row.getVehicleClass().equals(values.vehicleClass()) || !row.getLocation().getId().equals(location.getId());
        if (moves && !em.createQuery("select h.id from VehicleHold h where h.vehicleId = :v and h.kind = 'RESERVATION' and " + Holds.ENDS_AFTER + ":now)", Long.class)
                .setParameter("v", row.getId()).setParameter("now", now).setMaxResults(1).getResultList().isEmpty()) {
            throw new BusinessException("VEHICLE_HAS_BOOKINGS", "the class and the location are fixed while a reservation holds the vehicle");
        }
        row.set(values, location);
    }

    /** @param retiredAt null: in use again. A vehicle that is retired already keeps its time. */
    @Transactional
    public void setRetired(String id, Instant retiredAt) {
        Vehicle row = vehicle(id);
        if (retiredAt == null || row.getRetiredAt() == null) {
            row.setRetiredAt(retiredAt);
        }
    }

    /** @param id null: a new one. The unique constraint decides who gets a code. */
    @Transactional
    public Location saveLocation(String id, LocationValues values) {
        Location row = id == null ? new Location(nextId("Location")) : location(id);
        if (row == null) {
            throw new BusinessException("LOCATION_NOT_FOUND", "location '" + id + "' does not exist");
        }
        row.set(values);
        try {
            em.persist(row);
            em.flush();
        } catch (RuntimeException e) {
            if (!isUniqueViolation(e)) {
                throw e;
            }
            throw new BusinessException("LOCATION_CODE_TAKEN", "another location has the code " + values.code());
        }
        return row;
    }

    private Location rateLocation(String id) {
        OptionalLong key = Ids.parse(id);
        if (key.isPresent()) { // Postgres (P8): two writers of one rate queue on the location's row
            em.unwrap(org.hibernate.Session.class).doWork(connection -> SqlErrors.onPostgres(connection,
                    "select id from locations where id = ? for update", key.getAsLong()));
        }
        Location location = location(id);
        if (location == null) {
            throw new BusinessException("LOCATION_NOT_FOUND", "location '" + id + "' does not exist");
        }
        return location;
    }

    @Transactional
    public ClassRate setRate(String locationId, String vehicleClass, int dailyRateCents) {
        if (!isRate(dailyRateCents)) {
            throw new BusinessException("INVALID_RATE", "the daily rate is out of range");
        }
        Location location = rateLocation(locationId);
        ClassRate row = em.find(ClassRate.class, new ClassRate.Key(location.getId(), vehicleClass));
        if (row == null) {
            row = new ClassRate(location, vehicleClass, dailyRateCents);
            em.persist(row);
        }
        row.setDailyRateCents(dailyRateCents);
        return row;
    }

    /** False when no rate was set. */
    @Transactional
    public boolean clearRate(String locationId, String vehicleClass) {
        ClassRate row = em.find(ClassRate.class, new ClassRate.Key(rateLocation(locationId).getId(), vehicleClass));
        if (row != null) {
            em.remove(row);
        }
        return row != null;
    }

    // --- P9: a host's own vehicles (contracts/graphql/fleet.graphqls, "Host vehicles"); the same as 2python's catalogue.py ---

    /** Admin codes are A-Z0-9 only, so a host's place never collides with one. */
    static final String HOST_CODE = "H-";

    /** The pick-up place of HostVehicleInput. */
    record HostPlace(String city, String state, String address) {
        static HostPlace of(Map<String, Object> input) {
            String state = (String) input.get("state");
            if (!state.matches("[A-Z]{2}")) {
                throw new BusinessException("INVALID_VEHICLE", "the state is two letters A-Z");
            }
            try {
                return new HostPlace(Texts.clean((String) input.get("city"), 100), state, Texts.clean((String) input.get("address"), 200));
            } catch (IllegalArgumentException e) {
                throw new BusinessException("INVALID_VEHICLE", "the city is 1 to 100 characters, the address 1 to 200");
            }
        }
    }

    /** One of this host's vehicles; any other id, a company vehicle included, is VEHICLE_NOT_FOUND. */
    private Vehicle ownVehicle(String id, String ownerId) {
        OptionalLong key = Ids.parse(id);
        lockVehicle(key);
        Vehicle row = key.isPresent() ? em.find(Vehicle.class, key.getAsLong()) : null;
        if (row == null || !ownerId.equals(row.getOwnerId())) {
            throw new BusinessException("VEHICLE_NOT_FOUND", "vehicle '" + id + "' does not exist");
        }
        return row;
    }

    /** The id of the new vehicle. */
    @Transactional
    public String listHostVehicle(String ownerId, VehicleValues values, HostPlace place, boolean instantBook) {
        Location location = Location.hostPlace(nextId("Location"), place.city(), place.state());
        em.persist(location);
        long id = nextId("Vehicle");
        em.persist(Vehicle.hosted(id, values, location, ownerId, instantBook, place.address()));
        return Ids.format(id);
    }

    @Transactional
    public void updateHostVehicle(String ownerId, String id, VehicleValues values, HostPlace place, boolean instantBook, Instant now) {
        Vehicle row = ownVehicle(id, ownerId);
        Location location = row.getLocation();
        HostPlace placeNow = new HostPlace(location.getCity(), location.getState(), row.getPickupAddress());
        boolean moves = !row.getVehicleClass().equals(values.vehicleClass()) || !placeNow.equals(place);
        if (moves && !em.createQuery("select h.id from VehicleHold h where h.vehicleId = :v and h.kind = 'RESERVATION' and " + Holds.ENDS_AFTER + ":now)", Long.class)
                .setParameter("v", row.getId()).setParameter("now", now).setMaxResults(1).getResultList().isEmpty()) {
            throw new BusinessException("VEHICLE_HAS_BOOKINGS", "the class and the pick-up place are fixed while a reservation holds the vehicle");
        }
        row.setHosted(values, instantBook, place.address());
        location.setHostPlace(place.city(), place.state());
    }

    /** A vehicle that is retired already keeps its time. */
    @Transactional
    public void retireHostVehicle(String ownerId, String id, Instant now) {
        Vehicle row = ownVehicle(id, ownerId);
        if (row.getRetiredAt() == null) {
            row.setRetiredAt(now);
        }
    }

    private static boolean isUniqueViolation(Throwable e) {
        return SqlErrors.isUniqueViolation(e);
    }
}
