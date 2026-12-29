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
import com.sequoiadrive.common.Ids;
import com.sequoiadrive.common.Tokens;
import java.time.Clock;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneOffset;
import java.time.format.DateTimeFormatter;
import java.time.format.DateTimeParseException;
import java.time.temporal.ChronoUnit;
import java.util.List;
import java.util.Map;
import java.util.OptionalLong;
import java.util.TreeSet;
import java.util.regex.Pattern;

/** P9: the host operations of contracts/graphql/fleet.graphqls, the same as 2python's HostQuery and HostMutation. Each calls {@link #signedIn} first. */
@DgsComponent
public class HostFetchers {
    private final Tokens tokens;
    private final Clock clock;
    private final FleetData data;
    private final Catalogue catalogue;
    private final UserClient users;
    private final Holds holds;

    HostFetchers(Tokens tokens, Clock clock, FleetData data, Catalogue catalogue, UserClient users, Holds holds) {
        this.tokens = tokens;
        this.clock = clock;
        this.data = data;
        this.catalogue = catalogue;
        this.users = users;
        this.holds = holds;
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

    @DgsMutation
    public Vehicle blockDates(@InputArgument("vehicleId") String vehicleId, @InputArgument("dates") List<String> dates, DgsDataFetchingEnvironment dfe) {
        String ownerId = signedIn(dfe);
        List<Instant> days = days(dates, clock.instant());
        long key = vehicleKey(vehicleId);
        try {
            holds.blockDays(key, ownerId, days);
        } catch (Holds.DaysBookedException e) {
            throw new BusinessException("DATES_BOOKED", "a reservation holds the vehicle on some of these days",
                    Map.of("dates", e.days.stream().map(DAY::format).toList()));
        } catch (Holds.VehicleNotFoundException e) {
            throw notFound(vehicleId);
        }
        return data.vehicle(vehicleId);
    }

    @DgsMutation
    public Vehicle unblockDates(@InputArgument("vehicleId") String vehicleId, @InputArgument("dates") List<String> dates, DgsDataFetchingEnvironment dfe) {
        String ownerId = signedIn(dfe);
        List<Instant> days = days(dates, clock.instant());
        long key = vehicleKey(vehicleId);
        try {
            holds.unblockDays(key, ownerId, days);
        } catch (Holds.VehicleNotFoundException e) {
            throw notFound(vehicleId);
        }
        return data.vehicle(vehicleId);
    }

    /** Contract (card P9-D1 = A): more distinct days in one call is INVALID_DATES; how far ahead a day lies does not matter. As 2python's DAYS_PER_CALL. */
    static final int DAYS_PER_CALL = 366;
    private static final Pattern DAY_TEXT = Pattern.compile("\\d{4}-\\d{2}-\\d{2}");
    private static final DateTimeFormatter DAY = DateTimeFormatter.ISO_LOCAL_DATE.withZone(ZoneOffset.UTC);

    /** P9: the distinct days at 00:00Z, ascending; INVALID_DATES for no day, a day that is not YYYY-MM-DD, one before today, or more than DAYS_PER_CALL days. */
    static List<Instant> days(List<String> dates, Instant now) {
        LocalDate today = LocalDate.ofInstant(now, ZoneOffset.UTC);
        TreeSet<Instant> days = new TreeSet<>();
        for (String text : dates) {
            LocalDate day;
            try {
                if (!DAY_TEXT.matcher(text).matches()) {
                    throw new DateTimeParseException("not YYYY-MM-DD", text, 0);
                }
                day = LocalDate.parse(text);
            } catch (DateTimeParseException e) {
                throw new BusinessException("INVALID_DATES", "'" + text + "' is not a day YYYY-MM-DD");
            }
            if (day.isBefore(today)) {
                throw new BusinessException("INVALID_DATES", text + " is before today (UTC)");
            }
            days.add(day.atStartOfDay(ZoneOffset.UTC).toInstant());
        }
        if (days.size() > DAYS_PER_CALL) {
            throw new BusinessException("INVALID_DATES", "more than " + DAYS_PER_CALL + " days in one call");
        }
        if (days.isEmpty()) {
            throw new BusinessException("INVALID_DATES", "give at least one day");
        }
        return List.copyOf(days);
    }

    private static long vehicleKey(String vehicleId) {
        OptionalLong key = Ids.parse(vehicleId);
        if (key.isEmpty()) {
            throw notFound(vehicleId);
        }
        return key.getAsLong();
    }

    private static BusinessException notFound(String vehicleId) {
        return new BusinessException("VEHICLE_NOT_FOUND", "vehicle '" + vehicleId + "' does not exist");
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
