package com.sequoiadrive.fleet;

import com.sequoiadrive.common.Ids;
import jakarta.persistence.EntityManager;
import jakarta.persistence.PersistenceContext;
import jakarta.persistence.TypedQuery;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.OptionalLong;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** The reads behind the GraphQL fields. Ids that are not canonical decimal strings are "not found", never an error. */
@Service
@Transactional(readOnly = true)
public class FleetData {
    /** The GraphQL enum VehicleClass, in the order of the contract. */
    static final List<String> CLASSES = List.of("ECONOMY", "COMPACT", "MIDSIZE", "FULLSIZE", "SUV", "LUXURY", "MINIVAN", "TRUCK");

    @PersistenceContext
    private EntityManager em;

    public List<Location> locations() {
        // P9, card D1: a host's own place is never listed
        return em.createQuery("select l from Location l where l.code not like '" + Catalogue.HOST_CODE + "%' order by l.code", Location.class)
                .getResultList();
    }

    public Location location(String id) {
        OptionalLong key = Ids.parse(id);
        return key.isPresent() ? em.find(Location.class, key.getAsLong()) : null;
    }

    public Vehicle vehicle(String id) {
        OptionalLong key = Ids.parse(id);
        return key.isPresent()
                ? find("v.id = :id", Map.of("id", key.getAsLong()), null).stream().findFirst().orElse(null) : null;
    }

    /** Retired ones too, ordered by id. */
    public List<Vehicle> allVehicles() {
        return find("1 = 1", Map.of(), null);
    }

    /** P9: a host's vehicles, retired ones too, ordered by id. */
    public List<Vehicle> ownVehicles(String ownerId) {
        return find("v.ownerId = :owner", Map.of("owner", ownerId), null);
    }

    /** P9: the days blocked by the host from {@code from} on, ascending, YYYY-MM-DD (UTC). */
    public List<String> blockedDates(long vehicleId, Instant from) {
        return em.createQuery("select h.startAt from VehicleHold h where h.vehicleId = :v and h.kind = 'OWNER_BLOCK' and h.startAt >= :from"
                        + " order by h.startAt", Instant.class)
                .setParameter("v", vehicleId).setParameter("from", from).getResultStream()
                .map(start -> start.toString().substring(0, 10)).toList();
    }

    /**
     * The vehicles in use. Every filter may be null; they combine with AND. With {@code pickupAt}/{@code returnAt} a vehicle with an overlapping
     * hold is left out. Ordered by id, or by the price and then the id with {@code sort} (PRICE_ASC, PRICE_DESC).
     */
    public List<Vehicle> vehicles(Long locationId, String vehicleClass, Instant pickupAt, Instant returnAt, Integer minSeats,
            String transmission, String sort) {
        return vehicles(locationId, vehicleClass, pickupAt, returnAt, minSeats, transmission, sort, null);
    }

    /** P9: {@code ownerType} COMPANY or HOST keeps only those; null: both. */
    public List<Vehicle> vehicles(Long locationId, String vehicleClass, Instant pickupAt, Instant returnAt, Integer minSeats,
            String transmission, String sort, String ownerType) {
        List<String> conditions = new ArrayList<>(List.of("v.retiredAt is null"));
        Map<String, Object> values = new HashMap<>();
        if (ownerType != null) { // P9
            conditions.add(ownerType.equals("COMPANY") ? "v.ownerId is null" : "v.ownerId is not null");
        }
        if (locationId != null) {
            conditions.add("l.id = :location");
            values.put("location", locationId);
        }
        if (vehicleClass != null) {
            conditions.add("v.vehicleClass = :vehicleClass");
            values.put("vehicleClass", vehicleClass);
        }
        if (pickupAt != null) {
            // half-open windows: back to back is not an overlap
            conditions.add("not exists (select 1 from VehicleHold h where h.vehicleId = v.id"
                    + " and h.startAt < :returnAt and " + Holds.ENDS_AFTER + ":pickupAt))");
            values.put("pickupAt", pickupAt);
            values.put("returnAt", returnAt);
        }
        if (minSeats != null) {
            conditions.add("v.seats >= :minSeats");
            values.put("minSeats", minSeats);
        }
        if (transmission != null) {
            conditions.add("v.transmission = :transmission");
            values.put("transmission", transmission);
        }
        return find(String.join(" and ", conditions), values, sort);
    }

    /** The rates that are set, by location code, then in the order of the enum. */
    public List<ClassRate> classRates() {
        return em.createQuery("select r from ClassRate r join fetch r.location", ClassRate.class).getResultStream()
                .sorted(Comparator.comparing((ClassRate r) -> r.getLocation().getCode()).thenComparing(r -> CLASSES.indexOf(r.getVehicleClass())))
                .toList();
    }

    /** GraphQL type {@code Maintenance} (P6): a vehicle is out of service for [startAt, endAt). */
    public record Maintenance(String id, Vehicle vehicle, Instant startAt, Instant endAt) {}

