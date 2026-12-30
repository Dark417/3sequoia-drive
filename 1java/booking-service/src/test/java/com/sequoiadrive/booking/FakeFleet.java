package com.sequoiadrive.booking;

import com.sequoiadrive.common.DateTimes;
import com.sequoiadrive.common.Ids;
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
import io.grpc.Server;
import io.grpc.Status;
import io.grpc.netty.shaded.io.grpc.netty.NettyServerBuilder;
import io.grpc.stub.StreamObserver;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.net.InetSocketAddress;
import java.time.Instant;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.TimeUnit;

/**
 * An in-process fake of fleet's gRPC API on a free localhost port, following contracts/proto/fleet/v1/fleet.proto:
 * vehicles 1 to 3, half-open overlap check, CreateHold idempotent on reservation_id, ReleaseHold idempotent.
 * Knobs: {@link #fail} answers a method with a status instead; {@link #delayMillis} makes every call slow.
 */
final class FakeFleet extends FleetServiceGrpc.FleetServiceImplBase {
    static final Map<String, Integer> RATES = Map.of("1", 5000, "2", 6500, "3", 8900);

    record Hold(String vehicleId, Instant start, Instant end, String reservationId) {}

    final List<Hold> holds = new ArrayList<>();
    final List<String> everHeld = new ArrayList<>(); // keys in the order they were created; a page token is an index
    final List<String> listedBefore = new ArrayList<>(); // created_before of every ListReservationHolds
    final List<String> codes = new ArrayList<>(); // CreateHold, in order: "<reservation id> <confirmation code>"
    final List<String> released = new ArrayList<>();
    final List<String> oneWayTo = new ArrayList<>(); // dropoff_location_id of every CreateHold that has one (P7)
    final List<String> moved = new ArrayList<>(); // MoveVehicle
    final Map<String, Status> fail = new HashMap<>();
    final Map<String, Status> loseAnswer = new HashMap<>(); // the method does its work, then answers with this
    volatile long delayMillis;
    /** Not empty: every vehicle is host "9"'s, and each GetVehicle takes the next instantBook (the last one stays). */
    final java.util.Deque<Boolean> hostInstantBook = new java.util.concurrent.ConcurrentLinkedDeque<>();
    volatile int calls; // GetVehicle and CreateHold
    int releasing;
    volatile int mostAtOnce; // ReleaseHold calls that were being answered at the same time
    volatile int answered; // ReleaseHold calls answered OK
    private final Server server;

