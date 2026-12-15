package com.sequoiadrive.fleet;

import com.netflix.graphql.dgs.DgsComponent;
import com.netflix.graphql.dgs.DgsDataFetchingEnvironment;
import com.netflix.graphql.dgs.DgsMutation;
import com.netflix.graphql.dgs.DgsQuery;
import com.netflix.graphql.dgs.InputArgument;
import com.netflix.graphql.dgs.context.DgsContext;
import com.sequoiadrive.common.Bearer;
import com.sequoiadrive.common.BusinessException;
import com.sequoiadrive.common.Ids;
import com.sequoiadrive.common.Tokens;
import java.time.Clock;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.List;
import java.util.Map;
import java.util.OptionalLong;

/** The operations of contracts/graphql/fleet.graphqls marked "Admin only" (P6). Each one calls {@link #adminOnly} first. */
@DgsComponent
public class AdminFetchers {
    private final Tokens tokens;
    private final Clock clock;
    private final FleetData data;
    private final Catalogue catalogue;
    private final Holds holds;

    AdminFetchers(Tokens tokens, Clock clock, FleetData data, Catalogue catalogue, Holds holds) {
        this.tokens = tokens;
        this.clock = clock;
        this.data = data;
        this.catalogue = catalogue;
        this.holds = holds;
    }

    /** UNAUTHENTICATED, then FORBIDDEN unless the token says ADMIN. A bad, expired or forged token is nobody. */
    private void adminOnly(DgsDataFetchingEnvironment dfe) {
        // Java/Spring-specific: the headers of this GraphQL request (DGS request data, not a servlet thread-local).
        var request = DgsContext.getRequestData(dfe);
        String header = request == null || request.getHeaders() == null ? null : request.getHeaders().getFirst("Authorization");
        Tokens.Identity who = tokens.identity(Bearer.token(header), clock.instant());
        if (who == null) {
            throw new BusinessException("UNAUTHENTICATED", "sign in first");
        }
        if (!who.isAdmin()) {
            throw new BusinessException("FORBIDDEN", "only an admin can do this");
        }
    }

    @DgsQuery
    public List<Vehicle> adminVehicles(DgsDataFetchingEnvironment dfe) {
        adminOnly(dfe);
        return data.allVehicles();
    }

    // Every mutation answers the row as it is stored after the commit.
    @DgsMutation
    public Vehicle addVehicle(DgsDataFetchingEnvironment dfe) {
        adminOnly(dfe);
        return data.vehicle(catalogue.addVehicle(Catalogue.VehicleValues.of(dfe.getArgument("input"))));
    }

    @DgsMutation
    public Vehicle updateVehicle(@InputArgument("id") String id, DgsDataFetchingEnvironment dfe) {
        adminOnly(dfe);
        catalogue.updateVehicle(id, Catalogue.VehicleValues.of(dfe.getArgument("input")), clock.instant());
        return data.vehicle(id);
    }

    @DgsMutation
    public Vehicle retireVehicle(@InputArgument("id") String id, DgsDataFetchingEnvironment dfe) {
        adminOnly(dfe);
        catalogue.setRetired(id, clock.instant().truncatedTo(ChronoUnit.SECONDS));
        return data.vehicle(id);
    }

    @DgsMutation
    public Vehicle restoreVehicle(@InputArgument("id") String id, DgsDataFetchingEnvironment dfe) {
        adminOnly(dfe);
        catalogue.setRetired(id, null);
        return data.vehicle(id);
    }

    @DgsMutation
    public Location addLocation(DgsDataFetchingEnvironment dfe) {
        adminOnly(dfe);
        return catalogue.saveLocation(null, Catalogue.LocationValues.of(dfe.getArgument("input")));
    }

    @DgsMutation
    public Location updateLocation(@InputArgument("id") String id, DgsDataFetchingEnvironment dfe) {
        adminOnly(dfe);
        return catalogue.saveLocation(id, Catalogue.LocationValues.of(dfe.getArgument("input")));
    }

    @DgsQuery
    public List<ClassRate> classRates(DgsDataFetchingEnvironment dfe) {
        adminOnly(dfe);
        return data.classRates();
    }

    @DgsMutation
    public ClassRate setClassRate(@InputArgument("locationId") String locationId, @InputArgument("vehicleClass") String vehicleClass,
            @InputArgument("dailyRateCents") int dailyRateCents, DgsDataFetchingEnvironment dfe) {
        adminOnly(dfe);
        return catalogue.setRate(locationId, vehicleClass, dailyRateCents);
    }

    @DgsMutation
    public boolean clearClassRate(@InputArgument("locationId") String locationId, @InputArgument("vehicleClass") String vehicleClass,
            DgsDataFetchingEnvironment dfe) {
        adminOnly(dfe);
        return catalogue.clearRate(locationId, vehicleClass);
    }

    @DgsQuery
    public List<FleetData.Maintenance> maintenance(DgsDataFetchingEnvironment dfe) {
        adminOnly(dfe);
        return data.maintenance(clock.instant());
    }

    @DgsMutation
    public FleetData.Maintenance addMaintenance(@InputArgument("vehicleId") String vehicleId, @InputArgument("startAt") Instant startAt,
            @InputArgument("endAt") Instant endAt, DgsDataFetchingEnvironment dfe) {
        adminOnly(dfe);
        startAt = startAt.truncatedTo(ChronoUnit.SECONDS);
        endAt = endAt.truncatedTo(ChronoUnit.SECONDS);
        if (!endAt.isAfter(startAt)) {
            throw new BusinessException("INVALID_DATES", "endAt must be after startAt");
        }
        Vehicle vehicle = data.vehicle(vehicleId); // a vehicle is never deleted, so reading it before the hold is safe
        if (vehicle == null) {
            throw new BusinessException("VEHICLE_NOT_FOUND", "vehicle '" + vehicleId + "' does not exist");
        }
        try {
            long id = holds.addMaintenance(vehicle.getId(), startAt, endAt);
            return new FleetData.Maintenance(Ids.format(id), vehicle, startAt, endAt);
        } catch (Holds.MaintenanceConflictException e) {
            throw new BusinessException("MAINTENANCE_CONFLICT", "the vehicle is booked or in maintenance during that time",
                    Map.of("confirmationCodes", e.codes));
        }
    }

    @DgsMutation
    public boolean endMaintenance(@InputArgument("id") String id, DgsDataFetchingEnvironment dfe) {
        adminOnly(dfe);
        OptionalLong key = Ids.parse(id);
        return key.isPresent() && holds.endMaintenance(key.getAsLong());
    }
}