    /** What ends after {@code now}, by start, then id. */
    public List<Maintenance> maintenance(Instant now) {
        return em.createQuery("select h, v from VehicleHold h join Vehicle v on v.id = h.vehicleId join fetch v.location"
                        + " where h.kind = 'MAINTENANCE' and h.endAt > :now order by h.startAt, h.reservationId", Object[].class) // the order of the ids
                .setParameter("now", now).getResultStream().map(row -> {
                    VehicleHold hold = (VehicleHold) row[0];
                    return new Maintenance(Ids.format(Holds.maintenanceId(hold.getReservationId())), (Vehicle) row[1], hold.getStartAt(), hold.getEndAt());
                }).toList();
    }

    /** A vehicle of a class, the rate of the class (not of that vehicle), and the airport fee of the location (P7). */
    record Offer(long vehicleId, int dailyRateCents, int airportFeeCents) {}

    /**
     * P6: the vehicle in use with the lowest id that is free for the whole window; empty when there is none. Counting free
     * vehicles per day is not enough (docs/proposals/P6 Plan.md 2.2). Called by {@link Holds#createClass} inside its transaction.
     *
     * @param oneWayTo P7: not null for a one-way rental, which needs a vehicle that is free without an end ({@link #oneWayTo})
     */
    public Optional<Offer> classOffer(long locationId, String vehicleClass, Instant startAt, Instant endAt, Long oneWayTo) {
        TypedQuery<Long> query = em.createQuery("select min(v.id) from Vehicle v where v.location.id = :location and v.vehicleClass = :vehicleClass"
                        + " and v.retiredAt is null and v.ownerId is null" // P9: booking by class never assigns a host's vehicle
                        + " and not exists (select 1 from VehicleHold h where h.vehicleId = v.id"
                        + (oneWayTo == null ? " and h.startAt < :endAt" : "") + " and " + Holds.ENDS_AFTER + ":startAt))", Long.class)
                .setParameter("location", locationId).setParameter("vehicleClass", vehicleClass).setParameter("startAt", startAt);
        if (oneWayTo == null) {
            query.setParameter("endAt", endAt);
        }
        return Optional.ofNullable(query.getSingleResult()).map(vehicleId -> offer(vehicleId, locationId, vehicleClass));
    }

    Offer offer(long vehicleId, long locationId, String vehicleClass) {
        Integer rate = classDailyRate(locationId, vehicleClass);
        Location location = em.find(Location.class, locationId);
        return new Offer(vehicleId, rate == null ? 0 : rate, location == null ? 0 : location.getAirportFeeCents());
    }

    /** A company location; a host's pick-up point (P9, code "H-<id>") is none: no one-way rental ends there (PR #15 round 2). */
    static boolean isBranch(Location location) {
        return location != null && !location.getCode().startsWith(Catalogue.HOST_CODE);
    }

    /** P7: where a one-way rental from `locationId` ends; null when it is none. UnknownDropoffException: there is no such location. */
    Long oneWayTo(long locationId, Long dropoffLocationId) {
        if (dropoffLocationId == null || dropoffLocationId == locationId) {
            return null;
        }
        if (!isBranch(em.find(Location.class, dropoffLocationId))) {
            throw new Holds.UnknownDropoffException(dropoffLocationId);
        }
        return dropoffLocationId;
    }

    /**
     * The class rate when one is set, else the lowest own rate of its vehicles in use, free or not (card D3); null without any.
     * It reads {@code Vehicle.dailyRateCents}, so the price still comes from one place.
     */
    Integer classDailyRate(long locationId, String vehicleClass) {
        return em.createQuery("select min(v.dailyRateCents) from Vehicle v where v.location.id = :location"
                        + " and v.vehicleClass = :vehicleClass and v.retiredAt is null and v.ownerId is null", Integer.class) // P9
                .setParameter("location", locationId).setParameter("vehicleClass", vehicleClass).getSingleResult();
    }

    /** GraphQL type {@code ClassOffer} (P6). */
    public record ClassOffer(String vehicleClass, Location location, int dailyRateCents, Vehicle example) {}

    /** The classes with a free vehicle, in the order of the enum. */
    public List<ClassOffer> classOffers(long locationId, Instant pickupAt, Instant returnAt) {
        List<ClassOffer> offers = new ArrayList<>();
        for (String vehicleClass : CLASSES) {
            classOffer(locationId, vehicleClass, pickupAt, returnAt, null).ifPresent(offer -> {
                Vehicle example = em.find(Vehicle.class, offer.vehicleId());
                offers.add(new ClassOffer(vehicleClass, example.getLocation(), offer.dailyRateCents(), example));
            });
        }
        return offers;
    }

    private List<Vehicle> find(String condition, Map<String, Object> values, String sort) {
        String byPrice = sort == null ? "" : "v.dailyRateCents " + (sort.equals("PRICE_DESC") ? "desc" : "asc") + ", ";
        TypedQuery<Vehicle> query = em.createQuery("select v from Vehicle v join fetch v.location l where " + condition
                + " order by " + byPrice + "v.id", Vehicle.class);
        values.forEach(query::setParameter);
        return query.getResultList();
    }
}
