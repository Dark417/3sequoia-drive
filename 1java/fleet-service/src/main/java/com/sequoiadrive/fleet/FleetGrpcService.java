package com.sequoiadrive.fleet;

import com.sequoiadrive.common.DateTimes;
import com.sequoiadrive.common.Ids;
import com.sequoiadrive.common.SqlErrors;
import com.sequoiadrive.fleet.v1.CreateClassHoldRequest;
import com.sequoiadrive.fleet.v1.CreateClassHoldResponse;
import com.sequoiadrive.fleet.v1.CreateHoldRequest;
import com.sequoiadrive.fleet.v1.CreateHoldResponse;
import com.sequoiadrive.fleet.v1.FleetServiceGrpc;
import com.sequoiadrive.fleet.v1.GetClassOfferRequest;
import com.sequoiadrive.fleet.v1.GetClassOfferResponse;
import com.sequoiadrive.fleet.v1.GetLocationRequest;
import com.sequoiadrive.fleet.v1.GetLocationResponse;
import com.sequoiadrive.fleet.v1.GetVehicleRequest;
import com.sequoiadrive.fleet.v1.GetVehicleResponse;
import com.sequoiadrive.fleet.v1.ListReservationHoldsRequest;
import com.sequoiadrive.fleet.v1.ListReservationHoldsResponse;
import com.sequoiadrive.fleet.v1.MoveVehicleRequest;
import com.sequoiadrive.fleet.v1.MoveVehicleResponse;
import com.sequoiadrive.fleet.v1.ReleaseHoldRequest;
import com.sequoiadrive.fleet.v1.ReleaseHoldResponse;
import io.grpc.Status;
import io.grpc.StatusRuntimeException;
import io.grpc.stub.StreamObserver;
import java.time.Instant;
import java.util.Optional;
import java.util.OptionalLong;
import org.springframework.stereotype.Component;

/** East-west gRPC API of fleet-service (contracts/proto/fleet/v1/fleet.proto). Status codes follow the proto header. */
@Component
class FleetGrpcService extends FleetServiceGrpc.FleetServiceImplBase {
    private final FleetData data;
    private final Holds holds;

    FleetGrpcService(FleetData data, Holds holds) {
        this.data = data;
        this.holds = holds;
    }

    private static long vehicleId(String value) {
        OptionalLong id = Ids.parse(value);
        if (id.isEmpty()) {
            throw new IllegalArgumentException("malformed vehicle_id '" + value + "'");
        }
        return id.getAsLong();
    }

    private static long locationId(String value) {
        OptionalLong id = Ids.parse(value);
        if (id.isEmpty()) {
            throw new IllegalArgumentException("malformed location_id '" + value + "'");
        }
        return id.getAsLong();
    }

    /** Null when the field is not set. */
    private static Long optionalLocation(String value) {
        return value.isEmpty() ? null : (Long) locationId(value);
    }

    @Override
    public void getVehicle(GetVehicleRequest request, StreamObserver<GetVehicleResponse> response) {
        try {
            vehicleId(request.getVehicleId());
        } catch (IllegalArgumentException e) {
            response.onError(Status.INVALID_ARGUMENT.withDescription(e.getMessage()).asRuntimeException());
            return;
        }
        Vehicle vehicle = data.vehicle(request.getVehicleId());
        if (vehicle == null) {
            response.onError(notFound(request.getVehicleId()));
            return;
        }
        response.onNext(GetVehicleResponse.newBuilder().setVehicleId(Ids.format(vehicle.getId()))
                .setDailyRateCents(vehicle.getDailyRateCents()).setLocationId(Ids.format(vehicle.getLocation().getId()))
                .setAirportFeeCents(vehicle.getLocation().getAirportFeeCents())
                // P9
                .setOwnerId(vehicle.getOwnerId() == null ? "" : vehicle.getOwnerId()).setInstantBook(vehicle.getInstantBook())
                .setPickupAddress(vehicle.getPickupAddress() == null ? "" : vehicle.getPickupAddress()).build());
        response.onCompleted();
    }

