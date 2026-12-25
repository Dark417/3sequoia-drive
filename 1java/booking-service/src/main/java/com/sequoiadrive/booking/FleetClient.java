package com.sequoiadrive.booking;

import com.sequoiadrive.common.DateTimes;
import com.sequoiadrive.fleet.v1.CreateClassHoldRequest;
import com.sequoiadrive.fleet.v1.CreateClassHoldResponse;
import com.sequoiadrive.fleet.v1.CreateHoldRequest;
import com.sequoiadrive.fleet.v1.FleetServiceGrpc;
import com.sequoiadrive.fleet.v1.GetClassOfferRequest;
import com.sequoiadrive.fleet.v1.GetClassOfferResponse;
import com.sequoiadrive.fleet.v1.GetLocationRequest;
import com.sequoiadrive.fleet.v1.GetVehicleRequest;
import com.sequoiadrive.fleet.v1.GetVehicleResponse;
import com.sequoiadrive.fleet.v1.ListReservationHoldsRequest;
import com.sequoiadrive.fleet.v1.ListReservationHoldsResponse;
import com.sequoiadrive.fleet.v1.MoveVehicleRequest;
import com.sequoiadrive.fleet.v1.ReleaseHoldRequest;
import io.grpc.Deadline;
import io.grpc.Grpc;
import io.grpc.InsecureChannelCredentials;
import io.grpc.ManagedChannel;
import io.grpc.Status;
import io.grpc.StatusRuntimeException;
import java.time.Duration;
import java.time.Instant;
import java.util.List;
import java.util.concurrent.TimeUnit;
import org.springframework.beans.factory.DisposableBean;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

/**
 * booking's view of fleet-service's gRPC API (plain grpc-java channel, D0 = B; closed with the Spring context).
 * Every call has a deadline: 10 s, or the caller's own. Status codes become exceptions, the same table as 2python's fleet_client.py:
 *
 * <pre>
 * call         status                        exception                    GraphQL (BookingFetchers)
 * GetVehicle   NOT_FOUND, INVALID_ARGUMENT   VehicleNotFoundException     VEHICLE_NOT_FOUND
 * CreateHold   ALREADY_EXISTS                VehicleUnavailableException  VEHICLE_UNAVAILABLE
 * CreateHold   FAILED_PRECONDITION           HoldNotAllowedException      VEHICLE_UNAVAILABLE
 * CreateHold   NOT_FOUND, INVALID_ARGUMENT   VehicleNotFoundException     VEHICLE_NOT_FOUND
 * GetClassOffer, CreateClassHold (P6)
 *              NOT_FOUND, INVALID_ARGUMENT   ClassUnavailableException    CLASS_UNAVAILABLE
 * any          UNAVAILABLE, DEADLINE_EXCEEDED FleetException(unreachable) error without a code, "not reachable"
 * any          any other                     FleetException               error without a code, "unexpected answer"
 * </pre>
 */
@Component
public class FleetClient implements DisposableBean {
    static final Duration TIMEOUT = Duration.ofSeconds(10);

    private final ManagedChannel channel;
    private final FleetServiceGrpc.FleetServiceBlockingStub stub;
    private final Duration timeout;

    @Autowired
    FleetClient(@Value("${fleet.grpc.target}") String target) {
        this(target, TIMEOUT);
    }

    FleetClient(String target, Duration timeout) {
        this.channel = Grpc.newChannelBuilder(target, InsecureChannelCredentials.create()).build();
        this.stub = FleetServiceGrpc.newBlockingStub(channel);
        this.timeout = timeout;
    }

    /** The vehicle does not exist (or its id is malformed). */
    public static class VehicleNotFoundException extends RuntimeException {
        VehicleNotFoundException(String vehicleId) {
            super(vehicleId);
        }
    }

    /** Another hold overlaps the window. */
    public static class VehicleUnavailableException extends RuntimeException {
        VehicleUnavailableException(String vehicleId) {
            super(vehicleId);
        }
    }

    /** P6: the vehicle is retired, or cannot take the place of the one held now. */
    public static class HoldNotAllowedException extends VehicleUnavailableException {
        HoldNotAllowedException(String vehicleId) {
            super(vehicleId);
        }
    }

    /** P6: no vehicle of the class at the location is free for the whole window (also: no such location, or a malformed id). */
    public static class ClassUnavailableException extends RuntimeException {
        ClassUnavailableException(String vehicleClass) {
            super(vehicleClass);
        }
    }

    /** P7: the drop-off location does not exist (or its id is malformed). */
    public static class LocationNotFoundException extends RuntimeException {
        LocationNotFoundException(String locationId) {
            super(locationId);
        }
    }

