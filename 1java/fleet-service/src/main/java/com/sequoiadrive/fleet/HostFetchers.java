package com.sequoiadrive.fleet;

import com.netflix.graphql.dgs.DgsComponent;
import com.netflix.graphql.dgs.DgsData;
import com.netflix.graphql.dgs.DgsDataFetchingEnvironment;
import com.netflix.graphql.dgs.DgsEntityFetcher;
import com.netflix.graphql.dgs.DgsMutation;
import com.netflix.graphql.dgs.DgsQuery;
import com.netflix.graphql.dgs.InputArgument;
import com.netflix.graphql.dgs.context.DgsContext;
import com.sequoiadrive.common.Bearer;
import com.sequoiadrive.common.BusinessException;
import com.sequoiadrive.common.Tokens;
import java.time.Clock;
import java.time.temporal.ChronoUnit;
import java.util.List;
import java.util.Map;

/** P9: the host operations of contracts/graphql/fleet.graphqls, the same as 2python's HostQuery and HostMutation. Each calls {@link #signedIn} first. */
@DgsComponent
public class HostFetchers {
    private final Tokens tokens;
    private final Clock clock;
    private final FleetData data;
    private final Catalogue catalogue;
    private final UserClient users;

    HostFetchers(Tokens tokens, Clock clock, FleetData data, Catalogue catalogue, UserClient users) {
        this.tokens = tokens;
        this.clock = clock;
        this.data = data;
        this.catalogue = catalogue;
        this.users = users;
    }

    /** Who is asking, whatever the role; null for a missing, malformed, expired or forged token. */
    private Tokens.Identity viewer(DgsDataFetchingEnvironment dfe) {
        // Java/Spring-specific: the headers of this GraphQL request (DGS request data, not a servlet thread-local).
        var request = DgsContext.getRequestData(dfe);
        String header = request == null || request.getHeaders() == null ? null : request.getHeaders().getFirst("Authorization");
        return tokens.identity(Bearer.token(header), clock.instant());
    }

    /** The signed-in user's id; else UNAUTHENTICATED. */
    private String signedIn(DgsDataFetchingEnvironment dfe) {
        Tokens.Identity who = viewer(dfe);
        if (who == null) {
            throw new BusinessException("UNAUTHENTICATED", "sign in first");
        }
        return who.sub();
    }

    @DgsQuery
    public List<Vehicle> myVehicles(DgsDataFetchingEnvironment dfe) {
        return data.ownVehicles(signedIn(dfe));
    }

    @DgsMutation
    public Vehicle listMyVehicle(DgsDataFetchingEnvironment dfe) {
        String ownerId = signedIn(dfe);
        Map<String, Object> input = dfe.getArgument("input");
        Catalogue.VehicleValues values = Catalogue.VehicleValues.of(input);
        Catalogue.HostPlace place = Catalogue.HostPlace.of(input);
        String phone = users.phone(ownerId);
        if (phone == null) { // the token outlived its account
            throw new BusinessException("UNAUTHENTICATED", "sign in first");
        }
        if (phone.isEmpty()) {
            throw new BusinessException("PROFILE_INCOMPLETE", "save your profile (a phone number) before you list a vehicle");
        }
        return data.vehicle(catalogue.listHostVehicle(ownerId, values, place, booksAtOnce(input)));
    }

    @DgsMutation
    public Vehicle updateMyVehicle(@InputArgument("id") String id, DgsDataFetchingEnvironment dfe) {
        String ownerId = signedIn(dfe);
        Map<String, Object> input = dfe.getArgument("input");
        Catalogue.VehicleValues values = Catalogue.VehicleValues.of(input);
        Catalogue.HostPlace place = Catalogue.HostPlace.of(input);
        catalogue.updateHostVehicle(ownerId, id, values, place, booksAtOnce(input), clock.instant());
        return data.vehicle(id);
    }

    @DgsMutation
    public Vehicle retireMyVehicle(@InputArgument("id") String id, DgsDataFetchingEnvironment dfe) {
        String ownerId = signedIn(dfe);
        catalogue.retireHostVehicle(ownerId, id, clock.instant().truncatedTo(ChronoUnit.SECONDS));
        return data.vehicle(id);
    }

    // P9-F2-T2 builds these, after card P9-D1 (2python answers NOT_IMPLEMENTED as well until P9-F2-T1).
    @DgsMutation
    public Vehicle blockDates(DgsDataFetchingEnvironment dfe) {
        throw new BusinessException("NOT_IMPLEMENTED", "blockDates comes with P9");
    }

    @DgsMutation
    public Vehicle unblockDates(DgsDataFetchingEnvironment dfe) {
        throw new BusinessException("NOT_IMPLEMENTED", "unblockDates comes with P9");
    }

    /** Null unless the signed-in user owns the vehicle. */
    @DgsData(parentType = "Vehicle", field = "blockedDates")
    public List<String> blockedDates(DgsDataFetchingEnvironment dfe) {
        Vehicle vehicle = dfe.getSource();
        Tokens.Identity who = viewer(dfe);
        if (who == null || vehicle.getOwnerId() == null || !who.sub().equals(vehicle.getOwnerId())) {
            return null;
        }
        return data.blockedDates(vehicle.getId(), clock.instant().truncatedTo(ChronoUnit.DAYS));
    }

    /** fleet knows only the id of a User: resolving a reference gives the id back. */
    @DgsEntityFetcher(name = "User")
    public Vehicle.User userEntity(Map<String, Object> representation) {
        return representation.get("id") instanceof String id ? new Vehicle.User(id) : null;
    }

    private static boolean booksAtOnce(Map<String, Object> input) {
        return !Boolean.FALSE.equals(input.get("instantBook"));
    }
}