    @Override
    public void createHold(CreateHoldRequest request, StreamObserver<CreateHoldResponse> response) {
        long vehicleId;
        Instant startAt;
        Instant endAt;
        Long locationId;
        Long dropoff;
        try {
            vehicleId = vehicleId(request.getVehicleId());
            startAt = DateTimes.parse(request.getStartAt());
            endAt = DateTimes.parse(request.getEndAt());
            if (request.getReservationId().isEmpty()) {
                throw new IllegalArgumentException("reservation_id is required");
            }
            if (!endAt.isAfter(startAt)) {
                throw new IllegalArgumentException("end_at must be after start_at");
            }
            locationId = optionalLocation(request.getLocationId());
            dropoff = optionalLocation(request.getDropoffLocationId());
        } catch (IllegalArgumentException e) {
            response.onError(Status.INVALID_ARGUMENT.withDescription(e.getMessage()).asRuntimeException());
            return;
        }
        try {
            holds.create(vehicleId, startAt, endAt, request.getReservationId(), request.getConfirmationCode(), request.getReplaces(), locationId, dropoff);
        } catch (Holds.VehicleNotFoundException e) {
            response.onError(notFound(request.getVehicleId()));
            return;
        } catch (Holds.NotAllowedException e) {
            response.onError(Status.FAILED_PRECONDITION.withDescription(e.getMessage()).asRuntimeException());
            return;
        } catch (Holds.HoldOverlapException e) {
            response.onError(Status.ALREADY_EXISTS.withDescription(e.getMessage()).asRuntimeException());
            return;
        } catch (StatusRuntimeException e) { // the caller gave up
            response.onError(e);
            return;
        } catch (RuntimeException e) {
            if (!SqlErrors.isConstraintViolation(e)) {
                throw e;
            }
            // Postgres (P8): the constraint on vehicle_holds refused the row at the commit; answered as an overlap the query found
            response.onError(Status.ALREADY_EXISTS.withDescription("the vehicle is held during that window").asRuntimeException());
            return;
        }
        response.onNext(CreateHoldResponse.getDefaultInstance());
        response.onCompleted();
    }

    /** What GetClassOffer and CreateClassHold have in common; IllegalArgumentException when one is malformed. */
    private record ClassWindow(long locationId, String vehicleClass, Instant startAt, Instant endAt, Long dropoff) {
        static ClassWindow of(String locationId, String vehicleClass, String startAt, String endAt, String dropoff) {
            long location = FleetGrpcService.locationId(locationId);
            if (!FleetData.CLASSES.contains(vehicleClass)) {
                throw new IllegalArgumentException("unknown vehicle_class '" + vehicleClass + "'");
            }
            ClassWindow window = new ClassWindow(location, vehicleClass, DateTimes.parse(startAt), DateTimes.parse(endAt),
                    optionalLocation(dropoff));
            if (!window.endAt.isAfter(window.startAt)) {
                throw new IllegalArgumentException("end_at must be after start_at");
            }
            return window;
        }
    }

    private static RuntimeException noneFree() {
        return Status.NOT_FOUND.withDescription("no vehicle of this class is free").asRuntimeException();
    }

    @Override
    public void getClassOffer(GetClassOfferRequest request, StreamObserver<GetClassOfferResponse> response) {
        Optional<FleetData.Offer> offer;
        try {
            ClassWindow w = ClassWindow.of(request.getLocationId(), request.getVehicleClass(), request.getStartAt(), request.getEndAt(),
                    request.getDropoffLocationId());
            offer = data.classOffer(w.locationId, w.vehicleClass, w.startAt, w.endAt, data.oneWayTo(w.locationId, w.dropoff));
        } catch (IllegalArgumentException e) {
            response.onError(Status.INVALID_ARGUMENT.withDescription(e.getMessage()).asRuntimeException());
            return;
        } catch (Holds.UnknownDropoffException e) {
            response.onError(Status.FAILED_PRECONDITION.withDescription(e.getMessage()).asRuntimeException());
            return;
        }
        if (offer.isEmpty()) {
            response.onError(noneFree());
            return;
        }
        response.onNext(GetClassOfferResponse.newBuilder().setVehicleId(Ids.format(offer.get().vehicleId()))
                .setDailyRateCents(offer.get().dailyRateCents()).setAirportFeeCents(offer.get().airportFeeCents()).build());
        response.onCompleted();
    }

