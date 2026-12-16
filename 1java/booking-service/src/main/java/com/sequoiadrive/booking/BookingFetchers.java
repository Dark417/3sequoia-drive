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
import io.grpc.Deadline;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneOffset;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.TimeUnit;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/** The booking subgraph of contracts/graphql/booking.graphqls; the same rules as 2python's schema.py. */
@DgsComponent
public class BookingFetchers {
    private static final Logger log = LoggerFactory.getLogger(BookingFetchers.class);

    /** All gRPC calls of one createReservation; with SQLite's 5 s wait for the write lock below the gateway's 10 s. */
    static final Duration CREATE_CALLS = Duration.ofSeconds(4);
    /** After this no reservation is committed: the gateway has answered 504, or is about to. */
    static final Duration CREATE = Duration.ofSeconds(9);
    static final Duration CHANGE = Duration.ofSeconds(8); // changeReservationDates still waits up to 1 s for the release of the old hold
    static final Duration UNDO = Duration.ofSeconds(1); // ReleaseHold after a CreateHold without an answer, and CreateHold again with another confirmation code

    private final Reservations reservations;
    private final Counter counter;
    private final Changes changes;
    private final NoShows noShows;
    private final FleetClient fleet;
    private final UserClient users;
    private final Clock clock;
    private final Tokens tokens;

    BookingFetchers(Reservations reservations, Counter counter, Changes changes, NoShows noShows, FleetClient fleet, UserClient users,
            Clock clock, Tokens tokens) {
        this.reservations = reservations;
        this.counter = counter;
        this.changes = changes;
        this.noShows = noShows;
        this.fleet = fleet;
        this.users = users;
        this.clock = clock;
        this.tokens = tokens;
    }

    /** Who is asking, or null for a missing, malformed, expired or forged token (Design Doc 4.8). */
    private Tokens.Identity identity(DgsDataFetchingEnvironment dfe) {
        // Java/Spring-specific: the headers of this GraphQL request (DGS request data, not a servlet thread-local).
        var request = DgsContext.getRequestData(dfe);
        String header = request == null || request.getHeaders() == null ? null : request.getHeaders().getFirst("Authorization");
        return tokens.identity(Bearer.token(header), clock.instant());
    }

    /** The token's sub, or null when nobody is signed in. */
    private String customer(DgsDataFetchingEnvironment dfe) {
        Tokens.Identity who = identity(dfe);
        return who == null ? null : who.sub();
    }

    /** The signed-in customer's id, else UNAUTHENTICATED. Called before anything else. */
    private String signedIn(DgsDataFetchingEnvironment dfe) {
        String customerId = customer(dfe);
        if (customerId == null) {
            throw unauthenticated();
        }
        return customerId;
    }

    /** UNAUTHENTICATED, then FORBIDDEN unless the token says STAFF or ADMIN. Called before anything else. */
    private void staffOnly(DgsDataFetchingEnvironment dfe) {
        Tokens.Identity who = identity(dfe);
        if (who == null) {
            throw unauthenticated();
        }
        if (!who.isStaff()) {
            throw new BusinessException("FORBIDDEN", "only staff can do this");
        }
    }

    private static BusinessException unauthenticated() {
        return new BusinessException("UNAUTHENTICATED", "sign in first");
    }

