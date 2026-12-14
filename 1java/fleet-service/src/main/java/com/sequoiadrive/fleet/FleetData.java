package com.sequoiadrive.fleet;

import com.sequoiadrive.common.Ids;
import jakarta.persistence.EntityManager;
import jakarta.persistence.PersistenceContext;
import jakarta.persistence.TypedQuery;
import java.time.Instant;
import java.util.List;
import java.util.OptionalLong;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** The reads behind the GraphQL fields. Ids that are not canonical decimal strings are "not found", never an error. */
@Service
@Transactional(readOnly = true)
public class FleetData {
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
        return key.isPresent() ? find(key.getAsLong(), null, null, null, null).stream().findFirst().orElse(null) : null;
    }

    /** Filters combine with AND; with {@code pickupAt}/{@code returnAt} a vehicle with an overlapping hold is left out. */
    public List<Vehicle> vehicles(Long locationId, String vehicleClass, Instant pickupAt, Instant returnAt) {
        return find(null, locationId, vehicleClass, pickupAt, returnAt);
    }

    private List<Vehicle> find(Long vehicleId, Long locationId, String vehicleClass, Instant pickupAt, Instant returnAt) {
        StringBuilder jpql = new StringBuilder("select v from Vehicle v join fetch v.location l where 1 = 1");
        if (vehicleId != null) {
            jpql.append(" and v.id = :id");
        }
        if (locationId != null) {
            jpql.append(" and l.id = :location");
        }
        if (vehicleClass != null) {
            jpql.append(" and v.vehicleClass = :vehicleClass");
        }
        if (pickupAt != null) {
            // half-open windows: back to back is not an overlap
            jpql.append(" and not exists (select 1 from VehicleHold h where h.vehicleId = v.id"
                    + " and h.startAt < :returnAt and h.endAt > :pickupAt)");
        }
        TypedQuery<Vehicle> query = em.createQuery(jpql.append(" order by v.id").toString(), Vehicle.class);
        if (vehicleId != null) {
            query.setParameter("id", vehicleId);
        }
        if (locationId != null) {
            query.setParameter("location", locationId);
        }
        if (vehicleClass != null) {
            query.setParameter("vehicleClass", vehicleClass);
        }
        if (pickupAt != null) {
            query.setParameter("pickupAt", pickupAt).setParameter("returnAt", returnAt);
        }
        return query.getResultList();
    }
}