    /** A vehicle and what fleet says about its price; {@code airportFeeCents} of that location (P7). */
    /**
     * @param ownerId P9: the host's user id; "" for a company vehicle
     * @param pickupAddress P9: the host's pick-up address; "" for a company vehicle
     * @param instantBook P9: false: a request waits for the host; always true for a company vehicle
     */
    public record Offer(String vehicleId, long dailyRateCents, String locationId, long airportFeeCents, String ownerId, String pickupAddress,
            boolean instantBook) {
        public Offer(String vehicleId, long dailyRateCents, String locationId, long airportFeeCents) {
            this(vehicleId, dailyRateCents, locationId, airportFeeCents, "", "", true);
        }
    }

    /** fleet is unreachable or answered unexpectedly. Never a business answer such as "unavailable". */
    public static class FleetException extends RuntimeException {
        private final boolean unreachable;

        FleetException(String message, boolean unreachable, Throwable cause) {
            super(message, cause);
            this.unreachable = unreachable;
        }

        /** Only UNAVAILABLE and DEADLINE_EXCEEDED: the call did not get an answer. */
        public boolean isUnreachable() {
            return unreachable;
        }
    }

    private Deadline usual() {
        return Deadline.after(timeout.toMillis(), TimeUnit.MILLISECONDS);
    }

    private static FleetException failure(String call, StatusRuntimeException e) {
        Status.Code code = e.getStatus().getCode();
        boolean unreachable = code == Status.Code.UNAVAILABLE || code == Status.Code.DEADLINE_EXCEEDED;
        return new FleetException(call + " failed: " + code.name(), unreachable, e);
    }

    public Offer getVehicle(String vehicleId) {
        return getVehicle(vehicleId, usual());
    }

    public Offer getVehicle(String vehicleId, Deadline deadline) {
        try {
            GetVehicleResponse r = stub.withDeadline(deadline).getVehicle(GetVehicleRequest.newBuilder().setVehicleId(vehicleId).build());
            return new Offer(vehicleId, r.getDailyRateCents(), r.getLocationId(), r.getAirportFeeCents(), r.getOwnerId(), r.getPickupAddress(), r.getInstantBook() || r.getOwnerId().isEmpty()); // a company vehicle books at once
        } catch (StatusRuntimeException e) {
            Status.Code code = e.getStatus().getCode();
            // INVALID_ARGUMENT here means a malformed id ("abc", ""): no such vehicle either.
            if (code == Status.Code.NOT_FOUND || code == Status.Code.INVALID_ARGUMENT) {
                throw new VehicleNotFoundException(vehicleId);
            }
            throw failure("GetVehicle", e);
        }
    }

    public void createHold(String vehicleId, Instant startAt, Instant endAt, String reservationId) {
        createHold(vehicleId, startAt, endAt, reservationId, "", "", usual());
    }

    public void createHold(String vehicleId, Instant startAt, Instant endAt, String reservationId, String confirmationCode, String replaces,
            Deadline deadline) {
        createHold(vehicleId, startAt, endAt, reservationId, confirmationCode, replaces, "", "", deadline);
    }

    /**
     * @param confirmationCode P6: shown to an Admin whose maintenance is refused
     * @param replaces P6: the key of the hold the caller releases next; it is no overlap. Empty: none
     * @param locationId P7: the location that was priced. Empty: not checked
     * @param oneWayTo P7: the drop-off location of a one-way rental. Empty: none
     */
    public void createHold(String vehicleId, Instant startAt, Instant endAt, String reservationId, String confirmationCode, String replaces,
            String locationId, String oneWayTo, Deadline deadline) {
        CreateHoldRequest request = CreateHoldRequest.newBuilder().setVehicleId(vehicleId)
                .setStartAt(DateTimes.format(startAt)).setEndAt(DateTimes.format(endAt))
                .setReservationId(reservationId).setConfirmationCode(confirmationCode).setReplaces(replaces)
                .setLocationId(locationId).setDropoffLocationId(oneWayTo).build();
        try {
            stub.withDeadline(deadline).createHold(request);
        } catch (StatusRuntimeException e) {
            Status.Code code = e.getStatus().getCode();
            if (code == Status.Code.ALREADY_EXISTS) {
                throw new VehicleUnavailableException(vehicleId);
            }
            if (code == Status.Code.FAILED_PRECONDITION) {
                throw new HoldNotAllowedException(vehicleId);
            }
            if (code == Status.Code.NOT_FOUND || code == Status.Code.INVALID_ARGUMENT) { // as in getVehicle
                throw new VehicleNotFoundException(vehicleId);
            }
            throw failure("CreateHold", e);
        }
    }