    @Override
    public void createClassHold(CreateClassHoldRequest request, StreamObserver<CreateClassHoldResponse> response) {
        Optional<FleetData.Offer> offer;
        try {
            ClassWindow w = ClassWindow.of(request.getLocationId(), request.getVehicleClass(), request.getStartAt(), request.getEndAt(),
                    request.getDropoffLocationId());
            if (request.getReservationId().isEmpty()) {
                throw new IllegalArgumentException("reservation_id is required");
            }
            offer = holds.createClass(w.locationId, w.vehicleClass, w.startAt, w.endAt, request.getReservationId(), request.getConfirmationCode(),
                    w.dropoff);
        } catch (IllegalArgumentException e) {
            response.onError(Status.INVALID_ARGUMENT.withDescription(e.getMessage()).asRuntimeException());
            return;
        } catch (Holds.UnknownDropoffException e) {
            response.onError(Status.FAILED_PRECONDITION.withDescription(e.getMessage()).asRuntimeException());
            return;
        } catch (Holds.HoldOverlapException e) {
            response.onError(Status.ALREADY_EXISTS.withDescription(e.getMessage()).asRuntimeException());
            return;
        } catch (StatusRuntimeException e) { // the caller gave up
            response.onError(e);
            return;
        } catch (RuntimeException e) {
            if (!SqlErrors.isConstraintViolation(e)) {
                throw e;
            }
            // Postgres (P8): the constraint on vehicle_holds refused the row at the commit; answered as an overlap the query found
            response.onError(Status.ALREADY_EXISTS.withDescription("the vehicle is held during that window").asRuntimeException());
            return;
        }
        if (offer.isEmpty()) {
            response.onError(noneFree());
            return;
        }
        response.onNext(CreateClassHoldResponse.newBuilder().setVehicleId(Ids.format(offer.get().vehicleId()))
                .setDailyRateCents(offer.get().dailyRateCents()).setAirportFeeCents(offer.get().airportFeeCents()).build());
        response.onCompleted();
    }

    @Override
    public void getLocation(GetLocationRequest request, StreamObserver<GetLocationResponse> response) {
        try {
            locationId(request.getLocationId());
        } catch (IllegalArgumentException e) {
            response.onError(Status.INVALID_ARGUMENT.withDescription(e.getMessage()).asRuntimeException());
            return;
        }
        if (!FleetData.isBranch(data.location(request.getLocationId()))) { // P9: a host's pick-up point is no drop-off
            response.onError(Status.NOT_FOUND.withDescription("location " + request.getLocationId() + " not found").asRuntimeException());
            return;
        }
        response.onNext(GetLocationResponse.newBuilder().setLocationId(request.getLocationId()).build());
        response.onCompleted();
    }

    @Override
    public void moveVehicle(MoveVehicleRequest request, StreamObserver<MoveVehicleResponse> response) {
        holds.moveVehicle(request.getReservationId());
        response.onNext(MoveVehicleResponse.getDefaultInstance());
        response.onCompleted();
    }

    @Override
    public void releaseHold(ReleaseHoldRequest request, StreamObserver<ReleaseHoldResponse> response) {
        holds.release(request.getReservationId());
        response.onNext(ReleaseHoldResponse.getDefaultInstance());
        response.onCompleted();
    }

    @Override
    public void listReservationHolds(ListReservationHoldsRequest request, StreamObserver<ListReservationHoldsResponse> response) {
        Instant createdBefore;
        OptionalLong after;
        try {
            createdBefore = DateTimes.parse(request.getCreatedBefore());
            after = Ids.parse(request.getPageToken().isEmpty() ? "0" : request.getPageToken());
            if (after.isEmpty()) {
                throw new IllegalArgumentException("malformed page_token '" + request.getPageToken() + "'");
            }
        } catch (IllegalArgumentException e) {
            response.onError(Status.INVALID_ARGUMENT.withDescription(e.getMessage()).asRuntimeException());
            return;
        }
        Holds.Page page = holds.reservationHolds(createdBefore, after.getAsLong());
        response.onNext(ListReservationHoldsResponse.newBuilder().addAllReservationIds(page.keys())
                .setNextPageToken(page.next() == null ? "" : Ids.format(page.next())).build());
        response.onCompleted();
    }

    private static RuntimeException notFound(String vehicleId) {
        return Status.NOT_FOUND.withDescription("vehicle " + vehicleId + " not found").asRuntimeException();
    }
}
