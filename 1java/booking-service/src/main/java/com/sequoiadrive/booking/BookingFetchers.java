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
import com.sequoiadrive.common.Ids;
import com.sequoiadrive.common.Tokens;
import com.sequoiadrive.common.UncodedException;
import io.grpc.Deadline;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneOffset;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.CompletableFuture;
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
    private final PaymentClient payments;
    private final Pending pending;
    private final Reviews reviews;
    private final Undo undo;
    private final Clock clock;
    private final Tokens tokens;

    BookingFetchers(Reservations reservations, Counter counter, Changes changes, NoShows noShows, FleetClient fleet, UserClient users,
            PaymentClient payments, Pending pending, Reviews reviews, Undo undo, Clock clock, Tokens tokens) {
        this.reservations = reservations;
        this.counter = counter;
        this.changes = changes;
        this.noShows = noShows;
        this.fleet = fleet;
        this.users = users;
        this.payments = payments;
        this.pending = pending;
        this.reviews = reviews;
        this.undo = undo;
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
            long subtotalCents, long taxCents, long totalCents, List<Pricing.Item> lineItems, Map<String, String> pickupLocation,
            Map<String, String> dropoffLocation) {}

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

    /** P7: down, or too slow: booking cannot tell, and does the same. */
    private static RuntimeException notPaid(PaymentClient.PaymentException e) {
        return e.isUnreachable() ? new BusinessException("PAYMENT_TIMEOUT", "the bank did not answer in time; nothing was charged")
                : new UncodedException("payment-service gave an unexpected answer: " + e.getMessage(), e);
    }

    private static BusinessException declined() {
        return new BusinessException("PAYMENT_DECLINED", "the card was declined");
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

    /** Step 2 of Design Doc 4.2, shared by quote and createReservation. */
    private FleetClient.Offer vehicleOffer(String vehicleId, Deadline deadline) {
        try {
            return fleet.getVehicle(vehicleId, deadline);
        } catch (FleetClient.VehicleNotFoundException e) {
            throw vehicleNotFound(vehicleId);
        } catch (FleetClient.FleetException e) {
            throw fleetDown(e);
        }
    }

    /**
     * What the customer asks for; the same for a quote and a booking, for one vehicle and for a class. The times and options are checked.
     *
     * @param dropoffLocationId as given: null is the pick-up location, and so is its id
     */
    private record Wanted(Instant pickupAt, Instant returnAt, Map<String, Integer> options, String dropoffLocationId) {
        /** The drop-off location of a one-way rental from there, else "". */
        String oneWayTo(String pickupLocationId) {
            return dropoffLocationId == null || dropoffLocationId.equals(pickupLocationId) ? "" : dropoffLocationId;
        }

        String dropoff(String pickupLocationId) {
            return dropoffLocationId == null ? pickupLocationId : dropoffLocationId;
        }

        Pricing.Price price(FleetClient.Offer offer) {
            return Pricing.quote(offer.dailyRateCents(), pickupAt, returnAt, new Pricing.Extras(options,
                    oneWayTo(offer.locationId()).isEmpty() ? 0 : Pricing.ONE_WAY_FEE, offer.airportFeeCents()));
        }

        Quote quote(FleetClient.Offer offer) {
            return BookingFetchers.quote(offer.vehicleId(), pickupAt, returnAt, price(offer), offer.locationId(), dropoff(offer.locationId()));
        }
    }

    /** The rules that need no other service, in the contract's order. */
    private Wanted wanted(Instant pickupAt, Instant returnAt, String dropoffLocationId, DgsDataFetchingEnvironment dfe) {
        Instant from = Pricing.wholeSeconds(pickupAt);
        Instant to = Pricing.wholeSeconds(returnAt);
        checkTimes(from, to);
        List<Map<String, Object>> options = dfe.getArgument("options");
        try {
            return new Wanted(from, to, options == null ? Map.of() : Pricing.chosenOptions(options.stream()
                    .map(o -> new Pricing.Choice((String) o.get("code"), (Integer) o.get("quantity"))).toList()), dropoffLocationId);
        } catch (IllegalArgumentException e) {
            throw new BusinessException("INVALID_OPTION", "an option is unknown, given twice or over its limit");
        }
    }

    /** Only a one-way drop-off is asked of fleet: the pick-up location itself may be a host's place, which GetLocation hides. */
    private void checkDropoff(Wanted wanted, String pickupLocationId, Deadline deadline) {
        if (wanted.dropoffLocationId() == null || wanted.dropoffLocationId().equals(pickupLocationId)) {
            return;
        }
        try {
            fleet.checkLocation(wanted.dropoffLocationId(), deadline);
        } catch (FleetClient.LocationNotFoundException e) {
            throw new BusinessException("LOCATION_NOT_FOUND", "location '" + wanted.dropoffLocationId() + "' does not exist");
        }
    }

    @DgsQuery
    public Quote quote(@InputArgument("vehicleId") String vehicleId, @InputArgument("pickupAt") Instant pickupAt,
            @InputArgument("returnAt") Instant returnAt, @InputArgument("dropoffLocationId") String dropoffLocationId, DgsDataFetchingEnvironment dfe) {
        Wanted wanted = wanted(pickupAt, returnAt, dropoffLocationId, dfe);
        FleetClient.Offer offer = vehicleOffer(vehicleId, after(FleetClient.TIMEOUT));
        checkHostRules(offer, wanted, customer(dfe), false);
        try {
            checkDropoff(wanted, offer.locationId(), after(FleetClient.TIMEOUT));
        } catch (FleetClient.FleetException e) {
            throw fleetDown(e);
        }
        return wanted.quote(offer);
    }

    private static Quote quote(String vehicleId, Instant pickupAt, Instant returnAt, Pricing.Price p, String pickupLocationId, String dropoffLocationId) {
        return new Quote(Map.of("id", vehicleId), pickupAt, returnAt, p.days(), p.dailyRateCents(), p.subtotalCents(),
                p.taxCents(), p.totalCents(), p.items(), Map.of("id", pickupLocationId), Map.of("id", dropoffLocationId));
    }

    /** P7: what can be added to a rental. */
    @DgsQuery
    public List<Pricing.Option> rentalOptions() {
        return Pricing.OPTIONS;
    }

    /** Card P6-C1: the customer has seen another total. Null: not checked. */
    private static void checkExpected(Integer expectedTotalCents, Pricing.Price price) {
        if (expectedTotalCents != null && expectedTotalCents != price.totalCents()) {
            throw new BusinessException("PRICE_CHANGED", "the price has changed", Map.of("totalCents", price.totalCents()));
        }
    }

    /** The price for other dates: the daily rate (card D2 of P6), the options and the fees as they were booked. */
    private static Pricing.Price newPrice(Reservation row, Instant pickupAt, Instant returnAt) {
        Map<String, Integer> options = new HashMap<>();
        Map<String, Long> fees = new HashMap<>();
        for (Pricing.Item item : row.getLineItems()) {
            if (item.kind().equals("OPTION")) {
                options.put(item.optionCode(), item.quantity());
            } else {
                fees.put(item.kind(), item.amountCents());
            }
        }
        return Pricing.quote(row.getDailyRateCents(), pickupAt, returnAt,
                new Pricing.Extras(options, fees.getOrDefault("ONE_WAY_FEE", 0L), fees.getOrDefault("AIRPORT_FEE", 0L)));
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
        // P9, PR #15 round 5 (card PR15-R5-1 = A): the host approves every booking of this vehicle and has not seen the new dates
        if (row.getHostId() != null && !vehicleOffer(row.getVehicleId(), after(FleetClient.TIMEOUT)).instantBook()) {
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
        String pickup = row.getPickupLocationId() != null ? row.getPickupLocationId()
                : vehicleOffer(row.getVehicleId(), after(FleetClient.TIMEOUT)).locationId(); // from before P7: not known
        return quote(row.getVehicleId(), pickupAt, returnAt, newPrice(row, pickupAt, returnAt), pickup,
                row.getDropoffLocationId() != null ? row.getDropoffLocationId() : pickup);
    }

    @DgsMutation
    public Reservation changeReservationDates(@InputArgument("confirmationCode") String confirmationCode,
            @InputArgument("pickupAt") Instant pickupAt, @InputArgument("returnAt") Instant returnAt,
            @InputArgument("expectedTotalCents") Integer expectedTotalCents, DgsDataFetchingEnvironment dfe) {
        String customerId = signedIn(dfe);
        pickupAt = Pricing.wholeSeconds(pickupAt);
        returnAt = Pricing.wholeSeconds(returnAt);
        Deadline commitBy = after(CHANGE); // before the first read: it may wait for a connection, too
        Deadline deadline = after(CREATE_CALLS);
        Reservation row = changeable(customerId, confirmationCode, pickupAt, returnAt);
        checkLicence(customerId, pickupAt, deadline);
        Pricing.Price price = newPrice(row, pickupAt, returnAt);
        checkExpected(expectedTotalCents, price);
        try {
            return changes.replaceHold(row, row.getVehicleId(), pickupAt, returnAt, deadline, commitBy, Map.of("pickupAt", pickupAt, "returnAt", returnAt),
                    "", () -> row.canChange(clock.instant()), price, () -> {
                        // P9, PR #15 round 6: the host may have turned instantBook off since `changeable` read it. Read it again now that
                        // the new hold is written, as createReservation does: a change from before the hold counts, and the old hold stays.
                        if (row.getHostId() != null && !vehicleOffer(row.getVehicleId(), deadline).instantBook()) {
                            throw cannotChange();
                        }
                    })
                    .orElseThrow(BookingFetchers::cannotChange); // cancelled, handed over or changed at the same moment
        } catch (FleetClient.VehicleUnavailableException | FleetClient.VehicleNotFoundException e) {
            if (reservations.find(confirmationCode, customerId).filter(r -> r.getStatus() == ReservationStatus.CONFIRMED).isEmpty()) {
                throw cannotChange(); // cancelled or handed over meanwhile: its old hold is gone
            }
            throw new BusinessException("VEHICLE_UNAVAILABLE", "the vehicle is not free for the new time");
        } catch (FleetClient.FleetException e) {
            throw fleetDown(e);
        } catch (PaymentClient.DeclinedException e) {
            throw declined();
        } catch (PaymentClient.PaymentException e) {
            throw notPaid(e);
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
            fleet.createHold(row.getVehicleId(), row.getPickupAt(), row.getReturnAt(), row.getId(), row.getConfirmationCode(), "",
                    "", row.oneWayTo(), after(UNDO));
        } catch (FleetClient.FleetException e) {
            throw fleetDown(e);
        }
    }

    private interface TakeHold {
        /** What is held now. */
        FleetClient.Offer take(String reservationId, String confirmationCode, Deadline deadline);
    }

    @DgsMutation
    public Reservation createReservation(@InputArgument("vehicleId") String vehicleId,
            @InputArgument("pickupAt") Instant pickupAt, @InputArgument("returnAt") Instant returnAt,
            @InputArgument("dropoffLocationId") String dropoffLocationId, @InputArgument("paymentMethod") String paymentMethod,
            @InputArgument("expectedTotalCents") Integer expectedTotalCents, DgsDataFetchingEnvironment dfe) {
        String customerId = signedIn(dfe); // before any input check or call to fleet
        Wanted wanted = wanted(pickupAt, returnAt, dropoffLocationId, dfe);
        return book(customerId, wanted, null, paymentMethod, expectedTotalCents, (reservationId, confirmationCode, deadline) -> {
            FleetClient.Offer offer = vehicleOffer(vehicleId, deadline); // steps 2 and 3
            checkHostRules(offer, wanted, customerId, true);
            checkDropoff(wanted, offer.locationId(), deadline);
            try {
                fleet.createHold(vehicleId, wanted.pickupAt(), wanted.returnAt(), reservationId, confirmationCode, "", offer.locationId(),
                        wanted.oneWayTo(offer.locationId()), deadline); // step 5
            } catch (FleetClient.VehicleUnavailableException e) {
                throw new BusinessException("VEHICLE_UNAVAILABLE", "the vehicle is not free for that time");
            } catch (FleetClient.VehicleNotFoundException e) {
                throw vehicleNotFound(vehicleId);
            }
            if (offer.ownerId().isEmpty()) {
                return offer;
            }
            // P9, PR #15 finding 1: the host may have changed the offer (instantBook) between the read and the hold. Read it again
            // now that the hold is written: a change from before the hold counts, a change after it is too late for this booking.
            try {
                FleetClient.Offer now = vehicleOffer(vehicleId, deadline);
                checkHostRules(now, wanted, customerId, true);
                return now;
            } catch (RuntimeException e) {
                undo.release(reservationId);
                throw e;
            }
        });
    }

    static final Duration REQUEST_HOURS = Duration.ofHours(24); // P9, card D3: how long the host has to answer a request at most
    static final Duration ANSWER_BEFORE_PICKUP = Duration.ofHours(1); // ... and the answer comes at least this long before the pick-up
    static final Duration REQUEST_BEFORE_PICKUP = Duration.ofHours(2); // a request closer to the pick-up is TOO_LATE_TO_REQUEST

    /** P9, after VEHICLE_NOT_FOUND: OWN_VEHICLE, NOT_FOR_HOST_VEHICLES (card D8), then (booking only) TOO_LATE_TO_REQUEST. */
    private void checkHostRules(FleetClient.Offer offer, Wanted wanted, String viewer, boolean booking) {
        if (offer.ownerId().isEmpty()) {
            return;
        }
        if (offer.ownerId().equals(viewer)) {
            throw new BusinessException("OWN_VEHICLE", "this is your own vehicle");
        }
        if (!wanted.options().isEmpty() || !wanted.oneWayTo(offer.locationId()).isEmpty()) {
            throw new BusinessException("NOT_FOR_HOST_VEHICLES", "a host's vehicle has no options and no one-way rental");
        }
        if (booking && !offer.instantBook() && Duration.between(clock.instant(), wanted.pickupAt()).compareTo(REQUEST_BEFORE_PICKUP) < 0) {
            throw new BusinessException("TOO_LATE_TO_REQUEST", "the host could not answer in time: the pick-up is less than 2 hours away");
        }
    }

    private static BusinessException classUnavailable(String vehicleClass) {
        return new BusinessException("CLASS_UNAVAILABLE", "no " + vehicleClass + " is free at this location for that time");
    }

    @DgsQuery
    public Quote quoteClass(@InputArgument("locationId") String locationId, @InputArgument("vehicleClass") String vehicleClass,
            @InputArgument("pickupAt") Instant pickupAt, @InputArgument("returnAt") Instant returnAt,
            @InputArgument("dropoffLocationId") String dropoffLocationId, DgsDataFetchingEnvironment dfe) {
        Wanted wanted = wanted(pickupAt, returnAt, dropoffLocationId, dfe);
        try {
            checkDropoff(wanted, locationId, after(FleetClient.TIMEOUT));
            return wanted.quote(fleet.getClassOffer(locationId, vehicleClass, wanted.pickupAt(), wanted.returnAt(), wanted.oneWayTo(locationId)));
        } catch (FleetClient.ClassUnavailableException e) {
            throw classUnavailable(vehicleClass);
        } catch (FleetClient.FleetException e) {
            throw fleetDown(e);
        }
    }

    @DgsMutation
    public Reservation createClassReservation(@InputArgument("locationId") String locationId, @InputArgument("vehicleClass") String vehicleClass,
            @InputArgument("pickupAt") Instant pickupAt, @InputArgument("returnAt") Instant returnAt,
            @InputArgument("dropoffLocationId") String dropoffLocationId, @InputArgument("paymentMethod") String paymentMethod,
            @InputArgument("expectedTotalCents") Integer expectedTotalCents, DgsDataFetchingEnvironment dfe) {
        String customerId = signedIn(dfe);
        Wanted wanted = wanted(pickupAt, returnAt, dropoffLocationId, dfe);
        return book(customerId, wanted, vehicleClass, paymentMethod, expectedTotalCents, (reservationId, confirmationCode, deadline) -> {
            checkDropoff(wanted, locationId, deadline);
            try {
                return fleet.createClassHold(locationId, vehicleClass, wanted.pickupAt(), wanted.returnAt(), reservationId, confirmationCode,
                        wanted.oneWayTo(locationId), deadline);
            } catch (FleetClient.ClassUnavailableException e) {
                throw classUnavailable(vehicleClass);
            }
        });
    }

    /**
     * Design Doc 4.2 and 4.4: hold first, then the row; a hold may outlive a reservation, never the reverse. P7: the authorization comes
     * between the two, by the same rule.
     */
    private Reservation book(String customerId, Wanted wanted, String bookedClass, String paymentMethod, Integer expectedTotalCents, TakeHold takeHold) {
        Deadline commitBy = after(CREATE);
        Deadline deadline = after(CREATE_CALLS); // shared: a slow call leaves less for the next, never for the commit
        checkLicence(customerId, wanted.pickupAt(), deadline);
        String reservationId = UUID.randomUUID().toString(); // step 4: the id exists before the hold
        String confirmationCode = reservations.newCode();
        FleetClient.Offer held;
        try {
            held = takeHold.take(reservationId, confirmationCode, deadline);
        } catch (FleetClient.FleetException e) {
            if (e.isUnreachable()) { // no answer: fleet may have written the hold all the same
                undo.release(reservationId);
            }
            throw fleetDown(e);
        }
        String card = paymentMethod == null ? "TEST_APPROVED" : paymentMethod;
        String authorization = null; // not null: there is one
        try {
            Pricing.Price price = wanted.price(held);
            checkExpected(expectedTotalCents, price);
            String key = reservationId + ":auth:1";
            try {
                undo.authorize(key, reservationId, price.totalCents(), card, Changes.AUTHORIZE);
            } catch (PaymentClient.DeclinedException e) {
                throw declined();
            } catch (PaymentClient.PaymentException e) {
                throw notPaid(e);
            }
            authorization = key;
            Instant now = clock.instant();
            Reservation row = new Reservation(reservationId, confirmationCode, held.vehicleId(), customerId, wanted.pickupAt(),
                    wanted.returnAt(), price, now, bookedClass).withRoute(held.locationId(), wanted.dropoff(held.locationId()))
                    .withPayment(card, key).withHost(held.ownerId(), held.pickupAddress());
            if (!held.ownerId().isEmpty() && !held.instantBook()) { // P9: waits for the host, held and authorized already (cards D3, D4)
                Instant byTime = Pricing.wholeSeconds(now).plus(REQUEST_HOURS);
                Instant beforePickup = wanted.pickupAt().minus(ANSWER_BEFORE_PICKUP);
                row.asRequest(byTime.isBefore(beforePickup) ? byTime : beforePickup);
            }
            return reservations.insert(row, commitBy, this::tellTheHold); // step 6
        } catch (RuntimeException e) {
            undo.both(reservationId, authorization, reservationId);
            throw e;
        }
    }

    @DgsMutation
    public Reservation cancelReservation(@InputArgument("confirmationCode") String confirmationCode,
            DgsDataFetchingEnvironment dfe) {
        String customerId = signedIn(dfe);
        // Design Doc 4.4: commit CANCELLED first, then release the hold.
        Reservation row = reservations.cancel(confirmationCode, customerId, clock.instant());
        // The cancel is committed and cannot be repeated: a hold that stays is an orphan for the hourly clean-up, the authorization is given
        // back within a minute (Pending).
        Undo.atOnce(() -> undo.release(row.getHold()), () -> pending.settle(row));
        return row;
    }

    private static BusinessException cannotAccept() {
        return new BusinessException("CANNOT_ACCEPT", "only a request that has not expired can be answered");
    }

    /** P9: the status is committed: release the hold and give the authorization back, as cancelReservation does (Design Doc 4.4). */
    private Reservation letGo(Reservation row) {
        Undo.atOnce(() -> undo.release(row.getHold()), () -> pending.settle(row));
        return row;
    }

    @DgsMutation
    public Reservation acceptReservation(@InputArgument("confirmationCode") String confirmationCode, DgsDataFetchingEnvironment dfe) {
        Reservation row = reservations.findForHost(confirmationCode, signedIn(dfe));
        return reservations.hostChanges(row, ReservationStatus.PENDING, ReservationStatus.CONFIRMED, false, false, clock::instant)
                .orElseThrow(BookingFetchers::cannotAccept);
    }

    @DgsMutation
    public Reservation declineReservation(@InputArgument("confirmationCode") String confirmationCode, DgsDataFetchingEnvironment dfe) {
        Reservation row = reservations.findForHost(confirmationCode, signedIn(dfe));
        return letGo(reservations.hostChanges(row, ReservationStatus.PENDING, ReservationStatus.DECLINED, true, false, clock::instant)
                .orElseThrow(BookingFetchers::cannotAccept));
    }

    /** Card D7: as cancelReservation does it for the customer; cancelledByHost is true. */
    @DgsMutation
    public Reservation hostCancelReservation(@InputArgument("confirmationCode") String confirmationCode, DgsDataFetchingEnvironment dfe) {
        Reservation row = reservations.findForHost(confirmationCode, signedIn(dfe));
        return letGo(reservations.hostChanges(row, ReservationStatus.CONFIRMED, ReservationStatus.CANCELLED, true, true, clock::instant)
                .orElseThrow(() -> new BusinessException("CANNOT_CANCEL", "only a confirmed reservation before pickup can be cancelled")));
    }

    /** P9: the reservations on the signed-in user's own vehicles, newest first (by createdAt, then id). */
    @DgsQuery
    public List<Reservation> hostReservations(DgsDataFetchingEnvironment dfe) {
        return reservations.listForHost(signedIn(dfe));
    }

    /** GraphQL type {@code HostEarning} (P10): one returned reservation of the host's, as the ledger fixed it at the return. */
    public record HostEarning(Reservation reservation, Instant returnedAt, long baseCents, long platformFeeCents, long earningCents) {}

    /** P10: every page of the ledger, newest capture first; the rows of reservations of this host only, newest return first. */
    @DgsQuery
    public List<HostEarning> hostEarnings(DgsDataFetchingEnvironment dfe) {
        String hostId = signedIn(dfe);
        List<HostEarning> earned = new java.util.ArrayList<>();
        try {
            String page = "";
            do { // the ledger's pages, newest capture first; booking's rows are read page by page (at most 500 ids in one statement)
                PaymentClient.HostPage found = payments.hostEarnings(hostId, page);
                if (!found.shares().isEmpty()) {
                    Map<String, Reservation> rows = new HashMap<>();
                    for (Reservation r : reservations.forHost(found.shares().stream().map(PaymentClient.HostShare::reservationId).collect(java.util.stream.Collectors.toSet()), hostId)) {
                        rows.put(r.getId(), r);
                    }
                    for (PaymentClient.HostShare s : found.shares()) {
                        Reservation r = rows.get(s.reservationId());
                        if (r != null) {
                            earned.add(new HostEarning(r, r.getReturnedAt(), s.platformFeeCents() + s.hostEarningCents(), s.platformFeeCents(), s.hostEarningCents()));
                        }
                    }
                }
                page = found.next();
            } while (!page.isEmpty());
        } catch (PaymentClient.PaymentException e) { // no code, as when fleet is down: the earnings are only in the ledger
            throw new UncodedException("payment-service could not list the earnings: " + e.getMessage(), e);
        }
        earned.sort(java.util.Comparator.comparing(HostEarning::returnedAt).thenComparing((HostEarning e) -> e.reservation().getId()).reversed());
        return earned;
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
        handsOver(confirmationCode, dfe);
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
        handsOver(confirmationCode, dfe);
        Reservation row = counter.returnVehicle(confirmationCode, odometer, fuel, Pricing.wholeSeconds(clock.instant()));
        if (!row.isMovePending()) { // card P10-L1: the vehicle is back, so its hold ends now, not at returnAt; one-way: after the move (Pending)
            undo.release(row.getHold());
        }
        return pending.settle(row);
    }

    /** pickUp and returnVehicle (P9, card D5): on a host's vehicle the host only, whatever the role; else {@link #staffOnly}. */
    private void handsOver(String confirmationCode, DgsDataFetchingEnvironment dfe) {
        String who = signedIn(dfe);
        String hostId = counter.find(confirmationCode).map(Reservation::getHostId).orElse(null);
        if (hostId == null) {
            staffOnly(dfe);
        } else if (!hostId.equals(who)) {
            throw new BusinessException("FORBIDDEN", "only the host hands over and takes back this vehicle");
        }
    }

    @DgsMutation
    public int markNoShows(DgsDataFetchingEnvironment dfe) {
        staffOnly(dfe);
        return noShows.mark();
    }

    /** GraphQL type {@code Review} (P10); {@code public} is served by {@link #reviewPublic}, as Java has no such accessor name. */
    public record Review(String id, String authorRole, Map<String, String> author, int stars, String text, Instant createdAt, boolean isPublic) {
        static Review of(ReviewRow r, boolean isPublic) {
            return new Review(Ids.format(r.getId()), r.getAuthorRole(), Map.of("id", r.getAuthorId()), r.getStars(), r.getText(), r.getCreatedAt(), isPublic);
        }
    }

    @DgsData(parentType = "Review", field = "public")
    public boolean reviewPublic(DgsDataFetchingEnvironment env) {
        Review r = env.getSource();
        return r.isPublic();
    }

    /**
     * P10: the customer (about the vehicle and its host) or the host (about the customer) of a COMPLETED reservation, within 14 days of
     * returnedAt (card D5). Once per side, never changed (card D4). The role comes from the row: customer first, else host.
     */
    @DgsMutation
    public Review submitReview(@InputArgument("confirmationCode") String confirmationCode, @InputArgument("stars") int stars,
            @InputArgument("text") String text, DgsDataFetchingEnvironment dfe) {
        String who = signedIn(dfe);
        String clean;
        try {
            clean = Reviews.cleanText(stars, text);
        } catch (IllegalArgumentException e) {
            throw new BusinessException("INVALID_REVIEW", "stars are 1 to 5; the text is at most 1000 characters, without control characters");
        }
        Reservation row = reviews.reviewable(confirmationCode, who);
        Instant now = clock.instant();
        if (row.getStatus() != ReservationStatus.COMPLETED || Reviews.windowClosed(row.getReturnedAt(), now)) {
            throw new BusinessException("CANNOT_REVIEW", "only a completed trip, within 14 days of the return, can be reviewed");
        }
        String role = who.equals(row.getCustomerId()) ? "CUSTOMER" : "HOST";
        ReviewRow saved = reviews.add(new ReviewRow(row.getId(), role, who, stars, clean, now));
        dfe.getDataLoader(ReviewsLoader.NAME).clearAll(); // a later field of this request reads the new review
        return Review.of(saved, Reviews.isPublic(saved, reviews.ofReservation(row.getId()), row.getHostId(), row.getReturnedAt(), now));
    }

    /** P10, ADMIN only (card D4): the review is never public again and no average counts it. */
    @DgsMutation
    public Review hideReview(@InputArgument("reviewId") String reviewId, DgsDataFetchingEnvironment dfe) {
        Tokens.Identity who = identity(dfe);
        if (who == null) {
            throw unauthenticated();
        }
        if (!who.isAdmin()) {
            throw new BusinessException("FORBIDDEN", "only an admin can hide a review");
        }
        ReviewRow hidden = reviews.hide(reviewId);
        dfe.getDataLoader(ReviewsLoader.NAME).clearAll();
        return Review.of(hidden, false);
    }

    /** Both sides' reviews of this reservation, each with whether it is public now. At most two rows per reservation. */
    private CompletableFuture<List<Review>> reviewsOf(DgsDataFetchingEnvironment env) {
        Reservation r = env.getSource();
        Instant now = clock.instant();
        return env.<String, List<ReviewRow>>getDataLoader(ReviewsLoader.NAME).load(r.getId()).thenApply(rows -> rows.stream()
                .map(x -> Review.of(x, Reviews.isPublic(x, rows, r.getHostId(), r.getReturnedAt(), now))).toList());
    }

    /** P10: the signed-in user's own review of this reservation, public or not; null when they have not written one. */
    @DgsData(parentType = "Reservation", field = "myReview")
    public CompletableFuture<Review> reservationMyReview(DgsDataFetchingEnvironment env) {
        Reservation r = env.getSource();
        String viewer = customer(env);
        String role = viewer == null ? null : viewer.equals(r.getCustomerId()) ? "CUSTOMER" : viewer.equals(r.getHostId()) ? "HOST" : null;
        if (role == null) {
            return CompletableFuture.completedFuture(null);
        }
        return reviewsOf(env).thenApply(both -> both.stream().filter(x -> x.authorRole().equals(role)).findFirst().orElse(null));
    }

    /** P10-F3: the customer's average stars from hosts' public reviews; for the host of this reservation only, else null. */
    @DgsData(parentType = "Reservation", field = "customerRating")
    public java.util.concurrent.CompletableFuture<Double> reservationCustomerRating(DgsDataFetchingEnvironment env) {
        Reservation r = env.getSource();
        if (r.getHostId() == null || !r.getHostId().equals(customer(env))) {
            return java.util.concurrent.CompletableFuture.completedFuture(null);
        }
        return env.<String, Reviews.Rating>getDataLoader(RatingsLoader.Customers.NAME).load(r.getCustomerId()).thenApply(Reviews.Rating::rating);
    }

    /** P10: the public reviews of this reservation (both sides), oldest first. */
    @DgsData(parentType = "Reservation", field = "reviews")
    public CompletableFuture<List<Review>> reservationReviews(DgsDataFetchingEnvironment env) {
        return reviewsOf(env).thenApply(both -> both.stream().filter(Review::isPublic).toList());
    }

    @DgsData(parentType = "Reservation", field = "vehicle")
    public Map<String, String> reservationVehicle(DgsDataFetchingEnvironment env) {
        Reservation r = env.getSource();
        return Map.of("id", r.getVehicleId());
    }

    private static Map<String, String> location(String id) {
        return id == null ? null : Map.of("id", id);
    }

    @DgsData(parentType = "Reservation", field = "pickupLocation")
    public Map<String, String> reservationPickupLocation(DgsDataFetchingEnvironment env) {
        Reservation r = env.getSource();
        return location(r.getPickupLocationId());
    }

    @DgsData(parentType = "Reservation", field = "dropoffLocation")
    public Map<String, String> reservationDropoffLocation(DgsDataFetchingEnvironment env) {
        Reservation r = env.getSource();
        return location(r.getDropoffLocationId());
    }

    /** GraphQL type {@code Payment} (P7). */
    public record Payment(String kind, long amountCents, Instant at) {}

    /** An EntryKind of the ledger to the PaymentKind of the contract. */
    private static final Map<String, String> PAYMENT_KINDS = Map.of("AUTHORIZE", "AUTHORIZED", "CAPTURE", "CAPTURED", "CHARGE", "CHARGED", "VOID", "VOIDED");

    @DgsData(parentType = "Reservation", field = "payments")
    public List<Payment> reservationPayments(DgsDataFetchingEnvironment env) {
        Reservation r = env.getSource();
        try {
            return payments.entries(r.getId()).stream().filter(e -> PAYMENT_KINDS.containsKey(e.kind())) // P10: never HOST_EARNING, PLATFORM_FEE
                    .map(e -> new Payment(PAYMENT_KINDS.get(e.kind()), e.amountCents(), e.at())).toList();
        } catch (PaymentClient.PaymentException e) {
            log.warn("ListEntries failed for reservation {}", r.getId(), e);
            return null;
        }
    }

    @DgsData(parentType = "Reservation", field = "customer")
    public Map<String, String> reservationCustomer(DgsDataFetchingEnvironment env) {
        Reservation r = env.getSource();
        return Map.of("id", r.getCustomerId());
    }

    /** P9: the host of the vehicle as it was booked; null for a company vehicle. */
    @DgsData(parentType = "Reservation", field = "host")
    public Map<String, String> reservationHost(DgsDataFetchingEnvironment env) {
        Reservation r = env.getSource();
        return r.getHostId() == null ? null : Map.of("id", r.getHostId());
    }

    private static final java.util.Set<ReservationStatus> ADDRESS_SHOWN =
            java.util.EnumSet.of(ReservationStatus.CONFIRMED, ReservationStatus.ACTIVE, ReservationStatus.COMPLETED); // P9, card D1

    /** P9: for the customer and the host of this reservation, while it is CONFIRMED, ACTIVE or COMPLETED; else null. */
    @DgsData(parentType = "Reservation", field = "pickupAddress")
    public String reservationPickupAddress(DgsDataFetchingEnvironment env) {
        Reservation r = env.getSource();
        String viewer = customer(env);
        if (r.getPickupAddress() == null || !ADDRESS_SHOWN.contains(r.getStatus()) || viewer == null
                || !(viewer.equals(r.getCustomerId()) || viewer.equals(r.getHostId()))) {
            return null;
        }
        return r.getPickupAddress();
    }

    // _entities: an unknown id, another customer's, or nobody signed in gives null for that representation, not an error.
    /** P10: the Vehicle fields booking adds (rating, reviewCount, reviews); the first two of many vehicles in one GROUP BY (card D6). */
    @DgsEntityFetcher(name = "Vehicle")
    public Vehicle vehicleEntity(Map<String, Object> representation) {
        return new Vehicle((String) representation.get("id"));
    }

    /** GraphQL type {@code Vehicle} as booking extends it (P10); its simple name is how DGS tells the entity's type. */
    public record Vehicle(String id) {}

    private static java.util.concurrent.CompletableFuture<Reviews.Rating> rating(DgsDataFetchingEnvironment env) {
        Vehicle v = env.getSource();
        return env.<String, Reviews.Rating>getDataLoader(RatingsLoader.NAME).load(v.id());
    }

    @DgsData(parentType = "Vehicle", field = "rating")
    public java.util.concurrent.CompletableFuture<Double> vehicleRating(DgsDataFetchingEnvironment env) {
        return rating(env).thenApply(Reviews.Rating::rating);
    }

    @DgsData(parentType = "Vehicle", field = "reviewCount")
    public java.util.concurrent.CompletableFuture<Integer> vehicleReviewCount(DgsDataFetchingEnvironment env) {
        return rating(env).thenApply(Reviews.Rating::count);
    }

    /** P10: the public customer reviews, newest first; first is 1 to 50 (default 10); after an unknown or non-canonical id: none. */
    @DgsData(parentType = "Vehicle", field = "reviews")
    public List<Review> vehicleReviews(@InputArgument("first") Integer first, @InputArgument("after") String after, DgsDataFetchingEnvironment env) {
        int size = first == null ? 10 : first;
        if (size < 1 || size > 50) {
            throw new BusinessException("BAD_USER_INPUT", "first is 1 to 50");
        }
        Long afterId = null;
        if (after != null) {
            var parsed = Ids.parse(after);
            if (parsed.isEmpty()) {
                return List.of();
            }
            afterId = parsed.getAsLong();
        }
        Vehicle v = env.getSource();
        return reviews.ofVehicle(v.id(), clock.instant(), size, afterId).stream().map(r -> Review.of(r, true)).toList();
    }

    @DgsEntityFetcher(name = "Reservation")
    public Reservation reservationEntity(Map<String, Object> representation, DgsDataFetchingEnvironment dfe) {
        String customerId = customer(dfe);
        return customerId != null && representation.get("id") instanceof String id
                ? reservations.findById(id, customerId).orElse(null) : null;
    }
}