    private static RuntimeException classFailure(String call, String vehicleClass, StatusRuntimeException e) {
        Status.Code code = e.getStatus().getCode();
        return code == Status.Code.NOT_FOUND || code == Status.Code.INVALID_ARGUMENT
                ? new ClassUnavailableException(vehicleClass) : failure(call, e);
    }

    /** P6: the vehicle is an example; nothing is held. */
    public Offer getClassOffer(String locationId, String vehicleClass, Instant startAt, Instant endAt, String oneWayTo) {
        try {
            GetClassOfferResponse r = stub.withDeadline(usual()).getClassOffer(GetClassOfferRequest.newBuilder().setLocationId(locationId)
                    .setVehicleClass(vehicleClass).setStartAt(DateTimes.format(startAt)).setEndAt(DateTimes.format(endAt))
                    .setDropoffLocationId(oneWayTo).build());
            return new Offer(r.getVehicleId(), r.getDailyRateCents(), locationId, r.getAirportFeeCents());
        } catch (StatusRuntimeException e) {
            throw classFailure("GetClassOffer", vehicleClass, e);
        }
    }

    /** P6: the vehicle is held now. */
    public Offer createClassHold(String locationId, String vehicleClass, Instant startAt, Instant endAt, String reservationId,
            String confirmationCode, String oneWayTo, Deadline deadline) {
        try {
            CreateClassHoldResponse r = stub.withDeadline(deadline).createClassHold(CreateClassHoldRequest.newBuilder().setLocationId(locationId)
                    .setVehicleClass(vehicleClass).setStartAt(DateTimes.format(startAt)).setEndAt(DateTimes.format(endAt))
                    .setReservationId(reservationId).setConfirmationCode(confirmationCode)
                    .setDropoffLocationId(oneWayTo).build());
            return new Offer(r.getVehicleId(), r.getDailyRateCents(), locationId, r.getAirportFeeCents());
        } catch (StatusRuntimeException e) {
            throw classFailure("CreateClassHold", vehicleClass, e);
        }
    }

    /** P7: LocationNotFoundException when there is none with this id. */
    public void checkLocation(String locationId, Deadline deadline) {
        try {
            stub.withDeadline(deadline).getLocation(GetLocationRequest.newBuilder().setLocationId(locationId).build());
        } catch (StatusRuntimeException e) {
            Status.Code code = e.getStatus().getCode();
            if (code == Status.Code.NOT_FOUND || code == Status.Code.INVALID_ARGUMENT) {
                throw new LocationNotFoundException(locationId);
            }
            throw failure("GetLocation", e);
        }
    }

    /** P7: the vehicle of this one-way hold belongs to the drop-off location now. Repeating it changes nothing. */
    public void moveVehicle(String hold, Duration timeout) {
        try {
            stub.withDeadlineAfter(timeout.toMillis(), TimeUnit.MILLISECONDS).moveVehicle(MoveVehicleRequest.newBuilder().setReservationId(hold).build());
        } catch (StatusRuntimeException e) {
            throw failure("MoveVehicle", e);
        }
    }

    public void releaseHold(String reservationId) {
        releaseHold(reservationId, timeout);
    }

    public void releaseHold(String reservationId, Duration timeout) {
        try {
            stub.withDeadlineAfter(timeout.toMillis(), TimeUnit.MILLISECONDS).releaseHold(ReleaseHoldRequest.newBuilder().setReservationId(reservationId).build());
        } catch (StatusRuntimeException e) {
            throw failure("ReleaseHold", e);
        }
    }

    /** P6: hold keys, and what to pass as {@code page} for the next ones ("" after the last). */
    public record HoldPage(List<String> holds, String next) {}

    /** P6: one page of the reservation holds created before that time, oldest first; the first page is "". */
    public HoldPage listReservationHolds(Instant createdBefore, String page, Duration timeout) {
        try {
            ListReservationHoldsResponse r = stub.withDeadlineAfter(timeout.toMillis(), TimeUnit.MILLISECONDS).listReservationHolds(
                    ListReservationHoldsRequest.newBuilder().setCreatedBefore(DateTimes.format(createdBefore)).setPageToken(page).build());
            return new HoldPage(List.copyOf(r.getReservationIdsList()), r.getNextPageToken());
        } catch (StatusRuntimeException e) {
            throw failure("ListReservationHolds", e);
        }
    }

    @Override
    public void destroy() throws InterruptedException {
        channel.shutdown();
        if (!channel.awaitTermination(1, TimeUnit.SECONDS)) {
            channel.shutdownNow().awaitTermination(5, TimeUnit.SECONDS);
        }
    }
}