    FakeFleet() {
        try {
            server = NettyServerBuilder.forAddress(new InetSocketAddress("127.0.0.1", 0)).addService(this).build().start();
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }

    String target() {
        return "127.0.0.1:" + server.getPort();
    }

    synchronized void reset() {
        holds.clear();
        everHeld.clear();
        listedBefore.clear();
        codes.clear();
        released.clear();
        oneWayTo.clear();
        moved.clear();
        fail.clear();
        loseAnswer.clear();
        delayMillis = 0;
        hostInstantBook.clear();
        calls = 0;
        mostAtOnce = 0;
        answered = 0;
    }

    synchronized List<Hold> holds() {
        return List.copyOf(holds);
    }

    synchronized List<String> released() {
        return List.copyOf(released);
    }

    void stop() throws InterruptedException {
        server.shutdownNow().awaitTermination(5, TimeUnit.SECONDS);
    }

    /** True when the call was answered with the configured failure. */
    private boolean failed(String method, StreamObserver<?> response) {
        if (delayMillis > 0) {
            try {
                Thread.sleep(delayMillis);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
            }
        }
        Status status;
        synchronized (this) {
            status = fail.get(method);
        }
        if (status == null) {
            return false;
        }
        response.onError(status.asRuntimeException());
        return true;
    }

    @Override
    public void getVehicle(GetVehicleRequest request, StreamObserver<GetVehicleResponse> response) {
        calls++;
        if (failed("GetVehicle", response)) {
            return;
        }
        String id = request.getVehicleId();
        if (Ids.parse(id).isEmpty()) {
            response.onError(Status.INVALID_ARGUMENT.asRuntimeException());
            return;
        }
        Integer rate = RATES.get(id);
        if (rate == null) {
            response.onError(Status.NOT_FOUND.asRuntimeException());
            return;
        }
        GetVehicleResponse.Builder vehicle = GetVehicleResponse.newBuilder().setVehicleId(id).setDailyRateCents(rate).setLocationId("1");
        Boolean instantBook = hostInstantBook.size() > 1 ? hostInstantBook.poll() : hostInstantBook.peek();
        if (instantBook != null) {
            vehicle.setOwnerId("9").setInstantBook(instantBook);
        }
        response.onNext(vehicle.build());
        response.onCompleted();
    }

    @Override
    public void createHold(CreateHoldRequest request, StreamObserver<CreateHoldResponse> response) {
        calls++;
        if (failed("CreateHold", response)) {
            return;
        }
        Instant start = DateTimes.parse(request.getStartAt());
        Instant end = DateTimes.parse(request.getEndAt());
        if (!RATES.containsKey(request.getVehicleId())) {
            response.onError(Status.NOT_FOUND.asRuntimeException());
            return;
        }
        Hold wanted = new Hold(request.getVehicleId(), start, end, request.getReservationId());
        synchronized (this) {
            codes.add(request.getReservationId() + " " + request.getConfirmationCode());
            if (!request.getDropoffLocationId().isEmpty()) {
                oneWayTo.add(request.getDropoffLocationId());
            }
            boolean repeat = holds.contains(wanted);
            boolean overlap = holds.stream().anyMatch(h -> h.vehicleId().equals(wanted.vehicleId())
                    && !h.reservationId().equals(request.getReplaces())
                    && h.start().isBefore(end) && start.isBefore(h.end()));
            if (!repeat && !request.getReplaces().isEmpty()
                    && holds.stream().noneMatch(h -> h.reservationId().equals(request.getReplaces()))) {
                response.onError(Status.FAILED_PRECONDITION.asRuntimeException());
                return;
            }
            if (!repeat && overlap) {
                response.onError(Status.ALREADY_EXISTS.asRuntimeException());
                return;
            }
            if (!repeat) {
                holds.add(wanted);
                everHeld.add(wanted.reservationId());
            }
            if (loseAnswer.containsKey("CreateHold")) {
                response.onError(loseAnswer.get("CreateHold").asRuntimeException());
                return;
            }
        }
        response.onNext(CreateHoldResponse.getDefaultInstance());
        response.onCompleted();
    }

    /** P6. Every vehicle is an SUV at location 1; the rate of the class is 5000. */
    @Override
    public void createClassHold(CreateClassHoldRequest request, StreamObserver<CreateClassHoldResponse> response) {
        calls++;
        if (failed("CreateClassHold", response)) {
            return;
        }
        if (Ids.parse(request.getLocationId()).isEmpty()) {
            response.onError(Status.INVALID_ARGUMENT.asRuntimeException());
            return;
        }
        Instant start = DateTimes.parse(request.getStartAt());
        Instant end = DateTimes.parse(request.getEndAt());
        synchronized (this) {
            codes.add(request.getReservationId() + " " + request.getConfirmationCode());
            String free = RATES.keySet().stream().sorted().filter(v -> holds.stream().noneMatch(h -> h.vehicleId().equals(v)
                    && h.start().isBefore(end) && start.isBefore(h.end()))).findFirst().orElse(null);
            if (free == null || !request.getLocationId().equals("1") || !request.getVehicleClass().equals("SUV")) {
                response.onError(Status.NOT_FOUND.asRuntimeException());
                return;
            }
            everHeld.add(request.getReservationId());
            holds.add(new Hold(free, start, end, request.getReservationId()));
            if (loseAnswer.containsKey("CreateClassHold")) {
                response.onError(loseAnswer.get("CreateClassHold").asRuntimeException());
                return;
            }
            response.onNext(CreateClassHoldResponse.newBuilder().setVehicleId(free).setDailyRateCents(5000).build());
        }
        response.onCompleted();
    }

    @Override
    public void getClassOffer(GetClassOfferRequest request, StreamObserver<GetClassOfferResponse> response) {
        calls++;
        if (failed("GetClassOffer", response)) {
            return;
        }
        if (!request.getLocationId().equals("1") || !request.getVehicleClass().equals("SUV")) {
            response.onError(Status.NOT_FOUND.asRuntimeException());
            return;
        }
        response.onNext(GetClassOfferResponse.newBuilder().setVehicleId("1").setDailyRateCents(5000).build());
        response.onCompleted();
    }

    /** P6. Two keys per page; every hold counts as old (fleet's own tests check the age). */
    @Override
    public void listReservationHolds(ListReservationHoldsRequest request, StreamObserver<ListReservationHoldsResponse> response) {
        synchronized (this) {
            listedBefore.add(request.getCreatedBefore());
        }
        if (failed("ListReservationHolds", response)) {
            return;
        }
        ListReservationHoldsResponse.Builder page = ListReservationHoldsResponse.newBuilder();
        synchronized (this) {
            int i = request.getPageToken().isEmpty() ? 0 : Integer.parseInt(request.getPageToken());
            for (; i < everHeld.size() && page.getReservationIdsCount() < 2; i++) {
                String key = everHeld.get(i);
                if (holds.stream().anyMatch(h -> h.reservationId().equals(key))) {
                    page.addReservationIds(key);
                }
            }
            if (page.getReservationIdsCount() == 2) {
                page.setNextPageToken(String.valueOf(i));
            }
        }
        response.onNext(page.build());
        response.onCompleted();
    }

    /** P7: the locations are 1 and 2. */
    @Override
    public void getLocation(GetLocationRequest request, StreamObserver<GetLocationResponse> response) {
        if (failed("GetLocation", response)) {
            return;
        }
        if (!request.getLocationId().equals("1") && !request.getLocationId().equals("2")) {
            response.onError((Ids.parse(request.getLocationId()).isEmpty() ? Status.INVALID_ARGUMENT : Status.NOT_FOUND).asRuntimeException());
            return;
        }
        response.onNext(GetLocationResponse.newBuilder().setLocationId(request.getLocationId()).build());
        response.onCompleted();
    }

    @Override
    public void moveVehicle(MoveVehicleRequest request, StreamObserver<MoveVehicleResponse> response) {
        if (failed("MoveVehicle", response)) {
            return;
        }
        synchronized (this) {
            moved.add(request.getReservationId());
        }
        response.onNext(MoveVehicleResponse.getDefaultInstance());
        response.onCompleted();
    }

    @Override
    public void releaseHold(ReleaseHoldRequest request, StreamObserver<ReleaseHoldResponse> response) {
        synchronized (this) {
            released.add(request.getReservationId());
            mostAtOnce = Math.max(mostAtOnce, ++releasing);
        }
        boolean failed = failed("ReleaseHold", response);
        synchronized (this) {
            releasing--;
            if (failed) {
                return;
            }
            holds.removeIf(h -> h.reservationId().equals(request.getReservationId()));
            answered++;
        }
        response.onNext(ReleaseHoldResponse.getDefaultInstance());
        response.onCompleted();
    }
}
