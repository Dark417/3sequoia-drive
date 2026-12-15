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
        return em.createQuery("select l from Location l order by l.code", Location.class).getResultList();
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

    /**
     * The vehicles in use. Every filter may be null; they combine with AND. With {@code pickupAt}/{@code returnAt} a vehicle with an overlapping
     * hold is left out. Ordered by id, or by the price and then the id with {@code sort} (PRICE_ASC, PRICE_DESC).
     */
    public List<Vehicle> vehicles(Long locationId, String vehicleClass, Instant pickupAt, Instant returnAt, Integer minSeats,
            String transmission, String sort) {
        List<String> conditions = new ArrayList<>(List.of("v.retiredAt is null"));
        Map<String, Object> values = new HashMap<>();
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
                    + " and h.startAt < :returnAt and h.endAt > :pickupAt)");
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
                        + " where h.kind = 'MAINTENANCE' and h.endAt > :now order by h.startAt, h.id", Object[].class)
                .setParameter("now", now).getResultStream().map(row -> {
                    VehicleHold hold = (VehicleHold) row[0];
                    return new Maintenance(Ids.format(hold.getId()), (Vehicle) row[1], hold.getStartAt(), hold.getEndAt());
                }).toList();
    }

    private List<Vehicle> find(String condition, Map<String, Object> values, String sort) {
        String byPrice = sort == null ? "" : "v.dailyRateCents " + (sort.equals("PRICE_DESC") ? "desc" : "asc") + ", ";
        TypedQuery<Vehicle> query = em.createQuery("select v from Vehicle v join fetch v.location l where " + condition
                + " order by " + byPrice + "v.id", Vehicle.class);
        values.forEach(query::setParameter);
        return query.getResultList();
    }
}