    private static Deadline after(Duration time) {
        return Deadline.after(time.toMillis(), TimeUnit.MILLISECONDS);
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

    /** As fleetDown: no extensions.code. An unknown licence never lets a booking through. */
    private static RuntimeException usersDown(UserClient.UserServiceException e) {
        String text = e.isUnreachable() ? "user-service is not reachable: " : "user-service gave an unexpected answer: ";
        return new UncodedException(text + e.getMessage(), e);
    }

    private void checkTimes(Instant pickupAt, Instant returnAt) {
        Pricing.validateTimes(pickupAt, returnAt, clock.instant()).ifPresent(code -> {
            throw new BusinessException(code, "the rental times are not allowed");
        });
    }

    /** Only a date on file that is before the pick-up date (UTC) blocks; no date does not (user's card, 2026-12-15). */
    private void checkLicence(String customerId, Instant pickupAt, Deadline deadline) {
        String expires;
        try {
            expires = users.getCustomer(customerId, deadline).orElseThrow(BookingFetchers::unauthenticated).getLicenseExpiresOn(); // no account left
        } catch (UserClient.UserServiceException e) {
            throw usersDown(e);
        }
        if (!expires.isEmpty() && LocalDate.parse(expires).isBefore(LocalDate.ofInstant(pickupAt, ZoneOffset.UTC))) {
            throw new BusinessException("LICENSE_EXPIRED", "the driving licence on file expires before the pick-up date");
        }
    }

    /** Steps 2 and 3 of Design Doc 4.2, shared by quote and createReservation; the times are already checked. */
    private Pricing.Price price(String vehicleId, Instant pickupAt, Instant returnAt, Deadline deadline) {
        long rate;
        try {
            rate = fleet.getDailyRate(vehicleId, deadline);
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
        checkTimes(pickupAt, returnAt);
        Pricing.Price p = price(vehicleId, pickupAt, returnAt, after(FleetClient.TIMEOUT));
        return quote(vehicleId, pickupAt, returnAt, p);
    }

    private static Quote quote(String vehicleId, Instant pickupAt, Instant returnAt, Pricing.Price p) {
        return new Quote(Map.of("id", vehicleId), pickupAt, returnAt, p.days(), p.dailyRateCents(), p.subtotalCents(),
                p.taxCents(), p.totalCents());
    }

    private static BusinessException cannotChange() {
        return new BusinessException("CANNOT_CHANGE", "only a confirmed reservation before pickup can be changed");
    }

    /** What quoteChange and changeReservationDates check first, in the contract's order; the times are in whole seconds already. */
    private Reservation changeable(String customerId, String confirmationCode, Instant pickupAt, Instant returnAt) {
        checkTimes(pickupAt, returnAt);
        Reservation row = reservations.find(confirmationCode, customerId).orElseThrow(
                () -> new BusinessException("RESERVATION_NOT_FOUND", "no reservation '" + confirmationCode + "'"));
        if (!row.canChange(clock.instant())) {
            throw cannotChange();
        }
        return row;
    }

    @DgsQuery
    public Quote quoteChange(@InputArgument("confirmationCode") String confirmationCode, @InputArgument("pickupAt") Instant pickupAt,
            @InputArgument("returnAt") Instant returnAt, DgsDataFetchingEnvironment dfe) {
        String customerId = signedIn(dfe);
        pickupAt = Pricing.wholeSeconds(pickupAt);
        returnAt = Pricing.wholeSeconds(returnAt);
        Reservation row = changeable(customerId, confirmationCode, pickupAt, returnAt);
        return quote(row.getVehicleId(), pickupAt, returnAt, Pricing.quote(row.getDailyRateCents(), pickupAt, returnAt));
    }

    @DgsMutation
    public Reservation changeReservationDates(@InputArgument("confirmationCode") String confirmationCode,
            @InputArgument("pickupAt") Instant pickupAt, @InputArgument("returnAt") Instant returnAt, DgsDataFetchingEnvironment dfe) {
        String customerId = signedIn(dfe);
        pickupAt = Pricing.wholeSeconds(pickupAt);
        returnAt = Pricing.wholeSeconds(returnAt);
        Deadline commitBy = after(CHANGE); // before the first read: it may wait for a connection, too
        Deadline deadline = after(CREATE_CALLS);
        Reservation row = changeable(customerId, confirmationCode, pickupAt, returnAt);
        checkLicence(customerId, pickupAt, deadline);
        Pricing.Price p = Pricing.quote(row.getDailyRateCents(), pickupAt, returnAt); // card D2: the rate of the reservation
        try {
            return changes.replaceHold(row, row.getVehicleId(), pickupAt, returnAt, deadline, commitBy, Map.of("pickupAt", pickupAt,
                    "returnAt", returnAt, "days", p.days(), "subtotalCents", p.subtotalCents(), "taxCents", p.taxCents(), "totalCents", p.totalCents()),
                    () -> row.canChange(clock.instant()))
                    .orElseThrow(BookingFetchers::cannotChange); // cancelled, handed over or changed at the same moment
        } catch (FleetClient.VehicleUnavailableException | FleetClient.VehicleNotFoundException e) {
            if (reservations.find(confirmationCode, customerId).filter(r -> r.getStatus() == ReservationStatus.CONFIRMED).isEmpty()) {
                throw cannotChange(); // cancelled or handed over meanwhile: its old hold is gone
            }
            throw new BusinessException("VEHICLE_UNAVAILABLE", "the vehicle is not free for the new time");
        } catch (FleetClient.FleetException e) {
            throw fleetDown(e);
        }
    }

    @DgsQuery
    public List<Reservation> reservations(DgsDataFetchingEnvironment dfe) {
        return reservations.list(signedIn(dfe));
    }

    @DgsQuery
    public Reservation reservation(@InputArgument("confirmationCode") String confirmationCode, DgsDataFetchingEnvironment dfe) {
        return reservations.find(confirmationCode, signedIn(dfe)).orElse(null);
    }

    /** The same CreateHold again, with the confirmation code the reservation has now (P6, card D4). */
    private void tellTheHold(Reservation row) {
        try {
            fleet.createHold(row.getVehicleId(), row.getPickupAt(), row.getReturnAt(), row.getId(), row.getConfirmationCode(), "", after(UNDO));
        } catch (FleetClient.FleetException e) {
            throw fleetDown(e);
        }
    }

    /** The vehicle that is held now, and the price. */
    private record Held(String vehicleId, Pricing.Price price) {}

    private interface TakeHold {
        Held take(String reservationId, String confirmationCode, Deadline deadline);
    }

    @DgsMutation
    public Reservation createReservation(@InputArgument("vehicleId") String vehicleId,
            @InputArgument("pickupAt") Instant pickupAt, @InputArgument("returnAt") Instant returnAt,
            DgsDataFetchingEnvironment dfe) {
        String customerId = signedIn(dfe); // before any input check or call to fleet
        Instant from = Pricing.wholeSeconds(pickupAt);
        Instant to = Pricing.wholeSeconds(returnAt);
        return book(customerId, from, to, null, (reservationId, confirmationCode, deadline) -> {
            Pricing.Price price = price(vehicleId, from, to, deadline); // steps 2 and 3
            try {
                fleet.createHold(vehicleId, from, to, reservationId, confirmationCode, "", deadline); // step 5
            } catch (FleetClient.VehicleUnavailableException e) {
                throw new BusinessException("VEHICLE_UNAVAILABLE", "the vehicle is not free for that time");
            } catch (FleetClient.VehicleNotFoundException e) {
                throw vehicleNotFound(vehicleId);
            }
            return new Held(vehicleId, price);
        });
    }

    private static BusinessException classUnavailable(String vehicleClass) {
        return new BusinessException("CLASS_UNAVAILABLE", "no " + vehicleClass + " is free at this location for that time");
    }

    @DgsQuery
    public Quote quoteClass(@InputArgument("locationId") String locationId, @InputArgument("vehicleClass") String vehicleClass,
            @InputArgument("pickupAt") Instant pickupAt, @InputArgument("returnAt") Instant returnAt) {
        pickupAt = Pricing.wholeSeconds(pickupAt);
        returnAt = Pricing.wholeSeconds(returnAt);
        checkTimes(pickupAt, returnAt);
        FleetClient.ClassOffer offer;
        try {
            offer = fleet.getClassOffer(locationId, vehicleClass, pickupAt, returnAt);
        } catch (FleetClient.ClassUnavailableException e) {
            throw classUnavailable(vehicleClass);
        } catch (FleetClient.FleetException e) {
            throw fleetDown(e);
        }
        return quote(offer.vehicleId(), pickupAt, returnAt, Pricing.quote(offer.dailyRateCents(), pickupAt, returnAt));
    }

    @DgsMutation
    public Reservation createClassReservation(@InputArgument("locationId") String locationId, @InputArgument("vehicleClass") String vehicleClass,
            @InputArgument("pickupAt") Instant pickupAt, @InputArgument("returnAt") Instant returnAt, DgsDataFetchingEnvironment dfe) {
        String customerId = signedIn(dfe);
        Instant from = Pricing.wholeSeconds(pickupAt);
        Instant to = Pricing.wholeSeconds(returnAt);
        return book(customerId, from, to, vehicleClass, (reservationId, confirmationCode, deadline) -> {
            try {
                FleetClient.ClassOffer held = fleet.createClassHold(locationId, vehicleClass, from, to, reservationId, confirmationCode, deadline);
                return new Held(held.vehicleId(), Pricing.quote(held.dailyRateCents(), from, to));
            } catch (FleetClient.ClassUnavailableException e) {
                throw classUnavailable(vehicleClass);
            }
        });
    }

    /** Design Doc 4.2 and 4.4: hold first, then the row; a hold may outlive a reservation, never the reverse. */
    private Reservation book(String customerId, Instant pickupAt, Instant returnAt, String bookedClass, TakeHold takeHold) {
        checkTimes(pickupAt, returnAt); // step 1
        Deadline commitBy = after(CREATE);
        Deadline deadline = after(CREATE_CALLS); // shared: a slow call leaves less for the next, never for the commit
        checkLicence(customerId, pickupAt, deadline);
        String reservationId = UUID.randomUUID().toString(); // step 4: the id exists before the hold
        String confirmationCode = reservations.newCode();
        Held held;
        try {
            held = takeHold.take(reservationId, confirmationCode, deadline);
        } catch (FleetClient.FleetException e) {
            if (e.isUnreachable()) { // no answer: fleet may have written the hold all the same
                try {
                    fleet.releaseHold(reservationId, UNDO);
                } catch (FleetClient.FleetException ignored) {
                    // Then it may be an orphan (known issue), not a double booking.
                }
            }
            throw fleetDown(e);
        }
        try {
            return reservations.insert(new Reservation(reservationId, confirmationCode, held.vehicleId(), customerId, pickupAt, returnAt,
                    held.price(), clock.instant(), bookedClass), commitBy, this::tellTheHold); // step 6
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
            fleet.releaseHold(row.getHold());
        } catch (FleetClient.FleetException e) {
            // The cancel is committed and cannot be repeated; the hold stays as an orphan (known issue, Design Doc 4.4).
            log.warn("ReleaseHold failed for cancelled reservation {}", row.getId(), e);
        }
        return row;
    }

    @DgsQuery
    public List<Reservation> staffReservations(@InputArgument("confirmationCode") String confirmationCode,
            @InputArgument("email") String email, DgsDataFetchingEnvironment dfe) {
        staffOnly(dfe);
        if ((confirmationCode == null) == (email == null)) {
            throw new BusinessException("BAD_USER_INPUT", "give a confirmation code or an email, not both");
        }
        if (email == null) {
            return counter.find(confirmationCode).stream().toList();
        }
        try {
            return users.findByEmail(email).map(customer -> reservations.list(customer.getId())).orElse(List.of());
        } catch (UserClient.UserServiceException e) {
            throw usersDown(e);
        }
    }

    @DgsMutation
    public Reservation pickUp(@InputArgument("confirmationCode") String confirmationCode, @InputArgument("odometer") int odometer,
            @InputArgument("fuel") int fuel, @InputArgument("vehicleId") String vehicleId, DgsDataFetchingEnvironment dfe) {
        staffOnly(dfe);
        try {
            return counter.pickUp(confirmationCode, odometer, fuel, Pricing.wholeSeconds(clock.instant()), vehicleId);
        } catch (FleetClient.VehicleUnavailableException e) {
            throw new BusinessException("VEHICLE_UNAVAILABLE", "the vehicle is not free until the return");
        } catch (FleetClient.FleetException e) {
            throw fleetDown(e);
        }
    }

    @DgsMutation
    public Reservation returnVehicle(@InputArgument("confirmationCode") String confirmationCode, @InputArgument("odometer") int odometer,
            @InputArgument("fuel") int fuel, DgsDataFetchingEnvironment dfe) {
        staffOnly(dfe);
        return counter.returnVehicle(confirmationCode, odometer, fuel, Pricing.wholeSeconds(clock.instant()));
    }

    @DgsMutation
    public int markNoShows(DgsDataFetchingEnvironment dfe) {
        staffOnly(dfe);
        return noShows.mark();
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
