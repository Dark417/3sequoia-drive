package com.sequoiadrive.booking;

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
import com.sequoiadrive.common.UncodedException;
import java.time.Clock;
import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/** The booking subgraph of contracts/graphql/booking.graphqls; the same rules as 2python's schema.py. */
@DgsComponent
public class BookingFetchers {
    private static final Logger log = LoggerFactory.getLogger(BookingFetchers.class);

    private final Reservations reservations;
    private final FleetClient fleet;
    private final Clock clock;
    private final Tokens tokens;

    BookingFetchers(Reservations reservations, FleetClient fleet, Clock clock, Tokens tokens) {
        this.reservations = reservations;
        this.fleet = fleet;
        this.clock = clock;
        this.tokens = tokens;
    }

    /** The token's sub, or null for a missing, malformed, expired or forged token (Design Doc 4.8). */
    private String customer(DgsDataFetchingEnvironment dfe) {
        // Java/Spring-specific: the headers of this GraphQL request (DGS request data, not a servlet thread-local).
        var request = DgsContext.getRequestData(dfe);
        String header = request == null || request.getHeaders() == null ? null : request.getHeaders().getFirst("Authorization");
        return tokens.verify(Bearer.token(header), clock.instant());
    }

    /** The signed-in customer's id, else UNAUTHENTICATED. Called before anything else. */
    private String signedIn(DgsDataFetchingEnvironment dfe) {
        String customerId = customer(dfe);
        if (customerId == null) {
            throw new BusinessException("UNAUTHENTICATED", "sign in first");
        }
        return customerId;
    }

    /** Quote's GraphQL shape; money stays long (integer cents) and is served as Int. */
    public record Quote(Map<String, String> vehicle, Instant pickupAt, Instant returnAt, int days, long dailyRateCents,
            long subtotalCents, long taxCents, long totalCents) {}

    private static BusinessException vehicleNotFound(String vehicleId) {
        return new BusinessException("VEHICLE_NOT_FOUND", "vehicle '" + vehicleId + "' does not exist");
    }

    /** Not a business error: no extensions.code, and never VEHICLE_UNAVAILABLE (Design Doc 4.6). */
    private static RuntimeException fleetDown(FleetClient.FleetException e) {
        String text = e.isUnreachable() ? "fleet-service is not reachable: " : "fleet-service gave an unexpected answer: ";
        return new UncodedException(text + e.getMessage(), e);
    }

    /** Steps 1 to 3 of Design Doc 4.2, shared by quote and createReservation. */
    private Pricing.Price price(String vehicleId, Instant pickupAt, Instant returnAt) {
        Pricing.validateTimes(pickupAt, returnAt, clock.instant()).ifPresent(code -> {
            throw new BusinessException(code, "the rental times are not allowed");
        });
        long rate;
        try {
            rate = fleet.getDailyRate(vehicleId);
        } catch (FleetClient.VehicleNotFoundException e) {
            throw vehicleNotFound(vehicleId);
        } catch (FleetClient.FleetException e) {
            throw fleetDown(e);
        }
        return Pricing.quote(rate, pickupAt, returnAt);
    }

    @DgsQuery
    public Quote quote(@InputArgument("vehicleId") String vehicleId, @InputArgument("pickupAt") Instant pickupAt,
            @InputArgument("returnAt") Instant returnAt) {
        pickupAt = Pricing.wholeSeconds(pickupAt);
        returnAt = Pricing.wholeSeconds(returnAt);
        Pricing.Price p = price(vehicleId, pickupAt, returnAt);
        return new Quote(Map.of("id", vehicleId), pickupAt, returnAt, p.days(), p.dailyRateCents(), p.subtotalCents(),
                p.taxCents(), p.totalCents());
    }

    @DgsQuery
    public List<Reservation> reservations(DgsDataFetchingEnvironment dfe) {
        return reservations.list(signedIn(dfe));
    }

    @DgsQuery
    public Reservation reservation(@InputArgument("confirmationCode") String confirmationCode, DgsDataFetchingEnvironment dfe) {
        return reservations.find(confirmationCode, signedIn(dfe)).orElse(null);
    }

    @DgsMutation
    public Reservation createReservation(@InputArgument("vehicleId") String vehicleId,
            @InputArgument("pickupAt") Instant pickupAt, @InputArgument("returnAt") Instant returnAt,
            DgsDataFetchingEnvironment dfe) {
        String customerId = signedIn(dfe); // before any input check or call to fleet
        // Design Doc 4.2 and 4.4: hold first, then the row; a hold may outlive a reservation, never the reverse.
        pickupAt = Pricing.wholeSeconds(pickupAt);
        returnAt = Pricing.wholeSeconds(returnAt);
        Pricing.Price price = price(vehicleId, pickupAt, returnAt); // steps 1-3
        String reservationId = UUID.randomUUID().toString(); // step 4: the id exists before the hold
        try {
            fleet.createHold(vehicleId, pickupAt, returnAt, reservationId); // step 5
        } catch (FleetClient.VehicleUnavailableException e) {
            throw new BusinessException("VEHICLE_UNAVAILABLE", "the vehicle is booked for an overlapping time");
        } catch (FleetClient.VehicleNotFoundException e) {
            throw vehicleNotFound(vehicleId);
        } catch (FleetClient.FleetException e) {
            throw fleetDown(e);
        }
        try {
            return reservations.insert(reservationId, customerId, vehicleId, pickupAt, returnAt, price,
                    clock.instant()); // step 6
        } catch (RuntimeException e) {
            try {
                fleet.releaseHold(reservationId);
            } catch (FleetClient.FleetException ignored) {
                // Then the hold is an orphan (known issue), not a double booking.
            }
            throw e;
        }
    }

    @DgsMutation
    public Reservation cancelReservation(@InputArgument("confirmationCode") String confirmationCode,
            DgsDataFetchingEnvironment dfe) {
        String customerId = signedIn(dfe);
        // Design Doc 4.4: commit CANCELLED first, then release the hold.
        Reservation row = reservations.cancel(confirmationCode, customerId, clock.instant());
        try {
            fleet.releaseHold(row.getId());
        } catch (FleetClient.FleetException e) {
            // The cancel is committed and cannot be repeated; the hold stays as an orphan (known issue, Design Doc 4.4).
            log.warn("ReleaseHold failed for cancelled reservation {}", row.getId(), e);
        }
        return row;
    }

    @DgsData(parentType = "Reservation", field = "vehicle")
    public Map<String, String> reservationVehicle(DgsDataFetchingEnvironment env) {
        Reservation r = env.getSource();
        return Map.of("id", r.getVehicleId());
    }

    @DgsData(parentType = "Reservation", field = "customer")
    public Map<String, String> reservationCustomer(DgsDataFetchingEnvironment env) {
        Reservation r = env.getSource();
        return Map.of("id", r.getCustomerId());
    }

    // _entities: an unknown id, another customer's, or nobody signed in gives null for that representation, not an error.
    @DgsEntityFetcher(name = "Reservation")
    public Reservation reservationEntity(Map<String, Object> representation, DgsDataFetchingEnvironment dfe) {
        String customerId = customer(dfe);
        return customerId != null && representation.get("id") instanceof String id
                ? reservations.findById(id, customerId).orElse(null) : null;
    }
}
