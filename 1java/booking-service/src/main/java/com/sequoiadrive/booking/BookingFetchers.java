package com.sequoiadrive.booking;

import com.netflix.graphql.dgs.DgsComponent;
import com.netflix.graphql.dgs.DgsData;
import com.netflix.graphql.dgs.DgsDataFetchingEnvironment;
import com.netflix.graphql.dgs.DgsEntityFetcher;
import com.netflix.graphql.dgs.DgsMutation;
import com.netflix.graphql.dgs.DgsQuery;
import com.netflix.graphql.dgs.InputArgument;
import com.sequoiadrive.common.BusinessException;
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

    /** Every reservation belongs to this customer until P4-F3-T3 takes the signed-in one (as 2python did in P1). */
    static final String CUSTOMER_ID = "demo";

    private final Reservations reservations;
    private final FleetClient fleet;
    private final Clock clock;

    BookingFetchers(Reservations reservations, FleetClient fleet, Clock clock) {
        this.reservations = reservations;
        this.fleet = fleet;
        this.clock = clock;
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
        return new IllegalStateException(text + e.getMessage(), e);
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
    public List<Reservation> reservations() {
        return reservations.list(CUSTOMER_ID);
    }

    @DgsQuery
    public Reservation reservation(@InputArgument("confirmationCode") String confirmationCode) {
        return reservations.find(confirmationCode, CUSTOMER_ID).orElse(null);
    }

    @DgsMutation
    public Reservation createReservation(@InputArgument("vehicleId") String vehicleId,
            @InputArgument("pickupAt") Instant pickupAt, @InputArgument("returnAt") Instant returnAt) {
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
            return reservations.insert(reservationId, CUSTOMER_ID, vehicleId, pickupAt, returnAt, price,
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
    public Reservation cancelReservation(@InputArgument("confirmationCode") String confirmationCode) {
        // Design Doc 4.4: commit CANCELLED first, then release the hold.
        Reservation row = reservations.cancel(confirmationCode, CUSTOMER_ID, clock.instant());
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

    // _entities: an unknown id (or another customer's) gives null for that representation, not an error.
    @DgsEntityFetcher(name = "Reservation")
    public Reservation reservationEntity(Map<String, Object> representation) {
        return representation.get("id") instanceof String id ? reservations.findById(id, CUSTOMER_ID).orElse(null) : null;
    }
}
