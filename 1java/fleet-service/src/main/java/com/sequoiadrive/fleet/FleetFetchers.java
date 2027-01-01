package com.sequoiadrive.fleet;

import com.netflix.graphql.dgs.DgsComponent;
import com.netflix.graphql.dgs.DgsEntityFetcher;
import com.netflix.graphql.dgs.DgsQuery;
import com.netflix.graphql.dgs.InputArgument;
import com.sequoiadrive.common.BusinessException;
import com.sequoiadrive.common.Ids;
import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.OptionalLong;

/** The fleet subgraph of contracts/graphql/fleet.graphqls. */
@DgsComponent
public class FleetFetchers {
    private final FleetData data;

    FleetFetchers(FleetData data) {
        this.data = data;
    }

    @DgsQuery
    public List<Location> locations() {
        return data.locations();
    }

    @DgsQuery
    public List<Vehicle> vehicles(@InputArgument("locationId") String locationId,
            @InputArgument("vehicleClass") String vehicleClass, @InputArgument("pickupAt") Instant pickupAt,
            @InputArgument("returnAt") Instant returnAt, @InputArgument("minSeats") Integer minSeats,
            @InputArgument("transmission") String transmission, @InputArgument("sort") String sort,
            @InputArgument("ownerType") String ownerType) {
        if ((pickupAt == null) != (returnAt == null) || (pickupAt != null && !returnAt.isAfter(pickupAt))) {
            throw new BusinessException("INVALID_DATES",
                    "pickupAt and returnAt go together, and returnAt must be after pickupAt");
        }
        Long location = null;
        if (locationId != null) {
            OptionalLong key = Ids.parse(locationId);
            if (key.isEmpty()) {
                return List.of();
            }
            location = key.getAsLong();
        }
        return data.vehicles(location, vehicleClass, pickupAt, returnAt, minSeats, transmission, sort, ownerType);
    }

    @DgsQuery
    public Vehicle vehicle(@InputArgument("id") String id) {
        return data.vehicle(id);
    }

    @DgsQuery
    public List<FleetData.ClassOffer> classOffers(@InputArgument("locationId") String locationId, @InputArgument("pickupAt") Instant pickupAt,
            @InputArgument("returnAt") Instant returnAt) {
        if (!returnAt.isAfter(pickupAt)) {
            throw new BusinessException("INVALID_DATES", "returnAt must be after pickupAt");
        }
        OptionalLong key = Ids.parse(locationId);
        return key.isPresent() ? data.classOffers(key.getAsLong(), pickupAt, returnAt) : List.of();
    }

    // _entities: an unknown or malformed id gives null for that representation, not an error.
    @DgsEntityFetcher(name = "Vehicle")
    public Vehicle vehicleEntity(Map<String, Object> representation) {
        return representation.get("id") instanceof String id ? data.vehicle(id) : null;
    }

    @DgsEntityFetcher(name = "Location")
    public Location locationEntity(Map<String, Object> representation) {
        return representation.get("id") instanceof String id ? data.location(id) : null;
    }
}
