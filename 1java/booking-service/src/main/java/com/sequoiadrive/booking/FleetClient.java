package com.sequoiadrive.booking;

import com.sequoiadrive.common.DateTimes;
import com.sequoiadrive.fleet.v1.CreateHoldRequest;
import com.sequoiadrive.fleet.v1.FleetServiceGrpc;
import com.sequoiadrive.fleet.v1.GetVehicleRequest;
import com.sequoiadrive.fleet.v1.ReleaseHoldRequest;
import io.grpc.Deadline;
import io.grpc.Grpc;
import io.grpc.InsecureChannelCredentials;
import io.grpc.ManagedChannel;
import io.grpc.Status;
import io.grpc.StatusRuntimeException;
import java.time.Duration;
import java.time.Instant;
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
 * CreateHold   NOT_FOUND                     VehicleNotFoundException     VEHICLE_NOT_FOUND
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

    public long getDailyRate(String vehicleId) {
        return getDailyRate(vehicleId, usual());
    }

    public long getDailyRate(String vehicleId, Deadline deadline) {
        try {
            return stub.withDeadline(deadline).getVehicle(GetVehicleRequest.newBuilder().setVehicleId(vehicleId).build()).getDailyRateCents();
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

    /**
     * @param confirmationCode P6: shown to an Admin whose maintenance is refused
     * @param replaces P6: the key of the hold the caller releases next; it is no overlap. Empty: none
     */
    public void createHold(String vehicleId, Instant startAt, Instant endAt, String reservationId, String confirmationCode, String replaces,
            Deadline deadline) {
        CreateHoldRequest request = CreateHoldRequest.newBuilder().setVehicleId(vehicleId)
                .setStartAt(DateTimes.format(startAt)).setEndAt(DateTimes.format(endAt))
                .setReservationId(reservationId).setConfirmationCode(confirmationCode).setReplaces(replaces).build();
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
            if (code == Status.Code.NOT_FOUND) {
                throw new VehicleNotFoundException(vehicleId);
            }
            throw failure("CreateHold", e);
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

    @Override
    public void destroy() throws InterruptedException {
        channel.shutdown();
        if (!channel.awaitTermination(1, TimeUnit.SECONDS)) {
            channel.shutdownNow().awaitTermination(5, TimeUnit.SECONDS);
        }
    }
}
